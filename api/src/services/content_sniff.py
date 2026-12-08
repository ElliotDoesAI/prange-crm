from __future__ import annotations
import io
import mimetypes
import zipfile

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
ALLOWED_CHAT_MIME: set[str] = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "application/pdf",
    DOCX_MIME,
    XLSX_MIME,
    PPTX_MIME,
    "text/plain",
}
_IMAGE_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)
_OOXML_PREFIXES: tuple[tuple[str, str], ...] = (
    ("word/", DOCX_MIME),
    ("xl/", XLSX_MIME),
    ("ppt/", PPTX_MIME),
)


def _ext_for(content_type: str) -> str:
    ext = mimetypes.guess_extension(content_type) or ""
    if content_type == DOCX_MIME:
        return ".docx"
    if content_type == XLSX_MIME:
        return ".xlsx"
    if content_type == PPTX_MIME:
        return ".pptx"
    return ext


def _verify_image(data: bytes, claimed: str) -> tuple[str, str] | None:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            fmt = (im.format or "").upper()
        expected = {
            "image/png": "PNG",
            "image/jpeg": "JPEG",
            "image/gif": "GIF",
            "image/webp": "WEBP",
        }[claimed]
        if fmt != expected:
            return None
        return (claimed, _ext_for(claimed))
    except Exception:
        return None


def _verify_pdf(data: bytes) -> tuple[str, str] | None:
    if data[:1024].find(b"%PDF-") == 0:
        return ("application/pdf", ".pdf")
    return None


def _verify_ooxml(data: bytes) -> tuple[str, str] | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
        if any((n.endswith("vbaProject.bin") or n.endswith("vbaData.xml") for n in names)):
            return None
        for prefix, mime in _OOXML_PREFIXES:
            if any((n.startswith(prefix) for n in names)):
                return (mime, _ext_for(mime))
    except Exception:
        return None
    return None


def _verify_text(data: bytes) -> tuple[str, str] | None:
    try:
        decoded = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "\x00" in decoded[:8192]:
        return None
    stripped = decoded.lstrip()
    if stripped.startswith("<"):
        return None
    if stripped.startswith("#!"):
        return None
    return ("text/plain", ".txt")


def sniff_chat_content(data: bytes) -> tuple[str, str] | None:
    if not data:
        return None
    for magic, claimed in _IMAGE_MAGICS:
        if data.startswith(magic):
            return _verify_image(data, claimed)
    if data[:12].startswith(b"%PDF-"):
        return _verify_pdf(data)
    if data.startswith(b"PK\x03\x04"):
        return _verify_ooxml(data)
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return _verify_image(data, "image/webp")
    return _verify_text(data)
