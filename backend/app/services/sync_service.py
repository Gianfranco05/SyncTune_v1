"""Orchestrates the YouTube -> Spotify flow end to end, for a single video
(spec §12-16, §20-21) and for a whole playlist (spec §8-9). Analyze,
persist a review-able Sync/SyncItem (spec §10, §25), confirm with duplicate
detection (spec §20-21).

This is the only place that combines youtube_service + spotify_service +
matching_service, so the pipeline isn't duplicated across endpoints
(Regla 4) — the playlist flow reuses the exact same per-video matching as
the single-video flow via `_match_candidates`.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models import Sync, SyncItem, SyncItemStatus, SyncStatus
from app.services import (
    correction_service,
    link_service,
    matching_service,
    spotify_service,
    youtube_service,
)

# Synchronous, request/response processing (no background jobs yet — that's
# FASE 13). Each preview handles one BATCH of up to MAX_PLAYLIST_ITEMS
# songs so a request stays fast and Spotify search volume reasonable; a
# longer playlist is worked through batch by batch via `offset` /
# `next_offset` (each batch is its own reviewable, confirmable Sync).
MAX_PLAYLIST_ITEMS = 50
# Ceiling on how many playlist ids we page through on YouTube (1 quota unit
# per 50) — far above any personal playlist, but bounded.
MAX_PLAYLIST_FETCH = 1000
_PLAYLIST_MATCH_CONCURRENCY = 5

# user_id -> (songs matched, songs in the batch) for the preview in flight.
# In memory on purpose: single-process personal app, only used to draw a bar.
playlist_progress: dict[int, tuple[int, int]] = {}
# Sync ids with a confirm in flight (same single-process assumption): the
# status only flips after Spotify answers, so a second confirm must be
# turned away meanwhile.
confirming: set[int] = set()


async def _match_candidates(access_token: str, video: dict, limit: int) -> list[dict]:
    candidates: list[dict] = []
    seen_ids: set[str] = set()
    for query in matching_service.build_search_queries(video["title"], video.get("channel_title")):
        results = await spotify_service.search_tracks(access_token, query, limit=5)
        for r in results:
            if r["id"] not in seen_ids:
                seen_ids.add(r["id"])
                candidates.append(r)
        if len(candidates) >= 8:
            break

    for candidate in candidates:
        score = matching_service.score_candidate(
            video_title=video["title"],
            video_duration_ms=video["duration_ms"],
            candidate_name=candidate["name"],
            candidate_artists=candidate["artists"],
            candidate_album=candidate["album"],
            candidate_duration_ms=candidate["duration_ms"],
            channel_title=video.get("channel_title"),
        )
        candidate["confidence"] = score
        candidate["confidence_level"] = matching_service.confidence_level(score)

    candidates.sort(key=lambda c: c["confidence"], reverse=True)
    return candidates[:limit]


async def analyze_youtube_video(access_token: str, url: str) -> dict:
    """Raises ValueError (bad URL) or youtube_service.VideoNotFoundError."""
    video_id = youtube_service.extract_video_id(url)
    video = await youtube_service.fetch_video_title(video_id)
    candidates = await _match_candidates(access_token, video, limit=5)
    return {"video": video, "candidates": candidates}


def _pending_item(sync_id: int, video: dict, candidates: list[dict] | None) -> SyncItem:
    return SyncItem(
        sync_id=sync_id,
        source_id=video["video_id"],
        source_title=video["title"],
        channel_title=video.get("channel_title"),
        duration_ms=video.get("duration_ms"),
        candidates=candidates,
        status=SyncItemStatus.review,
    )


def get_review(sync: Sync) -> dict:
    """Rebuilds the review screen from what was stored at preview time."""
    items = sorted(sync.items, key=lambda i: i.id)
    return {
        "sync_id": sync.id,
        "source_name": sync.source_name,
        "from_playlist": sync.source_playlist_id is not None,
        "destination_playlist_id": sync.destination_playlist_id,
        "needs_search": any(item.candidates is None for item in items),
        "items": [
            {
                "item_id": item.id,
                "video": {
                    "video_id": item.source_id,
                    "title": item.source_title,
                    "channel_title": item.channel_title or "",
                    "duration_ms": item.duration_ms,
                },
                "candidates": item.candidates or [],
                "draft": item.draft,
            }
            for item in items
        ],
    }


async def search_missing_candidates(db: Session, sync: Sync, access_token: str) -> None:
    """For reviews saved before candidates were persisted. Only items still
    without them are searched, so retrying after a failure resumes."""
    missing = [item for item in sync.items if item.candidates is None]
    if not missing:
        return
    # A video that is private or gone by now is absent from the answer; the
    # stored title is still enough to search with.
    videos = {v["video_id"]: v for v in await youtube_service.fetch_videos_bulk([i.source_id for i in missing])}
    limit = 5 if len(sync.items) == 1 else 3
    semaphore = asyncio.Semaphore(_PLAYLIST_MATCH_CONCURRENCY)

    async def _match_one(item: SyncItem) -> None:
        video = videos.get(item.source_id) or {
            "title": item.source_title,
            "channel_title": item.channel_title,
            "duration_ms": item.duration_ms,
        }
        async with semaphore:
            candidates = await _match_candidates(access_token, video, limit=limit)
        item.channel_title = video.get("channel_title")
        item.duration_ms = video.get("duration_ms")
        item.candidates = candidates

    try:
        await asyncio.gather(*(_match_one(item) for item in missing))
    finally:
        db.commit()


def save_draft(db: Session, sync: Sync, choices: dict[int, dict | None]) -> None:
    """`choices` is {item id: chosen track, or None to skip the song}. Ids
    that aren't in this sync are ignored."""
    for item in sync.items:
        if item.id in choices:
            item.draft = {"track": choices[item.id]}
    db.commit()


