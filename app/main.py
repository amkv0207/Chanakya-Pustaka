from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base, engine, get_db
import app.models  # noqa: F401 - loads all 5 models into Base.metadata
from app.routers.auth import router as auth_router
from app.routers.books import router as books_router
from app.routers.commerce import router as commerce_router
from app.routers.pages import router as pages_router
from app.routers.reader import router as reader_router
from app.services.storage import get_storage_mode

Path("uploads").mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Creates missing tables and safely adds any new columns in Neon."""
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(
            text("ALTER TABLE book_pages ADD COLUMN IF NOT EXISTS text_content TEXT")
        )
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Chanakya Pustaka — E-Book Store & Interactive Flipbook Reader API",
    version="0.5.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)

# Register API & Web UI routers
app.include_router(auth_router)
app.include_router(books_router)
app.include_router(commerce_router)
app.include_router(reader_router)
app.include_router(pages_router)


@app.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    result = db.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' ORDER BY table_name"
        )
    )
    tables = [row[0] for row in result.fetchall()]

    return {
        "status": "ok",
        "database": "connected",
        "storage_backend": get_storage_mode(),
        "tables_count": len(tables),
        "tables": tables,
        "app_name": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }