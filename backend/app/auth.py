"""Register, log in (OAuth2 password flow, so Swagger's Authorize button works), and the current-user dependency."""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pwdlib import PasswordHash
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from app import config
from app.db import get_session
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])
oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/token")
hasher = PasswordHash.recommended()  # argon2
DUMMY_HASH = hasher.hash("timing-equalizer")  # verify against this when the user doesn't exist


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v) or len(v) > 254:
            raise ValueError("not a valid email address")
        return v


class UserOut(BaseModel):
    id: uuid.UUID
    email: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/register", status_code=201, response_model=UserOut)
def register(body: RegisterIn, session: SessionDep):
    if session.exec(select(User).where(User.email == body.email)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(email=body.email, password_hash=hasher.hash(body.password))
    session.add(user)
    session.commit()
    return UserOut(id=user.id, email=user.email)


@router.post("/token", response_model=Token)
def token(form: Annotated[OAuth2PasswordRequestForm, Depends()], session: SessionDep):
    user = session.exec(select(User).where(User.email == form.username.strip().lower())).first()
    ok = hasher.verify(form.password, user.password_hash if user else DUMMY_HASH)
    if not user or not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password",
                            headers={"WWW-Authenticate": "Bearer"})
    exp = datetime.now(UTC) + timedelta(minutes=config.JWT_MINUTES)
    return Token(access_token=jwt.encode({"sub": str(user.id), "exp": exp}, config.JWT_SECRET, algorithm="HS256"))


def current_user(tok: Annotated[str, Depends(oauth2)], session: SessionDep) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                                 headers={"WWW-Authenticate": "Bearer"})
    try:
        user_id = uuid.UUID(jwt.decode(tok, config.JWT_SECRET, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized from None
    user = session.get(User, user_id)
    if not user:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(current_user)]
