"""Undoes a confirmed import: removes from the target playlist only the songs
that import added.

Spotify removes every occurrence of a URI, so a song is kept whenever taking
it out could destroy a copy this import did not add:
- it appears more than once in the playlist;
- the copy in the playlist is newer than the import (added again by hand,
  or by someone else);
- a later import into the same playlist added it.

The playlist itself is never deleted or unfollowed.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models import Sync, SyncItem, SyncItemStatus
from app.services import spotify_service

# Margin between our clock (`completed_at`) and Spotify's (`added_at`). The
# songs are added before `completed_at` is set, so ours are never later than
# it unless the clocks differ; if they differ more, songs are kept.
_CLOCK_SKEW = timedelta(minutes=2)

KEPT_REPEATED = "Está más de una vez en la playlist."
KEPT_ADDED_AFTER = "Se volvió a agregar después de esta importación."
KEPT_LATER_IMPORT = "La agregó una importación posterior."

# Sync ids with an undo in flight (single process, as sync_service.confirming).
undoing: set[int] = set()


def _utc(value: datetime) -> datetime:
    # SQLite hands back naive datetimes; everything stored here is UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _added_by_then(added_at: str | None, limit: datetime) -> bool:
    """False when unknown: without a date we can't tell the copy is ours."""
    try:
        return _utc(datetime.fromisoformat(added_at.replace("Z", "+00:00"))) <= limit
    except (AttributeError, ValueError):
        return False


def _uri(item: SyncItem) -> str:
    return f"spotify:track:{item.destination_id}"


def _added_later(db: Session, sync: Sync) -> set[str]:
    """Track ids that a later import into the same playlist added."""
    rows = db.execute(
        select(SyncItem.destination_id, Sync.completed_at)
        .join(Sync, Sync.id == SyncItem.sync_id)
        .where(
            Sync.user_id == sync.user_id,
            Sync.id != sync.id,
            Sync.destination_playlist_id == sync.destination_playlist_id,
            SyncItem.status == SyncItemStatus.imported,
            SyncItem.removed_at.is_(None),
        )
    )
    return {track_id for track_id, completed_at in rows if _utc(completed_at) > _utc(sync.completed_at)}


async def plan_undo(db: Session, sync: Sync, access_token: str) -> dict:
    """Reads the playlist and sorts this import's pending songs into
    `removable`, `gone` (no longer there) and `kept` ((item, reason) pairs).
    Changes nothing."""
    entries = await spotify_service.get_playlist_entries(access_token, sync.destination_playlist_id)
    occurrences: dict[str, list[str | None]] = {}
    for entry in entries:
        occurrences.setdefault(entry["uri"], []).append(entry["added_at"])

    later = _added_later(db, sync)
    limit = _utc(sync.completed_at) + _CLOCK_SKEW
    plan: dict = {"removable": [], "gone": [], "kept": []}
    for item in sorted(sync.items, key=lambda i: i.id):
        if item.status != SyncItemStatus.imported or item.removed_at or not item.destination_id:
            continue
        found = occurrences.get(_uri(item), [])
        if not found:
            plan["gone"].append(item)
        elif item.destination_id in later:
            plan["kept"].append((item, KEPT_LATER_IMPORT))
        elif len(found) > 1:
            plan["kept"].append((item, KEPT_REPEATED))
        elif not _added_by_then(found[0], limit):
            plan["kept"].append((item, KEPT_ADDED_AFTER))
        else:
            plan["removable"].append(item)
    return plan


async def undo_sync(db: Session, sync: Sync, access_token: str, approved_item_ids: list[int]) -> dict:
    """Removes the songs that are still safe to remove AND that the user saw
    in the confirmation. Progress is saved per batch; `undone_at` is set only
    once every batch went through, so a failed undo can be retried.

    Returns the plan it acted on, with `removable` narrowed to what was removed.
    """
    plan = await plan_undo(db, sync, access_token)
    approved = set(approved_item_ids)
    plan["removable"] = [item for item in plan["removable"] if item.id in approved]
    now = datetime.now(timezone.utc)

    for item in plan["gone"]:
        item.removed_at = now
    db.commit()

    def _record(uris: list[str]) -> None:
        for item in plan["removable"]:
            if _uri(item) in uris:
                item.removed_at = now
        db.commit()

    await spotify_service.remove_tracks_from_playlist(
        access_token, sync.destination_playlist_id, [_uri(item) for item in plan["removable"]], _record
    )

    # If every song had to be kept, nothing was undone.
    if any(item.removed_at for item in sync.items):
        sync.undone_at = now
        db.commit()
    db.refresh(sync)
    logger.info(
        "sync_undone",
        extra={"sync_id": sync.id, "removed": len(plan["removable"]), "kept": len(plan["kept"])},
    )
    return plan
