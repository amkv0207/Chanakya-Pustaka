from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from app.core.database import Base


class Book(Base):
    __tablename__ = "books"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    author = Column(String(120), default="Unknown", nullable=False)
    description = Column(Text, nullable=True)
    source_type = Column(String(20), nullable=False)                    # "pdf" or "images"
    visibility = Column(String(20), default="private", nullable=False)  # "store" or "private"
    price_paise = Column(Integer, default=0, nullable=False)            # 29900 = Rs 299.00
    cover_key = Column(Text, nullable=True)
    total_pages = Column(Integer, default=0, nullable=False)
    preview_pages = Column(Integer, default=5, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    owner = relationship("User", back_populates="books")
    pages = relationship(
        "BookPage",
        back_populates="book",
        cascade="all, delete-orphan",
        order_by="BookPage.page_number",
    )
    purchases = relationship("Purchase", back_populates="book", cascade="all, delete-orphan")
    reading_progress = relationship("ReadingProgress", back_populates="book", cascade="all, delete-orphan")


class BookPage(Base):
    __tablename__ = "book_pages"
    __table_args__ = (
        UniqueConstraint("book_id", "page_number", name="uq_book_page_number"),
    )

    id = Column(Integer, primary_key=True, index=True)
    book_id = Column(Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number = Column(Integer, nullable=False)
    image_key = Column(Text, nullable=False)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    text_content = Column(Text, nullable=True)  # <-- Add this line

    book = relationship("Book", back_populates="pages")