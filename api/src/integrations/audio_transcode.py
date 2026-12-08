from __future__ import annotations
import logging
import os
import shutil
import subprocess
import tempfile

logger = logging.getLogger(__name__)
TARGET_SAMPLE_RATE = 8000
TARGET_CHANNELS = 1
TARGET_CONTENT_TYPE = "audio/mpeg"
TARGET_EXT = ".mp3"
_FFMPEG_TIMEOUT_SEC = 60


class TranscodeUnavailableError(RuntimeError):
    pass


TranscodeUnavailable = TranscodeUnavailableError


class TranscodeError(RuntimeError):
    pass


def _ffmpeg_bin() -> str | None:
    return shutil.which("ffmpeg")


def ffmpeg_available() -> bool:
    return _ffmpeg_bin() is not None


def transcode_to_8k_mono_mp3(data: bytes) -> bytes:
    if not data:
        raise TranscodeError("empty audio input")
    ffmpeg = _ffmpeg_bin()
    if ffmpeg is None:
        raise TranscodeUnavailable("ffmpeg is not available in this image")
    in_path = out_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".in", delete=False) as fin:
            fin.write(data)
            in_path = fin.name
        fd, out_path = tempfile.mkstemp(suffix=TARGET_EXT)
        os.close(fd)
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            in_path,
            "-vn",
            "-ac",
            str(TARGET_CHANNELS),
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-f",
            "mp3",
            out_path,
        ]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, timeout=_FFMPEG_TIMEOUT_SEC, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise TranscodeError("ffmpeg timed out") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or b"").decode("utf-8", "replace")[:300]
            raise TranscodeError(f"ffmpeg failed (rc={proc.returncode}): {detail}")
        with open(out_path, "rb") as fout:
            out = fout.read()
        if not out:
            raise TranscodeError("ffmpeg produced an empty file")
        return out
    finally:
        for p in (in_path, out_path):
            if p:
                try:
                    os.unlink(p)
                except OSError:
                    pass


_SAMPLE_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}
_CHANNEL_MODES = {0: "stereo", 1: "joint_stereo", 2: "dual_channel", 3: "mono"}
_BITRATES_L3 = {
    3: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0],
    2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0],
    0: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0],
}


def _decode_frame_header(data: bytes, i: int) -> tuple[dict, int] | None:
    if i + 4 > len(data) or data[i] != 255 or data[i + 1] & 224 != 224:
        return None
    b1, b2 = (data[i + 1], data[i + 2])
    version = b1 >> 3 & 3
    layer = b1 >> 1 & 3
    bitrate_index = b2 >> 4 & 15
    sr_index = b2 >> 2 & 3
    padding = b2 >> 1 & 1
    channel_mode = data[i + 3] >> 6 & 3
    if (
        version == 1
        or layer != 1
        or bitrate_index in (0, 15)
        or (sr_index == 3)
        or (version not in _SAMPLE_RATES)
    ):
        return None
    sample_rate = _SAMPLE_RATES[version][sr_index]
    bitrate = _BITRATES_L3[version][bitrate_index] * 1000
    if bitrate == 0:
        return None
    coeff = 144 if version == 3 else 72
    frame_len = coeff * bitrate // sample_rate + padding
    if frame_len <= 4:
        return None
    info = {
        "sample_rate": sample_rate,
        "channel_mode": _CHANNEL_MODES[channel_mode],
        "channels": 1 if channel_mode == 3 else 2,
        "mpeg_version": {3: 1, 2: 2, 0: 2.5}[version],
        "layer": 3,
    }
    return (info, frame_len)


def _skip_id3v2(data: bytes) -> int:
    if len(data) >= 10 and data[:3] == b"ID3":
        size = (data[6] & 127) << 21 | (data[7] & 127) << 14 | (data[8] & 127) << 7 | data[9] & 127
        return 10 + size
    return 0


def parse_mp3_header(data: bytes) -> dict:
    start = _skip_id3v2(data)
    n = len(data)
    scan_limit = min(n - 4, start + 65536)
    i = start
    while i <= scan_limit:
        decoded = _decode_frame_header(data, i)
        if decoded is not None:
            info, frame_len = decoded
            nxt = i + frame_len
            if nxt + 2 > n or _decode_frame_header(data, nxt) is not None:
                return info
        i += 1
    raise ValueError("no valid MP3 frame header found (not an MP3?)")


def is_8k_mono_mp3(data: bytes) -> bool:
    try:
        h = parse_mp3_header(data)
    except ValueError:
        return False
    return h["sample_rate"] == TARGET_SAMPLE_RATE and h["channels"] == TARGET_CHANNELS
