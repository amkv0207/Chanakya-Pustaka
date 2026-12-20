import shutil
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response

UPLOAD_ROOT = Path("uploads")


def get_storage_mode() -> str:
    """Reports active storage backend for /health diagnostics."""
    return "local"


def upload_bytes(
    key: str,
    data: bytes,
    content_type: str = "image/webp",
) -> None:
    """Saves page image bytes to the local uploads/ directory."""
    dest_path = UPLOAD_ROOT / key
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(data)


def delete_book_files(book_id: int) -> None:
    """Deletes all local page images for a book."""
    shutil.rmtree(UPLOAD_ROOT / "books" / str(book_id), ignore_errors=True)


def serve_image_response(key: str) -> Response:
    """Streams a protected book page or cover directly from local disk."""
    file_path = UPLOAD_ROOT / key
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Image file missing on disk.")

    return FileResponse(
        file_path,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=3600"},
    )