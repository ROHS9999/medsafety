"""Brick 37: where uploaded prescription photos live.

PHOTO_STORAGE=disk  (default) photos are files in the uploads folder. Good on your own computer.
PHOTO_STORAGE=db              photos are rows in the table stored_files. Needed on free hosting (for example Render free),
                              where the disk is wiped on every restart or redeploy.

The prescription keeps one text in file_path. A path means 'on disk'. 'db:<name>.<ext>' means 'in the database'.
Photos in the database count against the database size limit (Neon free: 1 GB), so use small photos for a demo.
"""
import os
import tempfile
import uuid
from contextlib import contextmanager
from typing import Optional

from sqlalchemy.orm import Session

import models

DB_PREFIX = "db:"
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".pdf": "application/pdf"}


def storage_mode() -> str:
    value = os.getenv("PHOTO_STORAGE", "disk").strip().lower()
    if value not in ("disk", "db"):
        # A typo must not silently fall back to disk: on free hosting that would lose every photo.
        raise RuntimeError(f"PHOTO_STORAGE must be 'disk' or 'db', not '{value}'.")
    return value


def is_db_key(file_path: Optional[str]) -> bool:
    return bool(file_path) and file_path.startswith(DB_PREFIX)


def media_type(file_path: str) -> str:
    return MEDIA_TYPES.get(os.path.splitext(file_path)[1].lower(), "application/octet-stream")


def save(db: Session, user_id: int, data: bytes, extension: str, upload_dir: str) -> str:
    """Stores the photo and returns the text to keep in prescription.file_path.
    In database mode the row is only added to the session: the caller's commit saves it together with the prescription."""
    if storage_mode() == "db":
        key = f"{DB_PREFIX}{uuid.uuid4().hex}{extension}"
        db.add(models.StoredFile(user_id=user_id, key=key, data=data, size=len(data)))
        return key
    folder = os.path.join(upload_dir, str(user_id))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, uuid.uuid4().hex + extension)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def exists(db: Session, file_path: Optional[str]) -> bool:
    """Is the photo still there? Works for a file on disk and for a photo kept in the database."""
    if not file_path:
        return False
    if is_db_key(file_path):
        return db.query(models.StoredFile.id).filter(models.StoredFile.key == file_path).first() is not None
    return os.path.exists(file_path)

def read(db: Session, file_path: Optional[str]) -> Optional[bytes]:
    if not file_path:
        return None
    if is_db_key(file_path):
        row = db.query(models.StoredFile).filter(models.StoredFile.key == file_path).first()
        return bytes(row.data) if row is not None else None
    if not os.path.exists(file_path):
        return None
    with open(file_path, "rb") as handle:
        return handle.read()


def remove(db: Session, file_path: Optional[str]) -> None:
    """Deletes the photo. In database mode the caller commits."""
    if not file_path:
        return
    if is_db_key(file_path):
        db.query(models.StoredFile).filter(models.StoredFile.key == file_path).delete(synchronize_session=False)
    elif os.path.exists(file_path):
        os.remove(file_path)


@contextmanager
def local_copy(db: Session, file_path: str):
    """Gives the reader a real file path. A photo from the database is written to a temporary file that is
    deleted straight after, even when the reading fails."""
    if not is_db_key(file_path):
        yield file_path
        return
    data = read(db, file_path)
    if data is None:
        raise FileNotFoundError("The photo is not stored any more.")
    handle = tempfile.NamedTemporaryFile(suffix=os.path.splitext(file_path)[1], delete=False)
    try:
        with handle:
            handle.write(data)
        yield handle.name
    finally:
        try:
            os.remove(handle.name)
        except FileNotFoundError:
            pass
