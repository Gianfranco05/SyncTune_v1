"""Removes duplicates from a playlist, only as the user confirmed them.

Spotify removes EVERY occurrence of a URI and can't remove just one, so to
leave a single copy of a repeated song the URI is removed and added back where
its first copy was. Adding first is not an option: the removal would take the
new copy too. To limit what can be lost:
- one song is out of the playlist at a time, and nothing else is removed until
  it is back;
- if it can't be added back, everything stops and it is reported to the user;
- other versions of a song are removed only after all that went well.

Local files and unavailable tracks are never touched.
"""

import asyncio

import httpx

from app.core.errors import ExternalResponseError
from app.core.logging import logger
from app.services import spotify_service, track_identity_service

# Versions whose durations differ by at most this are taken as one recording.
_SAME_DURATION_MS = 2000
_ADD_ATTEMPTS = 3

SKIPPED_CHANGED = "La playlist cambió desde que la revisaste."
SKIPPED_NOT_DUPLICATE = "Ya no figuran como la misma canción."

_sleep = asyncio.sleep  # module-level so tests can replace it

# Playlist ids with a cleanup in flight (single process, as undo_service).
cleaning: set[str] = set()


async def can_modify(access_token: str, playlist_id: str) -> bool:
    """Only the user's own playlists."""
    me, owner_id = await asyncio.gather(
        spotify_service.get_current_user(access_token),
        spotify_service.get_playlist_owner_id(access_token, playlist_id),
    )
    return me["id"] == owner_id


def _removable_tracks(entries: list[dict]) -> list[dict]:
    """One parsed track per entry (with the URI the playlist holds), leaving
    out every URI that is unavailable somewhere in the playlist."""
    unavailable = {e["uri"] for e in entries if e["track"].get("is_playable") is False}
    return [
        {**spotify_service.parse_track(e["track"]), "uri": e["uri"]} for e in entries if e["uri"] not in unavailable
    ]


def _same_recording(versions: list[dict]) -> bool:
    first = versions[0]
    return all(
        v["name"].casefold() == first["name"].casefold()
        and v["artists"].casefold() == first["artists"].casefold()
        and abs(v["duration_ms"] - first["duration_ms"]) <= _SAME_DURATION_MS
        for v in versions
    )


def _groups(tracks: list[dict]) -> list[list[dict]]:
    """Duplicate groups as lists of versions (one per URI, with `copies`)."""
    groups = []
    for group in track_identity_service.find_duplicates(tracks):
        versions: dict[str, dict] = {}
        for track in group:
            versions.setdefault(track["uri"], {**track, "copies": 0})["copies"] += 1
        groups.append(list(versions.values()))
    return groups


async def get_duplicates(access_token: str, playlist_id: str) -> dict:
    playlist, modifiable = await asyncio.gather(
        spotify_service.get_playlist(access_token, playlist_id),
        can_modify(access_token, playlist_id),
    )
    groups = []
    if modifiable:
        entries = await spotify_service.get_playlist_entries(access_token, playlist_id)
        groups = [
            {"versions": versions, "same_recording": _same_recording(versions)}
            for versions in _groups(_removable_tracks(entries))
        ]
    return {"playlist_name": playlist["name"], "can_modify": modifiable, "groups": groups}


def _plan(tracks: list[dict], requested: list[list[dict]]) -> tuple[list[dict], list[dict], list[dict]]:
    """Checks each confirmed group against the playlist as it is now.

    Returns (`collapse`: songs to leave once, `drop`: songs to remove
    entirely, `skipped`). A group that no longer matches what the user saw is
    skipped whole.
    """
    current = {v["uri"]: (index, v) for index, versions in enumerate(_groups(tracks)) for v in versions}
    copies: dict[str, int] = {}
    names: dict[str, str] = {}
    for track in tracks:
        copies[track["uri"]] = copies.get(track["uri"], 0) + 1
        names[track["uri"]] = track["name"]

    collapse, drop, skipped = [], [], []
    for group in requested:
        reason = None
        if any(copies.get(v["uri"], 0) != v["copies"] for v in group):
            reason = SKIPPED_CHANGED
        elif any(v["uri"] not in current for v in group) or len({current[v["uri"]][0] for v in group}) > 1:
            reason = SKIPPED_NOT_DUPLICATE
        if reason:
            name = next((names[v["uri"]] for v in group if v["uri"] in names), group[0]["uri"])
            skipped.append({"name": name, "reason": reason})
            continue
        for v in group:
            track = current[v["uri"]][1]
            if not v["keep"]:
                drop.append(track)
            elif track["copies"] > 1:
                collapse.append(track)
    return collapse, drop, skipped


