"""Sanity tests for images.prepare_image (dedicated tests are task 8.2)."""

from io import BytesIO

import pytest
from PIL import Image

from ghost_reader.errors import ImageError
from ghost_reader.images import MAX_IMAGE_BYTES, prepare_image


def _img_bytes(fmt: str, exif_orientation: int | None = None) -> bytes:
    im = Image.new("RGB", (4, 2), (255, 0, 0))
    out = BytesIO()
    kwargs = {}
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kwargs["exif"] = exif
    im.save(out, format=fmt, **kwargs)
    return out.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_supported_formats_returned_unchanged(fmt: str) -> None:
    data = _img_bytes(fmt)
    assert prepare_image(data) == data


def test_empty_and_too_large_and_unsupported() -> None:
    with pytest.raises(ImageError) as e:
        prepare_image(b"")
    assert e.value.code == "empty"
    with pytest.raises(ImageError) as e:
        prepare_image(b"\0" * (MAX_IMAGE_BYTES + 1))
    assert e.value.code == "too_large"
    with pytest.raises(ImageError) as e:
        prepare_image(b"not an image")
    assert e.value.code == "unsupported_format"
    gif = BytesIO()
    Image.new("RGB", (2, 2)).save(gif, format="GIF")
    with pytest.raises(ImageError) as e:
        prepare_image(gif.getvalue())
    assert e.value.code == "unsupported_format"


def test_exact_limit_is_not_too_large() -> None:
    with pytest.raises(ImageError) as e:
        prepare_image(b"\0" * MAX_IMAGE_BYTES)
    assert e.value.code == "unsupported_format"


def test_truncated_png_is_undecodable() -> None:
    data = _img_bytes("PNG")
    with pytest.raises(ImageError) as e:
        prepare_image(data[: len(data) // 2])
    assert e.value.code == "undecodable"


def test_exif_orientation_6_transposed_and_1_or_9_unchanged() -> None:
    out = prepare_image(_img_bytes("JPEG", 6))
    assert Image.open(BytesIO(out)).size == (2, 4)
    assert Image.open(BytesIO(out)).getexif().get(0x0112) is None
    for o in (1, 9):
        data = _img_bytes("JPEG", o)
        assert prepare_image(data) == data