def list_not_found(db: Session, user_id: int) -> list[dict]:
    """Songs of confirmed imports for which the search found nothing, newest
    first and once per video, leaving out those that got in some other time."""
    rows = db.execute(
        select(SyncItem, Sync)
        .join(Sync, Sync.id == SyncItem.sync_id)
        .where(Sync.user_id == user_id, Sync.status == SyncStatus.completed)
        .order_by(Sync.created_at.desc(), SyncItem.id)
    ).all()
    seen = {
        item.source_id
        for item, _ in rows
        if item.status in (SyncItemStatus.imported, SyncItemStatus.duplicate)
    }
    songs = []
    for item, sync in rows:
        # candidates NULL: too old to tell "nothing found" from "ignored".
        if item.status != SyncItemStatus.skipped or item.candidates != [] or item.source_id in seen:
            continue
        seen.add(item.source_id)
        songs.append(
            {
                "video_id": item.source_id,
                "title": item.source_title,
                "channel_title": item.channel_title,
                "source_name": sync.source_name,
                "created_at": sync.created_at,
            }
        )
    return songs


def discard_sync(db: Session, sync: Sync) -> Sync:
    # Marked, not deleted: it stays visible in the history.
    sync.status = SyncStatus.cancelled
    db.commit()
    db.refresh(sync)
    logger.info("sync_discarded", extra={"sync_id": sync.id})
    return sync


def create_pending_sync(db: Session, user_id: int, video: dict, candidates: list[dict] | None = None) -> Sync:
    sync = Sync(
        user_id=user_id,
        source="youtube",
        destination="spotify",
        source_name=video["title"],
        status=SyncStatus.review,
    )
    db.add(sync)
    db.flush()

    db.add(_pending_item(sync.id, video, candidates))
    db.commit()
    db.refresh(sync)
    logger.info("sync_started", extra={"sync_id": sync.id, "user_id": user_id, "source": "video"})
    return sync


async def confirm_sync(
    db: Session,
    sync: Sync,
    access_token: str,
    track: dict,
    playlist_id: str,
    playlist_name: str,
) -> Sync:
    item = sync.items[0]

    existing_ids = await spotify_service.get_playlist_track_ids(access_token, playlist_id)
    is_duplicate = track["id"] in existing_ids

    if not is_duplicate:
        await spotify_service.add_track_to_playlist(access_token, playlist_id, track["uri"])

    item.destination_id = track["id"]
    item.destination_title = track["name"]
    item.destination_artist = track["artists"]
    item.confidence = track.get("confidence")
    item.status = SyncItemStatus.duplicate if is_duplicate else SyncItemStatus.imported
    correction_service.remember(db, sync.user_id, item, track)

    sync.destination_name = playlist_name
    sync.destination_playlist_id = playlist_id
    sync.status = SyncStatus.completed
    sync.completed_at = datetime.now(timezone.utc)
    link_service.record_import(db, sync, playlist_id, playlist_name)

    db.commit()
    db.refresh(sync)
    logger.info(
        "sync_completed",
        extra={"sync_id": sync.id, "status": item.status.value, "playlist_id": playlist_id},
    )
    return sync