async def _is_present(access_token: str, playlist_id: str, uri: str) -> bool | None:
    """None when the playlist can't be read."""
    try:
        entries = await spotify_service.get_playlist_entries(access_token, playlist_id)
    except (httpx.HTTPError, ExternalResponseError):
        return None
    return any(e["uri"] == uri for e in entries)


async def _restore(access_token: str, playlist_id: str, uri: str, position: int) -> bool:
    """Puts back a song that was just removed. False if it could not.

    The last attempt appends at the end, in case the position is the problem.
    Adding it twice is possible if the playlist can't be read in between; that
    is harmless next to losing it.
    """
    for attempt in range(1, _ADD_ATTEMPTS + 1):
        try:
            await spotify_service.insert_track_in_playlist(
                access_token, playlist_id, uri, position if attempt < _ADD_ATTEMPTS else None
            )
            return True
        except Exception:  # whatever it was, the song may be out of the playlist
            logger.warning("dedupe_readd_failed", extra={"uri": uri, "attempt": attempt}, exc_info=True)
        if attempt < _ADD_ATTEMPTS:
            await _sleep(attempt)
        # The failed request may have gone through anyway.
        if await _is_present(access_token, playlist_id, uri):
            return True
    return False


def _rejected(error: Exception) -> bool:
    """True when Spotify answered that it did not do it."""
    return isinstance(error, httpx.HTTPStatusError) and error.response.status_code < 500


async def remove_duplicates(access_token: str, playlist_id: str, requested: list[list[dict]]) -> dict:
    """`requested` holds, per group, the versions the user saw:
    `{"uri", "copies", "keep"}`, with at least one kept.

    Errors before anything was removed propagate; after that the result always
    comes back, so the user learns what happened.
    """
    playlist, entries = await asyncio.gather(
        spotify_service.get_playlist(access_token, playlist_id),
        spotify_service.get_playlist_entries(access_token, playlist_id),
    )
    collapse, drop, skipped = _plan(_removable_tracks(entries), requested)

    # The playlist by position (None for items without a usable track), kept
    # up to date as songs are moved so later positions stay right.
    slots: list[str | None] = [None] * (max((e["position"] for e in entries), default=-1) + 1)
    for e in entries:
        slots[e["position"]] = e["uri"]

    removed = 0
    needs_readd: list[dict] = []
    stopped = False

    for track in collapse:
        uri = track["uri"]
        position = slots.index(uri)
        logger.info("dedupe_removing", extra={"playlist_id": playlist_id, "uri": uri, "position": position})
        try:
            await spotify_service.remove_tracks_from_playlist(access_token, playlist_id, [uri])
        except (httpx.HTTPError, ExternalResponseError) as e:
            logger.warning("dedupe_remove_failed", extra={"uri": uri}, exc_info=True)
            stopped = True
            # Unless Spotify refused, the song may be gone: make sure it isn't.
            if not _rejected(e) and not await _is_present(access_token, playlist_id, uri):
                if not await _restore(access_token, playlist_id, uri, position):
                    needs_readd.append(track)
            break
        if not await _restore(access_token, playlist_id, uri, position):
            needs_readd.append(track)
            stopped = True
            removed += track["copies"] - 1
            break
        removed += track["copies"] - 1
        slots = [s for s in slots if s != uri]
        slots.insert(position, uri)

    if drop and not stopped:
        copies = {t["uri"]: t["copies"] for t in drop}

        def _count(uris: list[str]) -> None:
            nonlocal removed
            removed += sum(copies[uri] for uri in uris)

        try:
            await spotify_service.remove_tracks_from_playlist(access_token, playlist_id, list(copies), _count)
        except (httpx.HTTPError, ExternalResponseError):
            logger.warning("dedupe_remove_failed", extra={"playlist_id": playlist_id}, exc_info=True)
            stopped = True

    logger.info(
        "playlist_deduped",
        extra={"playlist_id": playlist_id, "removed": removed, "lost": len(needs_readd), "stopped": stopped},
    )
    return {
        "playlist_name": playlist["name"],
        "removed_count": removed,
        "needs_readd": needs_readd,
        "skipped": skipped,
        "stopped": stopped,
    }
