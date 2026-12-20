from datetime import datetime, timedelta, timezone
import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models import User

AUTH_COOKIE_NAME = "chanakya_pustaka_token"
DEMO_EMAIL = "demo@chanakyapustaka.local"
LEGACY_DEMO_EMAIL = "demo@flipbook.local"
DEMO_PASSWORD = "demo1234"


def hash_password(plain_password: str) -> str:
    """Hashes a plain-text password with a random bcrypt salt."""
    raw = plain_password.encode("utf-8")
    if len(raw) > 72:
        raise ValueError("Password cannot exceed 72 bytes.")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Safely compares a plain-text password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    """Issues a signed JWT containing the user's ID, email, role, and expiry."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Verifies a JWT signature and expiry; returns payload dict or None."""
    try:
        return jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.PyJWTError:
        return None


def set_auth_cookie(response: Response, token: str) -> None:
    """Stores the JWT in an HttpOnly cookie (immune to browser JS theft)."""
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=(settings.APP_ENV == "production"),
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    """Clears the JWT session cookie on logout."""
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")


def extract_token_from_request(request: Request) -> str | None:
    """Reads JWT from either Authorization: Bearer header or HttpOnly cookie."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip()
    return request.cookies.get(AUTH_COOKIE_NAME)


def ensure_demo_user(db: Session) -> User:
    """Ensures the Demo Reader exists and safely migrates the legacy demo email."""
    user = db.query(User).filter(User.email == DEMO_EMAIL).first()
    if not user:
        legacy = db.query(User).filter(User.email == LEGACY_DEMO_EMAIL).first()
        if legacy:
            legacy.email = DEMO_EMAIL
            user = legacy
        else:
            user = User(
                full_name="Demo Reader",
                email=DEMO_EMAIL,
                password_hash=hash_password(DEMO_PASSWORD),
                role="admin",
            )
            db.add(user)
        db.commit()
        db.refresh(user)

    if not user.password_hash.startswith("$2"):
        user.password_hash = hash_password(DEMO_PASSWORD)
        db.commit()
        db.refresh(user)
    return user

def get_current_user_optional(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    """Returns the logged-in User if a valid JWT is present, else None."""
    token = extract_token_from_request(request)
    if not token:
        return None

    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        return None

    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        return None

    return db.query(User).filter(User.id == user_id).first()


def get_current_user(
    user: User | None = Depends(get_current_user_optional),
) -> User:
    """Strict dependency: blocks unauthenticated requests with HTTP 401."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    return user