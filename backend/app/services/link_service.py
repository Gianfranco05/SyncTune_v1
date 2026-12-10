"""Linked playlists: bring only what was added to a YouTube playlist.

Which videos are already handled is read from the sync history, so discarding
a review or undoing an import makes its songs new again by itself.

For a link (YouTube playlist -> Spotify playlist), a video is handled when a
confirmed import of that playlist into that destination added it, found it
already there, or skipped it (by choice, or because nothing was found).
A video waiting in an unconfirmed review is left out too.
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PlaylistLink, Sync, SyncItem, SyncItemStatus, SyncStatus

_HANDLED = (SyncItemStatus.imported, SyncItemStatus.duplicate, SyncItemStatus.skipped)

# (user_id, YouTube playlist id) with a check in flight (single process, as
# sync_service.confirming): two at once would analyze the same videos twice.
checking: set[tuple[int, str]] = set()


def _utc(value: datetime) -> datetime:
    # SQLite hands back naive datetimes; everything stored here is UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def list_links(db: Session, user_id: int) -> list[PlaylistLink]:
    return list(
        db.scalars(
            select(PlaylistLink)
            .where(PlaylistLink.user_id == user_id)
            .order_by(PlaylistLink.youtube_name, PlaylistLink.id)
        )
    )


def record_import(db: Session, sync: Sync, playlist_id: str, playlist_name: str) -> None:
    """Creates or refreshes the link of a confirmed playlist import. Imports
    that don't come from a YouTube playlist have none. Does not commit."""
    if not sync.source_playlist_id:
        return
    link = db.scalar(
        select(PlaylistLink).where(
            PlaylistLink.user_id == sync.user_id,
            PlaylistLink.youtube_playlist_id == sync.source_playlist_id,
            PlaylistLink.destination_playlist_id == playlist_id,
        )
    )
    if not link:
        link = PlaylistLink(
            user_id=sync.user_id,
            youtube_playlist_id=sync.source_playlist_id,
            destination_playlist_id=playlist_id,
        )
        db.add(link)
    link.youtube_name = sync.source_name
    link.destination_name = playlist_name
    link.last_synced_at = datetime.now(timezone.utc)


def _removed_by_undo(db: Session, link: PlaylistLink) -> dict[str, datetime]:
    """Track id -> last time an undo found it out of the link's destination."""
    rows = db.execute(
        select(SyncItem.destination_id, SyncItem.removed_at)
        .join(Sync, Sync.id == SyncItem.sync_id)
        .where(
            Sync.user_id == link.user_id,
            Sync.destination_playlist_id == link.destination_playlist_id,
            SyncItem.removed_at.is_not(None),
        )
    )
    removed: dict[str, datetime] = {}
    for track_id, removed_at in rows:
        removed[track_id] = max(_utc(removed_at), removed.get(track_id, _utc(removed_at)))
    return removed


def known_videos(db: Session, link: PlaylistLink) -> tuple[set[str], dict[str, int]]:
    """`(handled video ids, {video id waiting for review: its sync id})`."""
    rows = db.execute(
        select(SyncItem, Sync)
        .join(Sync, Sync.id == SyncItem.sync_id)
        .where(
            Sync.user_id == link.user_id,
            Sync.source_playlist_id == link.youtube_playlist_id,
            Sync.status.in_((SyncStatus.review, SyncStatus.completed)),
        )
        .order_by(Sync.id)
    ).all()
    removed = _removed_by_undo(db, link)
    handled: set[str] = set()
    pending: dict[str, int] = {}
    for item, sync in rows:
        if sync.status == SyncStatus.review:
            # No destination yet unless it came from a check on some link.
            if sync.destination_playlist_id in (None, link.destination_playlist_id):
                pending[item.source_id] = sync.id
        elif sync.destination_playlist_id == link.destination_playlist_id:
            if item.status not in _HANDLED or item.removed_at:
                continue
            # "Already there" stops being true once an undo takes it out.
            if item.status == SyncItemStatus.duplicate:
                removed_at = removed.get(item.destination_id)
                if removed_at and removed_at > _utc(sync.completed_at):
                    continue
            handled.add(item.source_id)
    return handled, {video_id: sync_id for video_id, sync_id in pending.items() if video_id not in handled}
