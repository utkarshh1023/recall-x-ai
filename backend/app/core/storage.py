"""Uploaded files live outside the web root under random names; user file names are never used as paths."""
import os
from pathlib import Path

from app.core.config import get_settings
from app.models import new_id


def save(user_id: str, data: bytes, extension: str) -> str:
    relative = Path(user_id) / f"{new_id()}{extension}"
    path = get_settings().upload_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)
    return relative.as_posix()


def resolve(relative: str) -> Path:
    root = get_settings().upload_dir.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Path escapes the upload directory")
    return path


def delete(relative: str) -> None:
    """Overwrite, then unlink. On SSDs the overwrite is best effort; use disk encryption as well."""
    if not relative:
        return
    path = resolve(relative)
    if path.exists():
        with path.open("r+b") as f:
            f.write(b"\0" * path.stat().st_size)
            f.flush()
            os.fsync(f.fileno())
        path.unlink()
