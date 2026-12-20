from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    clear_auth_cookie,
    create_access_token,
    ensure_demo_user,
    get_current_user,
    hash_password,
    set_auth_cookie,
    verify_password,
)
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=72)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=72)


def _serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_user(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    """Creates a new user account, hashes the password, and signs them in."""
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role="user",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user)
    set_auth_cookie(response, token)

    return {
        "message": "Account created successfully.",
        "user": _serialize_user(user),
        "access_token": token,
        "token_type": "bearer",
    }


@router.post("/login")
def login_user(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    """Authenticates an existing user and issues an HttpOnly JWT session cookie."""
    email = payload.email.strip().lower()

    # Keep Demo Reader login working smoothly if someone types demo credentials
    if email == "demo@flipbook.local":
        ensure_demo_user(db)

    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user)
    set_auth_cookie(response, token)

    return {
        "message": "Signed in successfully.",
        "user": _serialize_user(user),
        "access_token": token,
        "token_type": "bearer",
    }


@router.post("/demo")
def demo_login(response: Response, db: Session = Depends(get_db)):
    """One-click Demo Reader login for instant portfolio walkthroughs."""
    user = ensure_demo_user(db)
    token = create_access_token(user)
    set_auth_cookie(response, token)

    return {
        "message": "Signed in as Demo Reader.",
        "user": _serialize_user(user),
        "access_token": token,
        "token_type": "bearer",
    }


@router.post("/logout")
def logout_user(response: Response):
    """Clears the active JWT cookie."""
    clear_auth_cookie(response)
    return {"message": "Signed out successfully."}


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    """Protected endpoint confirming who is currently logged in."""
    return {"user": _serialize_user(current_user)}