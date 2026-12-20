import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import Book, Purchase, User
from app.services.access import has_purchased_book

router = APIRouter(prefix="/api/commerce", tags=["Commerce & Checkout"])


@router.post("/purchase/{book_id}", status_code=status.HTTP_201_CREATED)
def purchase_book(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Unlocks a paid Store book for the logged-in user (sandbox checkout)."""
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if book.visibility != "store":
        raise HTTPException(
            status_code=400,
            detail="Only books published to the Store can be purchased.",
        )

    if book.owner_id == current_user.id:
        raise HTTPException(
            status_code=400,
            detail="You are the owner of this book and already have full access.",
        )

    if book.price_paise == 0:
        return {
            "message": "This edition is free to read—no purchase needed.",
            "book_id": book.id,
            "unlocked": True,
        }

    if has_purchased_book(db, current_user, book.id):
        return {
            "message": "You have already unlocked this book.",
            "book_id": book.id,
            "unlocked": True,
        }

    purchase = Purchase(
        user_id=current_user.id,
        book_id=book.id,
        amount_paise=book.price_paise,
        gateway_order_id=f"cp_ord_{uuid.uuid4().hex[:14]}",
        gateway_payment_id=f"cp_pay_{uuid.uuid4().hex[:14]}",
        status="paid",
    )
    db.add(purchase)
    db.commit()
    db.refresh(purchase)

    return {
        "message": f"Unlocked '{book.title}' successfully.",
        "purchase_id": purchase.id,
        "book_id": book.id,
        "amount_rupees": purchase.amount_paise // 100,
        "order_id": purchase.gateway_order_id,
        "status": purchase.status,
        "unlocked": True,
    }


@router.get("/purchases")
def list_my_purchases(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns the logged-in user's completed book purchases."""
    rows = (
        db.query(Purchase)
        .filter(Purchase.user_id == current_user.id, Purchase.status == "paid")
        .order_by(Purchase.purchased_at.desc())
        .all()
    )

    return [
        {
            "purchase_id": p.id,
            "book_id": p.book_id,
            "book_title": p.book.title if p.book else "Deleted Book",
            "amount_rupees": p.amount_paise // 100,
            "order_id": p.gateway_order_id,
            "status": p.status,
            "purchased_at": p.purchased_at.isoformat(),
        }
        for p in rows
    ]