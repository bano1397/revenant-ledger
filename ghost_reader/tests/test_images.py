"""Image handling tests (Req 4): Property 18 plus unit tests."""

from io import BytesIO

import pytest
from hypothesis import given, settings
from PIL import Image, ImageChops, ImageStat

from ghost_reader.errors import ImageError
from ghost_reader.images import MAX_IMAGE_BYTES, prepare_image
from tests.strategies import non_image_bytes

_CODES = {"empty", "too_large", "unsupported_format", "undecodable"}


def _pipeline(data: bytes, reader_spy) -> None:
    """Stand-in for the real pipeline: the reader runs only after prepare_image succeeds."""
    prepare_image(data)
    reader_spy()


# Feature: ghost-reader, Property 18: Non-image input is rejected before the reader is called
@settings(max_examples=100, deadline=None)
@given(data=non_image_bytes())
def test_property_18_non_image_rejected_before_reader(data: bytes) -> None:
    """**Validates: Requirements 4.2, 4.3, 4.4, 4.7**"""
    calls: list[int] = []
    with pytest.raises(ImageError) as exc:
        _pipeline(data, lambda: calls.append(1))
    assert calls == []
    err = exc.value
    assert err.code in _CODES
    msg = str(err)
    if err.code in ("empty", "unsupported_format"):
        assert "JPEG" in msg and "PNG" in msg and "WebP" in msg
    elif err.code == "too_large":
        assert "10 MB" in msg
    else:
        assert "retake" in msg.lower()


# --- helpers -----------------------------------------------------------------
def _quadrant_image(w: int = 32, h: int = 16) -> Image.Image:
    im = Image.new("RGB", (w, h))
    colors = {(0, 0): (255, 0, 0), (1, 0): (0, 255, 0), (0, 1): (0, 0, 255), (1, 1): (255, 255, 0)}
    for x in range(w):
        for y in range(h):
            im.putpixel((x, y), colors[(x * 2 // w, y * 2 // h)])
    return im


def _encode(im: Image.Image, fmt: str, orientation: int | None = None) -> bytes:
    out = BytesIO()
    kwargs = {}
    if orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = orientation
        kwargs["exif"] = exif
    if fmt == "JPEG":
        kwargs["quality"] = 95
    im.save(out, format=fmt, **kwargs)
    return out.getvalue()


# EXIF orientation -> transform that makes the stored pixels upright.
_TRANSFORMS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


# --- unit tests --------------------------------------------------------------
@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_supported_formats_accepted_unchanged(fmt: str) -> None:
    """Req 4.1: JPEG, PNG and WebP are accepted; no rotation needed means identical bytes."""
    data = _encode(_quadrant_image(), fmt)
    assert prepare_image(data) == data


def test_size_boundary_exact_limit_accepted_one_over_rejected() -> None:
    """Req 4.3: a valid JPEG padded with trailing zero bytes (after EOI, ignored by the decoder)."""
    base = _encode(_quadrant_image(), "JPEG")
    at_limit = base + b"\0" * (MAX_IMAGE_BYTES - len(base))
    assert len(at_limit) == 10_485_760
    assert prepare_image(at_limit) == at_limit
    with pytest.raises(ImageError) as exc:
        prepare_image(at_limit + b"\0")
    assert exc.value.code == "too_large"


def test_size_boundary_png_with_trailing_padding() -> None:
    base = _encode(_quadrant_image(), "PNG")
    at_limit = base + b"\0" * (MAX_IMAGE_BYTES - len(base))
    assert prepare_image(at_limit) == at_limit


@pytest.mark.parametrize("orientation", range(2, 9))
def test_exif_orientations_2_to_8_become_upright(orientation: int) -> None:
    """Req 4.5/4.6: pixels are transformed upright and the orientation tag is removed."""
    plain = _quadrant_image()
    out = prepare_image(_encode(plain, "JPEG", orientation))
    result = Image.open(BytesIO(out))
    result.load()
    reference = Image.open(BytesIO(_encode(plain, "JPEG"))).convert("RGB").transpose(_TRANSFORMS[orientation])
    expected_size = (16, 32) if orientation >= 5 else (32, 16)
    assert result.size == expected_size == reference.size
    assert result.getexif().get(0x0112) is None
    diff = ImageStat.Stat(ImageChops.difference(result.convert("RGB"), reference)).mean
    assert max(diff) < 12


@pytest.mark.parametrize("orientation", [1, None, 9])
def test_orientation_1_missing_or_9_returns_original(orientation: int | None) -> None:
    data = _encode(_quadrant_image(), "JPEG", orientation)
    assert prepare_image(data) == data


def test_format_decided_by_content_not_name() -> None:
    """There is no filename input: a PNG is a PNG, a GIF is rejected, whatever it is called."""
    png = _encode(_quadrant_image(), "PNG")
    assert prepare_image(png) == png
    gif = _encode(_quadrant_image(), "GIF")
    with pytest.raises(ImageError) as exc:
        prepare_image(gif)
    assert exc.value.code == "unsupported_format"


def test_truncated_jpeg_is_undecodable_with_retake_message() -> None:
    data = _encode(_quadrant_image(), "JPEG")
    with pytest.raises(ImageError) as exc:
        prepare_image(data[: len(data) // 2])
    assert exc.value.code == "undecodable"
    assert "retake" in str(exc.value).lower()
