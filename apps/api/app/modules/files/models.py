"""Uploaded files.

Files are kept in Postgres for now: at IIA Uganda's size (about 1,000 members,
a few documents each, 5 MB cap) this needs no extra service and every database
backup includes them. `service.py` is the only code that touches `data`, so
moving to S3/R2 later only changes that module.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.core.db import Base, UUIDPrimaryKeyMixin


class StoredFile(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "stored_files"

    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    # Loaded only when the file itself is downloaded.
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
