"""Image_Store: where uploaded page images live.

Services depend only on the ``ImageStore`` protocol, so a database-blob or
object-store backend can replace ``LocalImageStore`` without an API change.
Keys are always ``<page uuid>.<jpg|png|webp>``; a client-supplied file name
never reaches the file system.
"""

from __future__ import annotations

import os
import re
import tempfile
from io import BytesIO
from pathlib import Path
from typing import Protocol

from PIL import Image

_KEY_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(jpg|png|webp)$"
)

_FORMAT_TO_EXT = {"jpeg": "jpg", "jpg": "jpg", "png": "png", "webp": "webp"}
_PIL_TO_FORMAT = {"JPEG": "jpeg", "PNG": "png", "WEBP": "webp"}


class ImageNotFoundError(Exception):
    """The requested key is not present in the store."""


class ImageStore(Protocol):
    def save(self, key: str, data: bytes) -> None: ...

    def load(self, key: str) -> bytes: ...  # raises ImageNotFoundError

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...  # cleanup after a failed upload only


def image_key(page_id: str, fmt: str) -> str:
    """Build the storage key for a page; ``fmt`` is jpeg/jpg, png or webp."""
    ext = _FORMAT_TO_EXT.get(fmt.lower())
    if ext is None:
        raise ValueError(f"unsupported image format: {fmt!r}")
    key = f"{page_id}.{ext}"
    if not _KEY_RE.match(key):
        raise ValueError(f"invalid image key: {key!r}")
    return key


def image_info(data: bytes) -> tuple[str, int, int]:
    """Return ``(format, width, height)`` with format in jpeg, png, webp."""
    try:
        with Image.open(BytesIO(data)) as img:
            fmt = _PIL_TO_FORMAT.get(img.format or "")
            width, height = img.size
    except Exception as exc:  # Pillow raises several types for bad data
        raise ValueError("image bytes could not be decoded") from exc
    if fmt is None:
        raise ValueError("unsupported image format")
    return fmt, width, height


class LocalImageStore:
    """File-system store rooted at a single directory."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    def _path(self, key: str) -> Path:
        if not isinstance(key, str) or not _KEY_RE.match(key):
            raise ValueError("invalid image key")
        root = self._root.resolve()
        resolved = (root / key).resolve()
        if resolved.parent != root:
            raise ValueError("invalid image key")
        return resolved

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        self._root.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".part")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
            raise

    def load(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise ImageNotFoundError(key) from exc

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            pass