async def analyze_youtube_playlist(
    spotify_token: str,
    youtube_token: str,
    url: str,
    offset: int = 0,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict:
    """Raises ValueError (bad URL) or youtube_service.PlaylistNotFoundError."""
    playlist_id = youtube_service.extract_playlist_id(url)
    title = await youtube_service.fetch_playlist_title(playlist_id, youtube_token)

    all_video_ids = await youtube_service.fetch_playlist_video_ids(
        playlist_id, youtube_token, max_items=MAX_PLAYLIST_FETCH
    )
    video_ids = all_video_ids[offset : offset + MAX_PLAYLIST_ITEMS]
    next_offset = offset + MAX_PLAYLIST_ITEMS
    if next_offset >= len(all_video_ids):
        next_offset = None

    videos = await youtube_service.fetch_videos_bulk(video_ids)
    items = await match_videos(spotify_token, videos, on_progress)

    return {
        "playlist_id": playlist_id,
        "title": title,
        "total_video_count": len(all_video_ids),
        "offset": offset,
        "next_offset": next_offset,
        "items": items,
    }


async def match_videos(
    spotify_token: str, videos: list[dict], on_progress: Callable[[int, int], None] | None = None
) -> list[dict]:
    """One `{"video", "candidates"}` per video of a playlist batch."""
    semaphore = asyncio.Semaphore(_PLAYLIST_MATCH_CONCURRENCY)

    done = 0
    if on_progress:
        on_progress(done, len(videos))

    async def _match_one(video: dict) -> dict:
        nonlocal done
        async with semaphore:
            candidates = await _match_candidates(spotify_token, video, limit=3)
        done += 1
        if on_progress:
            on_progress(done, len(videos))
        return {"video": video, "candidates": candidates}

    return list(await asyncio.gather(*(_match_one(v) for v in videos)))


def create_pending_playlist_sync(
    db: Session,
    user_id: int,
    playlist_title: str,
    items: list[dict],
    source_playlist_id: str | None = None,
    destination_playlist_id: str | None = None,
) -> tuple[Sync, list[int]]:
    """`destination_playlist_id` is only the suggested one, for a review that
    comes from a linked playlist; confirming sets the real one."""
    sync = Sync(
        user_id=user_id,
        source="youtube",
        destination="spotify",
        source_name=playlist_title,
        source_playlist_id=source_playlist_id,
        destination_playlist_id=destination_playlist_id,
        status=SyncStatus.review,
    )
    db.add(sync)
    db.flush()

    item_ids: list[int] = []
    for entry in items:
        item = _pending_item(sync.id, entry["video"], entry.get("candidates"))
        db.add(item)
        db.flush()
        item_ids.append(item.id)

    db.commit()
    db.refresh(sync)
    logger.info(
        "sync_started",
        extra={"sync_id": sync.id, "user_id": user_id, "source": "playlist", "item_count": len(item_ids)},
    )
    return sync, item_ids


async def confirm_playlist_sync(
    db: Session,
    sync: Sync,
    access_token: str,
    selections: list[dict],
    playlist_id: str,
    playlist_name: str,
) -> Sync:
    items_by_id = {item.id: item for item in sync.items}
    existing_ids = await spotify_service.get_playlist_track_ids(access_token, playlist_id)

    uris_to_add: list[str] = []
    seen_in_batch: set[str] = set()
    chosen: list[tuple[SyncItem, dict]] = []

    for selection in selections:
        item = items_by_id.get(selection["item_id"])
        if item is None:
            continue

        track_id = selection.get("track_id")
        if selection.get("skip") or not track_id:
            item.status = SyncItemStatus.skipped
            continue

        item.destination_id = track_id
        item.destination_title = selection.get("track_name")
        item.destination_artist = selection.get("track_artists")
        item.confidence = selection.get("confidence")
        chosen.append(
            (
                item,
                {
                    "id": track_id,
                    "uri": selection.get("track_uri"),
                    "name": selection.get("track_name"),
                    "artists": selection.get("track_artists"),
                    "album_image": selection.get("track_album_image"),
                },
            )
        )

        if track_id in existing_ids or track_id in seen_in_batch:
            item.status = SyncItemStatus.duplicate
        else:
            item.status = SyncItemStatus.imported
            uris_to_add.append(selection["track_uri"])
            seen_in_batch.add(track_id)

    if uris_to_add:
        await spotify_service.add_tracks_to_playlist(access_token, playlist_id, uris_to_add)

    # Only once Spotify accepted the songs: a failed confirm changes nothing.
    for item, track in chosen:
        correction_service.remember(db, sync.user_id, item, track)

    sync.destination_name = playlist_name
    sync.destination_playlist_id = playlist_id
    sync.status = SyncStatus.completed
    sync.completed_at = datetime.now(timezone.utc)
    link_service.record_import(db, sync, playlist_id, playlist_name)

    db.commit()
    db.refresh(sync)
    logger.info(
        "sync_completed",
        extra={"sync_id": sync.id, "imported": len(uris_to_add), "playlist_id": playlist_id},
    )
    return sync
