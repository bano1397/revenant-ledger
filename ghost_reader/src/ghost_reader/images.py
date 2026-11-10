"""Image validation and orientation handling (Req 4)."""

from __future__ import annotations

import warnings
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from ghost_reader.errors import ImageError

MAX_IMAGE_BYTES = 10_485_760
SUPPORTED = frozenset({"JPEG", "PNG", "WEBP"})
_FORMATS_TEXT = "JPEG, PNG, WebP"
_EXIF_ORIENTATION = 0x0112


def _unsupported() -> ImageError:
    return ImageError(
        "unsupported_format",
        f"Unsupported image format. Supported formats: {_FORMATS_TEXT}.",
    )


def _undecodable() -> ImageError:
    return ImageError(
        "undecodable",
        "The image could not be read. Please retake the photo.",
    )


def prepare_image(data: bytes) -> bytes:
    """Validate ``data`` and return bytes ready for the page reader.

    Check order: empty, size, format (by content), decode. JPEGs with EXIF
    orientation 2..8 are transposed upright and re-encoded; everything else is
    returned unchanged.
    """
    if len(data) == 0:
        raise ImageError(
            "empty",
            f"The image is empty. Supported formats: {_FORMATS_TEXT}.",
        )
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageError(
            "too_large",
            "The image is larger than the 10 MB limit (10,485,760 bytes).",
        )

    try:
        with warnings.catch_warnings():
            # Pillow warns (and errors at 2x) on decompression bombs.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            im = Image.open(BytesIO(data))
            fmt = im.format
            if fmt not in SUPPORTED:
                raise _unsupported()
            im.load()
            return _upright_if_needed(im, fmt, data)
    except ImageError:
        raise
    except UnidentifiedImageError:
        # Header too damaged to identify: a supported signature still means
        # "supported format but undecodable" (Req 4.7).
        if _has_supported_signature(data):
            raise _undecodable() from None
        raise _unsupported() from None
    except Image.DecompressionBombError:
        raise ImageError(
            "too_large",
            "The image has too many pixels to process (10 MB limit "
            "exceeded in size). Please retake the photo.",
        ) from None
    except (Image.DecompressionBombWarning, OSError, ValueError, SyntaxError,
            EOFError, MemoryError):
        raise _undecodable() from None


def _has_supported_signature(data: bytes) -> bool:
    return (
        data.startswith(b"\xff\xd8\xff")
        or data.startswith(b"\x89PNG\r\n\x1a\n")
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


def _upright_if_needed(im: Image.Image, fmt: str | None, data: bytes) -> bytes:
    if fmt != "JPEG":
        return data
    orientation = im.getexif().get(_EXIF_ORIENTATION)
    if not isinstance(orientation, int) or not 2 <= orientation <= 8:
        return data
    upright = ImageOps.exif_transpose(im)
    out = BytesIO()
    save_kwargs: dict[str, object] = {"format": "JPEG", "quality": 95}
    if upright.mode not in ("RGB", "L", "CMYK"):
        upright = upright.convert("RGB")
    icc = im.info.get("icc_profile")
    if icc:
        save_kwargs["icc_profile"] = icc
    upright.save(out, **save_kwargs)
    return out.getvalue()
