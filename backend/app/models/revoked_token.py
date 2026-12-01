"""
Revoked JWT tracking model for explicit logout, password-change, and admin revocation.
"""
import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.datetime_utils import utc_now


class RevokedToken(Base):
    """Stores revoked JWT IDs (`jti`) until token expiration."""

    __tablename__ = "revoked_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    jti: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), index=True, nullable=True)
    token_type: Mapped[str] = mapped_column(String(16), default="access", nullable=False)
    reason: Mapped[str] = mapped_column(String(64), default="LOGOUT", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
