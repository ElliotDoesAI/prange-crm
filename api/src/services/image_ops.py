from __future__ import annotations
import io
import logging

logger = logging.getLogger(__name__)
_RASTER_CTS = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "image/tiff",
    "image/bmp",
    "image/gif",
}
_CT_TO_FORMAT = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
    "image/tiff": "TIFF",
    "image/bmp": "BMP",
    "image/gif": "GIF",
}


def exif_autoorient_bytes(data: bytes, content_type: str | None) -> bytes:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct not in _RASTER_CTS or not data:
        return data
    try:
        from PIL import Image, ImageOps
    except ImportError:
        logger.warning("image_ops: Pillow not installed - skipping EXIF auto-orient")
        return data
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = _CT_TO_FORMAT.get(ct) or (img.format or "JPEG")
            oriented = ImageOps.exif_transpose(img)
            save_kwargs: dict = {}
            if fmt == "JPEG":
                if oriented.mode in ("RGBA", "P", "LA"):
                    oriented = oriented.convert("RGB")
                save_kwargs.update(quality=90, optimize=True)
            elif fmt in ("PNG", "WEBP"):
                save_kwargs.update(optimize=True)
            out = io.BytesIO()
            oriented.save(out, format=fmt, **save_kwargs)
            return out.getvalue()
    except Exception as exc:
        logger.warning("image_ops: EXIF auto-orient failed (%s) - storing original", str(exc)[:160])
        return data
