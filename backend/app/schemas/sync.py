from datetime import datetime

from pydantic import BaseModel, Field

from app.models import SyncItemStatus, SyncStatus
from app.schemas.spotify import SpotifyTrackCandidate
from app.schemas.youtube import YoutubeVideo


class SyncPreviewRequest(BaseModel):
    youtube_url: str


class SyncPreviewResponse(BaseModel):
    sync_id: int
    video: YoutubeVideo
    candidates: list[SpotifyTrackCandidate]


class SyncConfirmRequest(BaseModel):
    track_id: str
    track_uri: str
    track_name: str
    track_artists: str
    confidence: float | None = None
    # Only used to show the cover when this choice is remembered.
    track_album_image: str | None = None
    playlist_id: str
    playlist_name: str


class SyncItemOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    source_title: str
    source_artist: str | None
    destination_title: str | None
    destination_artist: str | None
    status: SyncItemStatus
    confidence: float | None
    removed_at: datetime | None


class SyncOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    source: str
    destination: str
    source_name: str
    destination_name: str | None
    status: SyncStatus
    created_at: datetime
    completed_at: datetime | None
    undone_at: datetime | None
    can_undo: bool
    items: list[SyncItemOut] = []


class UndoSong(BaseModel):
    item_id: int
    title: str
    artists: str | None
    # Only on songs that are kept in the playlist: why.
    reason: str | None = None


class UndoPreviewResponse(BaseModel):
    playlist_name: str
    removable: list[UndoSong]
    gone_count: int
    kept: list[UndoSong]


class UndoRequest(BaseModel):
    # What the user confirmed; nothing outside this list is removed.
    item_ids: list[int]


class UndoResponse(BaseModel):
    sync: SyncOut
    removed_count: int
    kept: list[UndoSong]


class PlaylistProgress(BaseModel):
    done: int
    total: int


class PlaylistPreviewRequest(BaseModel):
    youtube_url: str
    # Start of the batch, for playlists longer than one batch (see
    # sync_service.MAX_PLAYLIST_ITEMS).
    offset: int = Field(default=0, ge=0)


class PlaylistPreviewItem(BaseModel):
    item_id: int
    video: YoutubeVideo
    candidates: list[SpotifyTrackCandidate]


class Draft(BaseModel):
    # None: the user chose to skip the song.
    track: SpotifyTrackCandidate | None


class DraftItem(Draft):
    item_id: int


class DraftRequest(BaseModel):
    items: list[DraftItem]


class ReviewItem(PlaylistPreviewItem):
    # None: the user has not touched this song yet.
    draft: Draft | None


class NotFoundSong(BaseModel):
    video_id: str
    title: str
    channel_title: str | None
    source_name: str
    created_at: datetime


class PlaylistPreviewResponse(BaseModel):
    sync_id: int
    playlist_title: str
    total_video_count: int
    offset: int
    next_offset: int | None
    items: list[PlaylistPreviewItem]


class SyncReviewResponse(BaseModel):
    sync_id: int
    source_name: str
    # Reviewed as a list even if it has a single song.
    from_playlist: bool
    # Suggested destination (reviews from a linked playlist).
    destination_playlist_id: str | None
    # Saved before candidates were stored: they must be searched again.
    needs_search: bool
    items: list[ReviewItem]


class PlaylistSelection(BaseModel):
    item_id: int
    track_id: str | None = None
    track_uri: str | None = None
    track_name: str | None = None
    track_artists: str | None = None
    confidence: float | None = None
    track_album_image: str | None = None
    skip: bool = False


class PlaylistConfirmRequest(BaseModel):
    playlist_id: str
    playlist_name: str
    selections: list[PlaylistSelection]
