from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, get_current_user_optional
from app.models import Book, BookPage, User
from app.services.access import can_view_book, get_allowed_page_limit, has_full_access
from app.services.pdf_processor import process_image_files, process_pdf_bytes
from app.services.storage import delete_book_files, serve_image_response

router = APIRouter(prefix="/api/books", tags=["Books"])

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


class PublishSettings(BaseModel):
    """Lets a book owner switch between Private and Storefront pricing."""
    visibility: str = Field(..., pattern="^(private|store)$")
    price_rupees: int = Field(default=0, ge=0, le=50000)
    preview_pages: int = Field(default=settings.PREVIEW_PAGES_LIMIT, ge=1, le=25)


@router.get("/")
def list_books(
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    """Lists Storefront books plus the logged-in user's private library."""
    query = db.query(Book)
    if current_user:
        query = query.filter(
            or_(Book.visibility == "store", Book.owner_id == current_user.id)
        )
    else:
        query = query.filter(Book.visibility == "store")

    books = query.order_by(Book.created_at.desc()).all()
    return [
        {
            "id": b.id,
            "title": b.title,
            "author": b.author,
            "source_type": b.source_type,
            "visibility": b.visibility,
            "price_rupees": b.price_paise // 100,
            "preview_pages": b.preview_pages,
            "total_pages": b.total_pages,
            "is_owner": bool(current_user and b.owner_id == current_user.id),
            "has_full_access": has_full_access(db, current_user, b),
            "cover_url": f"/api/books/{b.id}/cover" if b.cover_key else None,
        }
        for b in books
    ]


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_book(
    title: str = Form(...),
    author: str = Form("Unknown"),
    description: str = Form(""),
    visibility: str = Form("private"),
    price_rupees: int = Form(0),
    preview_pages: int = Form(settings.PREVIEW_PAGES_LIMIT),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Uploads a PDF or image album under the logged-in user's account."""
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one PDF or image.")

    clean_visibility = visibility.strip().lower()
    if clean_visibility not in {"private", "store"}:
        raise HTTPException(status_code=400, detail="visibility must be 'private' or 'store'.")

    if price_rupees < 0:
        raise HTTPException(status_code=400, detail="Price cannot be negative.")

    filenames = [(f.filename or "").lower() for f in files]
    is_pdf = len(files) == 1 and filenames[0].endswith(".pdf")
    is_images = all(Path(name).suffix in ALLOWED_IMAGE_EXTS for name in filenames)

    if not is_pdf and not is_images:
        raise HTTPException(
            status_code=400,
            detail="Upload either ONE .pdf file OR one/more images (.jpg, .png, .webp).",
        )

    book = Book(
        owner_id=current_user.id,
        title=title.strip(),
        author=author.strip() or "Unknown",
        description=description.strip() or None,
        source_type="pdf" if is_pdf else "images",
        visibility=clean_visibility,
        price_paise=(price_rupees * 100) if clean_visibility == "store" else 0,
        preview_pages=max(1, min(preview_pages, 25)),
    )
    db.add(book)
    db.flush()

    try:
        if is_pdf:
            pdf_bytes = await files[0].read()
            pages_data = process_pdf_bytes(book.id, pdf_bytes)
        else:
            raw_images = [await f.read() for f in files]
            pages_data = process_image_files(book.id, raw_images)

        for page in pages_data:
            db.add(
                BookPage(
                    book_id=book.id,
                    page_number=page["page_number"],
                    image_key=page["image_key"],
                    width=page["width"],
                    height=page["height"],
                    text_content=page.get("text_content"),
                )
            )

        book.total_pages = len(pages_data)
        book.cover_key = pages_data[0]["image_key"]
        db.commit()
        db.refresh(book)
    except Exception as exc:
        db.rollback()
        try:
            delete_book_files(book.id)
        except Exception:
            pass
        raise HTTPException(status_code=400, detail=f"Failed to process file(s): {exc}")

    return {
        "id": book.id,
        "title": book.title,
        "author": book.author,
        "source_type": book.source_type,
        "visibility": book.visibility,
        "price_rupees": book.price_paise // 100,
        "preview_pages": book.preview_pages,
        "total_pages": book.total_pages,
        "cover_url": f"/api/books/{book.id}/cover",
    }


@router.patch("/{book_id}/publish")
def update_publish_settings(
    book_id: int,
    payload: PublishSettings,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lets the book owner publish/unpublish a book to the Store and set its price."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if book.owner_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Only the book owner can change publishing settings.",
        )

    book.visibility = payload.visibility
    book.price_paise = (payload.price_rupees * 100) if payload.visibility == "store" else 0
    book.preview_pages = payload.preview_pages
    db.commit()
    db.refresh(book)

    return {
        "id": book.id,
        "title": book.title,
        "visibility": book.visibility,
        "price_rupees": book.price_paise // 100,
        "preview_pages": book.preview_pages,
    }


@router.get("/{book_id}/cover")
def get_book_cover(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    """Streams the book cover image if the caller can view the book."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book or not book.cover_key:
        raise HTTPException(status_code=404, detail="Cover not found.")

    if not can_view_book(current_user, book):
        raise HTTPException(status_code=403, detail="This book is private.")

    return serve_image_response(book.cover_key)


@router.get("/{book_id}/pages/{page_number}")
def get_protected_page_image(
    book_id: int,
    page_number: int,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    """Serves a book page from local disk only after passing paywall checks."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if not can_view_book(current_user, book):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This is a private book. Sign in as its owner to read.",
        )

    allowed_limit = get_allowed_page_limit(db, current_user, book)
    if page_number > allowed_limit:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Free preview ends at page {allowed_limit}. "
                f"Unlock '{book.title}' for ₹{book.price_paise // 100} to read all {book.total_pages} pages."
            ),
        )

    page = (
        db.query(BookPage)
        .filter(BookPage.book_id == book_id, BookPage.page_number == page_number)
        .first()
    )
    if not page:
        raise HTTPException(status_code=404, detail="Page not found.")

    return serve_image_response(page.image_key)


@router.delete("/{book_id}")
def delete_book(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deletes a book from Neon and removes its local page files."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if book.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete books that you uploaded.",
        )

    db.delete(book)
    db.commit()
    delete_book_files(book_id)
    return {"message": f"Deleted '{book.title}' successfully."}