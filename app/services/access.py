from sqlalchemy.orm import Session
from app.models import Book, Purchase, User


def has_purchased_book(db: Session, user: User | None, book_id: int) -> bool:
    """Returns True if the logged-in user has a paid purchase record for this book."""
    if not user:
        return False

    purchase = (
        db.query(Purchase)
        .filter(
            Purchase.user_id == user.id,
            Purchase.book_id == book_id,
            Purchase.status == "paid",
        )
        .first()
    )
    return purchase is not None


def can_view_book(user: User | None, book: Book) -> bool:
    """Store books are browsable by everyone; private books only by their owner."""
    if book.visibility == "store":
        return True
    if user and book.owner_id == user.id:
        return True
    return False


def has_full_access(db: Session, user: User | None, book: Book) -> bool:
    """Determines whether the caller can read all pages past the preview limit."""
    if not can_view_book(user, book):
        return False

    # The uploader always has full access to their own book
    if user and book.owner_id == user.id:
        return True

    # Free store books (₹0) are open to everyone
    if book.visibility == "store" and book.price_paise == 0:
        return True

    # Paid store books require a completed purchase
    return has_purchased_book(db, user, book.id)


def get_allowed_page_limit(db: Session, user: User | None, book: Book) -> int:
    """Returns the highest page number the caller is authorized to view or translate."""
    if not can_view_book(user, book):
        return 0

    if has_full_access(db, user, book):
        return book.total_pages

    return min(book.preview_pages, book.total_pages)