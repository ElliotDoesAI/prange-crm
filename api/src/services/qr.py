from __future__ import annotations
import io
import segno


def svg_for(url: str, *, scale: int = 6, border: int = 2, dark: str = "#0f172a") -> str:
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=scale, border=border, dark=dark, xmldecl=False, svgns=True)
    return buf.getvalue().decode("utf-8")
