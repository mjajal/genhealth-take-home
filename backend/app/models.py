"""Tables and API shapes. See docs/03-plan.md "Data model"."""

import uuid
from datetime import UTC, date, datetime

from pydantic import ConfigDict, NaiveDatetime
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # stored as naive UTC (SQLite has no time zones)


class User(SQLModel, table=True):
    __tablename__ = "users"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(unique=True, index=True)
    password_hash: str
    created_at: NaiveDatetime = Field(default_factory=utcnow)


class OrderFields(SQLModel):
    patient_first_name: str | None = None
    patient_last_name: str | None = None
    patient_dob: date | None = None
    provider_name: str | None = None
    provider_npi: str | None = None


class Order(OrderFields, table=True):
    __tablename__ = "orders"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(foreign_key="users.id", index=True)
    status: str = "needs_review"
    issues: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    field_origins: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    extraction: dict | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    source_filename: str | None = None
    source_sha256: str | None = None
    source_pages: int | None = None
    created_at: NaiveDatetime = Field(default_factory=utcnow)
    updated_at: NaiveDatetime = Field(default_factory=utcnow)


class UploadAttempt(SQLModel, table=True):
    __tablename__ = "upload_attempts"
    id: int | None = Field(default=None, primary_key=True)
    user_id: uuid.UUID = Field(index=True)
    created_at: NaiveDatetime = Field(default_factory=utcnow, index=True)


class OrderIn(OrderFields):
    """POST and PATCH body. Unknown keys (status, owner_id...) are rejected."""

    model_config = ConfigDict(extra="forbid")


class OrderOut(OrderFields):
    id: uuid.UUID
    status: str
    issues: list
    field_origins: dict
    extraction: dict | None
    source_filename: str | None
    source_sha256: str | None
    source_pages: int | None
    created_at: datetime
    updated_at: datetime
