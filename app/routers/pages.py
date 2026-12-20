from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user_optional
from app.models import Book, Purchase, ReadingProgress, User
from app.services.access import (
    can_view_book,
    get_allowed_page_limit,
    has_full_access,
)
from app.services.translator import INDIAN_LANGUAGES

router = APIRouter(tags=["Web UI"])
templates = Jinja2Templates(directory="app/templates")


@router.get("/login")
def login_page(
    request: Request,
    current_user: User | None = Depends(get_current_user_optional),
):
    """Renders the Sign-In / Create Account screen (redirects if already logged in)."""
    if current_user:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request=request, name="auth.html", context={})


@router.get("/")
def library_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    """Renders the FOLIO Storefront & Personal Library with live ownership and progress."""
    store_books = (
        db.query(Book)
        .filter(Book.visibility == "store")
        .order_by(Book.created_at.desc())
        .all()
    )

    my_books: list[Book] = []
    purchased_ids: set[int] = set()
    progress_map: dict[int, ReadingProgress] = {}

    if current_user:
        purchased_rows = (
            db.query(Purchase.book_id)
            .filter(Purchase.user_id == current_user.id, Purchase.status == "paid")
            .all()
        )
        purchased_ids = {row[0] for row in purchased_rows}

        owned_books = (
            db.query(Book)
            .filter(Book.owner_id == current_user.id)
            .order_by(Book.created_at.desc())
            .all()
        )
        owned_ids = {b.id for b in owned_books}

        bought_books = []
        if purchased_ids - owned_ids:
            bought_books = (
                db.query(Book)
                .filter(Book.id.in_(purchased_ids - owned_ids))
                .order_by(Book.created_at.desc())
                .all()
            )

        my_books = owned_books + bought_books

        progress_rows = (
            db.query(ReadingProgress)
            .filter(ReadingProgress.user_id == current_user.id)
            .all()
        )
        progress_map = {row.book_id: row for row in progress_rows}

    return templates.TemplateResponse(
        request=request,
        name="library.html",
        context={
            "current_user": current_user,
            "my_books": my_books,
            "store_books": store_books,
            "purchased_ids": purchased_ids,
            "progress_map": progress_map,
        },
    )


@router.get("/reader/{book_id}")
def reader_page(
    book_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    """Opens the book in the Reader Studio, sending ONLY authorized page URLs."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if not can_view_book(current_user, book):
        if not current_user:
            return RedirectResponse(url=f"/login?next=/reader/{book_id}", status_code=302)
        raise HTTPException(status_code=403, detail="This is a private book owned by another user.")

    full_access = has_full_access(db, current_user, book)
    allowed_limit = get_allowed_page_limit(db, current_user, book)
    is_preview_locked = (not full_access) and (book.total_pages > allowed_limit)

    last_page = 1
    bookmarks: list[int] = []

    if current_user:
        progress = (
            db.query(ReadingProgress)
            .filter(
                ReadingProgress.user_id == current_user.id,
                ReadingProgress.book_id == book_id,
            )
            .first()
        )
        if progress:
            last_page = min(max(progress.last_page, 1), max(allowed_limit, 1))
            bookmarks = sorted(
                p for p in (progress.bookmarks or []) if 1 <= p <= allowed_limit
            )

    # Strictly include ONLY authorized pages so locked pages are never exposed to the browser
    pages_data = [
        {
            "page_number": p.page_number,
            "image_url": f"/api/books/{book.id}/pages/{p.page_number}",
        }
        for p in book.pages
        if p.page_number <= allowed_limit
    ]

    languages = [
        {"code": code, "name": info["name"], "native": info["native"]}
        for code, info in INDIAN_LANGUAGES.items()
    ]

    return templates.TemplateResponse(
        request=request,
        name="reader.html",
        context={
            "book": book,
            "current_user": current_user,
            "pages_data": pages_data,
            "last_page": last_page,
            "bookmarks": bookmarks,
            "languages": languages,
            "has_full_access": full_access,
            "allowed_limit": allowed_limit,
            "is_preview_locked": is_preview_locked,
            "price_rupees": book.price_paise // 100,
        },
    )