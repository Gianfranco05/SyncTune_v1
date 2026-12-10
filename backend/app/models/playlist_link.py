from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PlaylistLink(Base):
    """A YouTube playlist imported into a Spotify playlist, so only its new
    songs can be brought later. Which songs were already handled is not kept
    here: it comes from the sync history (see link_service)."""

    __tablename__ = "playlist_links"
    __table_args__ = (
        UniqueConstraint("user_id", "youtube_playlist_id", "destination_playlist_id", name="uq_playlist_link"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    youtube_playlist_id: Mapped[str] = mapped_column(String(255))
    youtube_name: Mapped[str] = mapped_column(String(500))
    destination_playlist_id: Mapped[str] = mapped_column(String(255))
    destination_name: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Last confirmed import, or last check that found nothing left to bring.
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
