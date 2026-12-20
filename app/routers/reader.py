from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, get_current_user_optional
from app.models import Book, BookPage, ReadingProgress, User
from app.services.access import can_view_book, get_allowed_page_limit
from app.services.translator import INDIAN_LANGUAGES, translate_text

router = APIRouter(prefix="/api/reader", tags=["Reader & Tools"])


class ProgressUpdate(BaseModel):
    """Validates JSON sent when saving current page or bookmarks."""
    last_page: int | None = Field(default=None, ge=1)
    bookmarks: list[int] | None = None


class TranslateRequest(BaseModel):
    """Validates JSON sent when translating a book page or custom text."""
    page_number: int = Field(default=1, ge=1)
    target_lang: str = Field(default="kn")
    custom_text: str | None = None


@router.get("/languages")
def list_languages():
    """Returns the 10 supported Indian languages."""
    return [
        {"code": code, "name": info["name"], "native": info["native"]}
        for code, info in INDIAN_LANGUAGES.items()
    ]


@router.get("/{book_id}/progress")
def get_reading_progress(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetches saved last_page and bookmarks for the logged-in user."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if not can_view_book(current_user, book):
        raise HTTPException(status_code=403, detail="This book is private.")

    progress = (
        db.query(ReadingProgress)
        .filter(
            ReadingProgress.user_id == current_user.id,
            ReadingProgress.book_id == book_id,
        )
        .first()
    )

    return {
        "book_id": book_id,
        "last_page": progress.last_page if progress else 1,
        "bookmarks": sorted(progress.bookmarks) if (progress and progress.bookmarks) else [],
        "total_pages": book.total_pages,
    }


@router.put("/{book_id}/progress")
def save_reading_progress(
    book_id: int,
    payload: ProgressUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upserts reading progress and bookmarks for the logged-in user."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if not can_view_book(current_user, book):
        raise HTTPException(status_code=403, detail="This book is private.")

    allowed_limit = max(get_allowed_page_limit(db, current_user, book), 1)

    progress = (
        db.query(ReadingProgress)
        .filter(
            ReadingProgress.user_id == current_user.id,
            ReadingProgress.book_id == book_id,
        )
        .first()
    )

    if not progress:
        progress = ReadingProgress(
            user_id=current_user.id,
            book_id=book_id,
            last_page=1,
            bookmarks=[],
        )
        db.add(progress)

    if payload.last_page is not None:
        progress.last_page = min(max(payload.last_page, 1), allowed_limit)

    if payload.bookmarks is not None:
        clean_bookmarks = sorted({p for p in payload.bookmarks if 1 <= p <= allowed_limit})
        progress.bookmarks = clean_bookmarks

    db.commit()
    db.refresh(progress)

    return {
        "book_id": book_id,
        "last_page": progress.last_page,
        "bookmarks": progress.bookmarks,
    }


@router.post("/{book_id}/translate")
def translate_book_page(
    book_id: int,
    payload: TranslateRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    """Translates an authorized page's PDF text into one of 10 Indian languages."""
    if payload.target_lang not in INDIAN_LANGUAGES:
        raise HTTPException(status_code=400, detail="Unsupported target language.")

    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if not can_view_book(current_user, book):
        raise HTTPException(status_code=403, detail="This book is private.")

    source_text = (payload.custom_text or "").strip()

    if not source_text:
        allowed_limit = get_allowed_page_limit(db, current_user, book)
        if payload.page_number > allowed_limit:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"Unlock '{book.title}' to translate pages past page {allowed_limit}.",
            )

        page = (
            db.query(BookPage)
            .filter(
                BookPage.book_id == book_id,
                BookPage.page_number == payload.page_number,
            )
            .first()
        )
        if not page:
            raise HTTPException(status_code=404, detail="Page not found.")
        source_text = (page.text_content or "").strip()

    if not source_text:
        return {
            "has_text": False,
            "page_number": payload.page_number,
            "target_lang": payload.target_lang,
            "language_name": INDIAN_LANGUAGES[payload.target_lang]["name"],
            "original_text": "",
            "translated_text": "",
            "message": (
                "No extractable text found on this page (it may be an image/scanned page). "
                "You can paste text manually below."
            ),
        }

    try:
        translated = translate_text(source_text, payload.target_lang)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Translation service error: {exc}")

    return {
        "has_text": True,
        "page_number": payload.page_number,
        "target_lang": payload.target_lang,
        "language_name": INDIAN_LANGUAGES[payload.target_lang]["name"],
        "language_native": INDIAN_LANGUAGES[payload.target_lang]["native"],
        "original_text": source_text,
        "translated_text": translated,
    }