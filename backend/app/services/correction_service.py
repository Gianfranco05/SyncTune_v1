"""Remembers the user's manual corrections, per YouTube video.

The rule: a confirmed track that differs from the one offered first is
stored; the stored one is then offered first. So confirming what was offered
changes nothing, any other choice overwrites, and a skipped song (never
passed to `remember`) leaves the memory alone.

This relies on `SyncItem.candidates` holding exactly what the user was shown,
which is why the remembered track is applied before candidates are stored
(preview) or sent back (reopening a review).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SyncItem, TrackCorrection


def _offer_first(candidates: list[dict], track: dict) -> list[dict]:
    """A copy of `candidates` with the remembered track first and flagged."""
    match = next((c for c in candidates if c["id"] == track["id"]), None)
    # Not among the search results: there is no match score for it. Zero keeps
    # fast mode from ever confirming it by itself.
    first = {**(match or {**track, "confidence": 0.0, "confidence_level": "baja"}), "remembered": True}

    rest = []
    for candidate in candidates:
        if candidate["id"] == track["id"]:
            continue
        # A previously remembered track that was never a search result goes away.
        if candidate.get("remembered") and not candidate["confidence"]:
            continue
        rest.append({**candidate, "remembered": False})
    return [first, *rest]


def _load(db: Session, user_id: int, video_ids: list[str]) -> dict[str, dict]:
    rows = db.scalars(
        select(TrackCorrection).where(TrackCorrection.user_id == user_id, TrackCorrection.video_id.in_(video_ids))
    )
    return {row.video_id: row.track for row in rows}


def apply_to_matches(db: Session, user_id: int, matches: list[dict]) -> None:
    """`matches` are freshly analyzed `{"video", "candidates"}` entries."""
    remembered = _load(db, user_id, [m["video"]["video_id"] for m in matches])
    for match in matches:
        track = remembered.get(match["video"]["video_id"])
        if track:
            match["candidates"] = _offer_first(match["candidates"], track)


def apply_to_items(db: Session, user_id: int, items: list[SyncItem]) -> None:
    """For a stored review, which may predate the correction."""
    remembered = _load(db, user_id, [item.source_id for item in items])
    for item in items:
        track = remembered.get(item.source_id)
        # None: not searched yet, the review screen asks to search first.
        if track and item.candidates is not None:
            item.candidates = _offer_first(item.candidates, track)
    db.commit()


def remember(db: Session, user_id: int, item: SyncItem, track: dict) -> None:
    """Called with a confirmed (not skipped) track. Does not commit."""
    if item.candidates is None:
        return
    if item.candidates and item.candidates[0]["id"] == track["id"]:
        return

    known = next((c for c in item.candidates if c["id"] == track["id"]), {})
    stored = {
        "id": track["id"],
        "uri": track["uri"],
        "name": track["name"],
        "artists": track["artists"],
        "album": known.get("album", ""),
        "album_image": known.get("album_image") or track.get("album_image"),
        "external_url": known.get("external_url") or f"https://open.spotify.com/track/{track['id']}",
        "duration_ms": known.get("duration_ms", 0),
    }

    row = db.get(TrackCorrection, (user_id, item.source_id))
    if row:
        row.track = stored
    else:
        db.add(TrackCorrection(user_id=user_id, video_id=item.source_id, track=stored))
    # So the same video appearing twice in a batch finds this row.
    db.flush()
