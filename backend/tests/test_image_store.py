"""Unit tests for services/image_store (Requirements 2.1, 2.4)."""

from __future__ import annotations

import uuid
from io import BytesIO

import pytest
from PIL import Image

from app.services.image_store import (
    ImageNotFoundError,
    LocalImageStore,
    image_info,
    image_key,
)


def _key(ext: str = "jpg") -> str:
    return f"{uuid.uuid4()}.{ext}"


@pytest.fixture
def root(tmp_path):
    return tmp_path / "store"


@pytest.fixture
def store(root):
    return LocalImageStore(root)


def test_round_trip_save_load_exists_delete(store):
    key = _key()
    assert store.exists(key) is False
    store.save(key, b"hello")
    assert store.exists(key) is True
    assert store.load(key) == b"hello"
    store.delete(key)
    assert store.exists(key) is False


def test_bytes_stored_unchanged(store):
    data = bytes(range(256)) * 10 + b"\x00\r\n\xff"
    key = _key("png")
    store.save(key, data)
    assert store.load(key) == data


def test_save_overwrites_existing(store):
    key = _key()
    store.save(key, b"one")
    store.save(key, b"two")
    assert store.load(key) == b"two"


def test_missing_key_raises_not_found(store):
    with pytest.raises(ImageNotFoundError):
        store.load(_key())


def test_delete_missing_is_noop(store):
    store.delete(_key())


@pytest.mark.parametrize(
    "bad",
    [
        "../x.jpg",
        "..",
        "a/b.jpg",
        "/etc/passwd",
        f"../{uuid.uuid4()}.jpg",
        f"sub/{uuid.uuid4()}.jpg",
        f"{uuid.uuid4()}.gif",
        f"{uuid.uuid4()}.jpg.exe",
        f"{uuid.uuid4()}",
        "ledger page 1.jpg",
        "IMG_2024.jpg",
        "",
        str(uuid.uuid4()).upper() + ".jpg",
    ],
)
def test_bad_keys_raise_value_error(store, bad):
    for op in (
        lambda: store.save(bad, b"x"),
        lambda: store.load(bad),
        lambda: store.exists(bad),
        lambda: store.delete(bad),
    ):
        with pytest.raises(ValueError):
            op()


def test_no_temp_file_remains_after_save(store, root):
    key = _key()
    store.save(key, b"data")
    assert [p.name for p in root.iterdir()] == [key]


def test_failed_save_leaves_no_temp_file(store, root, monkeypatch):
    import app.services.image_store as mod

    def boom(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(mod.os, "replace", boom)
    with pytest.raises(OSError):
        store.save(_key(), b"data")
    assert list(root.iterdir()) == []


def test_nothing_written_outside_root(store, root, tmp_path):
    store.save(_key(), b"a")
    with pytest.raises(ValueError):
        store.save("../escape.jpg", b"b")
    assert {p.name for p in tmp_path.iterdir()} == {"store"}


def test_image_key_builds_valid_keys():
    pid = str(uuid.uuid4())
    assert image_key(pid, "jpeg") == f"{pid}.jpg"
    assert image_key(pid, "PNG") == f"{pid}.png"
    assert image_key(pid, "webp") == f"{pid}.webp"


def test_image_key_rejects_bad_input():
    with pytest.raises(ValueError):
        image_key(str(uuid.uuid4()), "gif")
    with pytest.raises(ValueError):
        image_key("../evil", "png")


def test_image_info_reads_format_and_size():
    buf = BytesIO()
    Image.new("RGB", (7, 5)).save(buf, "PNG")
    assert image_info(buf.getvalue()) == ("png", 7, 5)
    with pytest.raises(ValueError):
        image_info(b"not an image")
