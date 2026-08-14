"""File storage service with a small S3-compatible abstraction.

Default backend is a local volume; switching to S3 is a config change and a
``S3Storage`` implementation that mirrors this interface.
"""
from __future__ import annotations

import shutil
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)


class StorageBackend(ABC):
    @abstractmethod
    def save_bytes(self, relative_path: str, data: bytes) -> str:
        ...

    @abstractmethod
    def save_copy(self, relative_path: str, source: Path) -> str:
        ...

    @abstractmethod
    def read(self, relative_path: str) -> bytes:
        ...

    @abstractmethod
    def resolve(self, relative_path: str) -> Path:
        ...

    @abstractmethod
    def delete(self, relative_path: str) -> None:
        ...


class LocalStorage(StorageBackend):
    """Stores under ``settings.DATA_DIR``, returns storage-relative paths."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _full(self, relative: str) -> Path:
        full = (self.root / relative).resolve()
        if not str(full).startswith(str(self.root.resolve())):
            raise ValueError("path escapes storage root")
        full.parent.mkdir(parents=True, exist_ok=True)
        return full

    def save_bytes(self, relative_path: str, data: bytes) -> str:
        self._full(relative_path).write_bytes(data)
        return relative_path

    def save_copy(self, relative_path: str, source: Path) -> str:
        dest = self._full(relative_path)
        shutil.copyfile(source, dest)
        return relative_path

    def read(self, relative_path: str) -> bytes:
        return self._full(relative_path).read_bytes()

    def resolve(self, relative_path: str) -> Path:
        return self._full(relative_path)

    def delete(self, relative_path: str) -> None:
        path = self._full(relative_path)
        if path.exists():
            path.unlink(missing_ok=True)


_storage: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage
    if _storage is None:
        if settings.STORAGE_BACKEND == "local":
            _storage = LocalStorage(settings.DATA_DIR)
        else:
            from app.services.s3_storage import S3Storage

            _storage = S3Storage()
        log.info("storage backend=%s", settings.STORAGE_BACKEND)
    return _storage


def new_relative_path(kind: str, suffix: str) -> str:
    """e.g. new_relative_path('uploads','.jpg') -> uploads/abc123.jpg"""
    return f"{kind}/{uuid.uuid4().hex}{suffix}"
