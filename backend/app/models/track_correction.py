from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TrackCorrection(Base):
    """The Spotify track a user chose for a YouTube video instead of the
    app's top suggestion. One per (user, video): the latest choice wins."""

    __tablename__ = "track_corrections"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    # Same shape as a search result (id, uri, name, artists, ...), without a score.
    track: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
