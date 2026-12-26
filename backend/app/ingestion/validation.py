"""Decide what a file IS from its bytes, never from the browser's Content-Type header."""
import io
import re
import zipfile
from pathlib import PurePath

from app.ingestion.types import IngestionError

EXTENSIONS = {
    ".pdf": "pdf", ".docx": "docx", ".txt": "text", ".md": "markdown", ".markdown": "markdown",
    ".csv": "csv", ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".wav": "audio", ".mp3": "audio", ".m4a": "audio", ".ogg": "audio", ".flac": "audio",
    ".vtt": "transcript", ".srt": "transcript",
}
MAX_UNZIPPED = 300 * 1024 * 1024


def _signature_ok(kind: str, ext: str, d: bytes) -> bool:
    if kind == "pdf":
        return b"%PDF-" in d[:1024]
    if kind == "docx":
        return d[:4] == b"PK\x03\x04"
    if kind == "image":
        return {".png": d[:8] == b"\x89PNG\r\n\x1a\n", ".webp": d[:4] == b"RIFF" and d[8:12] == b"WEBP"}.get(
            ext, d[:3] == b"\xff\xd8\xff")
    if kind == "audio":
        return {
            ".wav": d[:4] == b"RIFF" and d[8:12] == b"WAVE",
            ".mp3": d[:3] == b"ID3" or (d[:1] == b"\xff" and d[1] & 0xE0 == 0xE0),
            ".m4a": d[4:8] == b"ftyp", ".ogg": d[:4] == b"OggS", ".flac": d[:4] == b"fLaC",
        }[ext]
    return b"\0" not in d[:8192]


def clean_name(name: str) -> str:
    name = PurePath(name.replace("\\", "/")).name
    return re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "_", name).strip(". ")[:200] or "untitled"


def validate(name: str, data: bytes, max_mb: int) -> tuple[str, str, str]:
    """Returns (clean file name, extension, source type)."""
    name = clean_name(name)
    ext = PurePath(name).suffix.lower()
    kind = EXTENSIONS.get(ext)
    if not kind:
        raise IngestionError(f"Unsupported file type '{ext or name}'")
    if not data:
        raise IngestionError("The file is empty")
    if len(data) > max_mb * 1024 * 1024:
        raise IngestionError(f"The file is larger than {max_mb} MB")
    if len(data) < 12 and kind in {"image", "audio"} or not _signature_ok(kind, ext, data):
        raise IngestionError(f"The file's contents do not look like a valid {ext} file")
    if kind == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                    raise IngestionError("The document expands to an unsafe size")
                if "word/document.xml" not in z.namelist():
                    raise IngestionError("The file is not a Word document")
        except zipfile.BadZipFile:
            raise IngestionError("The Word document is corrupted") from None
    return name, ext, kind
