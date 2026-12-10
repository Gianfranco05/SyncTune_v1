from datetime import datetime

from pydantic import BaseModel


class PlaylistLinkOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    youtube_playlist_id: str
    youtube_name: str
    destination_playlist_id: str
    destination_name: str
    last_synced_at: datetime | None


class LinkCheckResponse(BaseModel):
    # The review to confirm; None when there was nothing new to analyze.
    sync_id: int | None = None
    new_count: int = 0
    # New songs left for the next check, beyond this batch.
    remaining_count: int = 0
    # Songs already waiting in an unconfirmed review, and the latest one.
    pending_count: int = 0
    pending_sync_id: int | None = None
    # Private or deleted videos in the YouTube playlist.
    unavailable_count: int = 0
