import enum
from datetime import datetime

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class SyncItemStatus(str, enum.Enum):
    matched = "matched"
    review = "review"
    not_found = "not_found"
    selected = "selected"
    skipped = "skipped"
    imported = "imported"
    failed = "failed"
    duplicate = "duplicate"


class SyncItem(Base):
    __tablename__ = "sync_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    sync_id: Mapped[int] = mapped_column(ForeignKey("syncs.id", ondelete="CASCADE"))
    source_id: Mapped[str] = mapped_column(String(255))
    source_title: Mapped[str] = mapped_column(String(500))
    source_artist: Mapped[str | None] = mapped_column(String(500), nullable=True)
    destination_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    destination_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    destination_artist: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[SyncItemStatus] = mapped_column(
        Enum(SyncItemStatus, name="sync_item_status_enum"), default=SyncItemStatus.review
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # What the review screen needs to be reopened later. `candidates` NULL
    # means they were never stored; [] means the search found nothing.
    channel_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    candidates: Mapped[list[dict] | None] = mapped_column(JSON(none_as_null=True), nullable=True)

    # What the user chose while reviewing, before confirming:
    # {"track": <candidate>}, or {"track": None} to skip the song. NULL means
    # untouched, so the first candidate is proposed.
    draft: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)

    # When an undo took this imported song out of the playlist.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sync: Mapped["Sync"] = relationship(back_populates="items")
