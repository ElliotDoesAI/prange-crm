from __future__ import annotations
from dataclasses import dataclass
from python_multipart import MultipartParser
from python_multipart.exceptions import FormParserError
from starlette.formparsers import parse_options_header


class FileTooLargeError(Exception):
    pass


class MalformedMultipartError(Exception):
    pass


@dataclass(frozen=True)
class FilePart:
    filename: str | None
    content_type: str | None
    data: bytes


class _FilePartCollector:
    def __init__(self, field: str) -> None:
        self._field = field.encode()
        self._header_name = b""
        self._headers: dict[bytes, bytes] = {}
        self._disposition: dict[bytes, bytes] = {}
        self._in_field_part = False
        self._buf: list[bytes] | None = None
        self.result: FilePart | None = None
        self.saw_end = False

        def part_begin() -> None:
            self._headers = {}
            self._disposition = {}
            self._in_field_part = False
            self._buf = []

        def header_field(data: bytes, start: int, end: int) -> None:
            self._header_name += data[start:end]

        def header_value(data: bytes, start: int, end: int) -> None:
            self._headers[self._header_name.strip().lower()] = data[start:end]

        def headers_finished() -> None:
            name = b""
            disp_raw = self._headers.get(b"content-disposition", b"")
            if disp_raw:
                _, opts = parse_options_header(disp_raw)
                name = opts.get(b"name", b"")
                self._disposition = opts
            self._in_field_part = name == self._field

        def part_data(data: bytes, start: int, end: int) -> None:
            if self._in_field_part and self._buf is not None:
                self._buf.append(data[start:end])

        def part_end() -> None:
            if self._in_field_part and self.result is None:
                filename_raw = self._disposition.get(b"filename")
                ct_raw = self._headers.get(b"content-type")
                self.result = FilePart(
                    filename=filename_raw.decode("utf-8", "replace") if filename_raw else None,
                    content_type=ct_raw.decode("latin-1").split(";")[0].strip().lower()
                    if ct_raw
                    else None,
                    data=b"".join(self._buf or []),
                )
            self._buf = None

        def on_end() -> None:
            self.saw_end = True

        self._callbacks = {
            "on_part_begin": part_begin,
            "on_header_begin": lambda: None,
            "on_header_field": header_field,
            "on_header_value": header_value,
            "on_headers_finished": headers_finished,
            "on_part_data": part_data,
            "on_part_end": part_end,
            "on_end": on_end,
        }

    def build_parser(self) -> MultipartParser:
        return MultipartParser(b"placeholder", callbacks=self._callbacks)


async def read_capped_file_part(request, *, cap: int, field: str = "file") -> FilePart:
    ctype = request.headers.get("content-type", "")
    parsed_type, opts = parse_options_header(ctype)
    if parsed_type != b"multipart/form-data":
        raise MalformedMultipartError("expected multipart/form-data with a 'file' part")
    boundary = opts.get(b"boundary")
    if not boundary:
        raise MalformedMultipartError("multipart body is missing its boundary")
    collector = _FilePartCollector(field)
    parser = MultipartParser(boundary, callbacks=collector._callbacks, max_size=cap)
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > cap:
            raise FileTooLargeError(f"upload exceeds the {cap} byte limit")
        try:
            parser.write(chunk)
        except FormParserError as exc:
            raise MalformedMultipartError(f"malformed multipart body: {exc}") from exc
    try:
        parser.finalize()
    except FormParserError as exc:
        raise MalformedMultipartError(f"malformed multipart body: {exc}") from exc
    if collector.result is None:
        raise MalformedMultipartError(f"multipart body carries no '{field}' part")
    return collector.result
