import uuid
from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional
from sqlalchemy import String, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(256), nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), default="")
    role: Mapped[str] = mapped_column(String(32), default="SOC Analyst", nullable=False)  # Administrator, SOC Analyst, Read-Only Viewer
    customer: Mapped[Optional[str]] = mapped_column(String(128), default=None, nullable=True)  # Multi-tenant / customer scoping
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_invalid_before: Mapped[Optional[datetime]] = mapped_column(DateTime, default=None, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

