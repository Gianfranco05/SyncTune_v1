from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user_id, get_valid_access_token, get_valid_youtube_access_token
from app.models import PlaylistLink
from app.schemas.link import LinkCheckResponse, PlaylistLinkOut
from app.services import correction_service, link_service, spotify_service, sync_service, youtube_service

router = APIRouter(prefix="/api/links", tags=["links"])


def _get_link(db: Session, link_id: int, user_id: int) -> PlaylistLink:
    """The user's link. Someone else's id is a 404."""
    link = db.get(PlaylistLink, link_id)
    if not link or link.user_id != user_id:
        raise HTTPException(status_code=404, detail="Vínculo no encontrado.")
    return link


@router.get("", response_model=list[PlaylistLinkOut])
def list_links(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    return link_service.list_links(db, user_id)


@router.delete("/{link_id}")
def remove_link(link_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    """Only forgets the link: Spotify and the history are not touched."""
    db.delete(_get_link(db, link_id, user_id))
    db.commit()
    return {"ok": True}


async def _youtube_playlist(playlist_id: str, youtube_token: str) -> tuple[str, list[str]]:
    """The playlist's current title and video ids (without repeats)."""
    gone = HTTPException(
        status_code=404,
        detail="No encontramos esa playlist en YouTube. Puede que se haya borrado o que ya no tengas acceso.",
    )
    try:
        title = await youtube_service.fetch_playlist_title(playlist_id, youtube_token)
        video_ids = await youtube_service.fetch_playlist_video_ids(
            playlist_id, youtube_token, max_items=sync_service.MAX_PLAYLIST_FETCH
        )
    except youtube_service.PlaylistNotFoundError:
        raise gone
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 404:
            raise
        raise gone
    return title, list(dict.fromkeys(video_ids))


async def _check(
    db: Session, link: PlaylistLink, spotify_token: str, youtube_token: str
) -> LinkCheckResponse:
    # The user's list, not GET /playlists/{id}: a playlist "deleted" in
    # Spotify is only unfollowed and still answers by id.
    playlists = await spotify_service.get_user_playlists(spotify_token)
    destination = next((p for p in playlists if p["id"] == link.destination_playlist_id), None)
    if not destination:
        raise HTTPException(
            status_code=409,
            detail=f"«{link.destination_name}» ya no está en tus playlists de Spotify. "
            "Quitá este vínculo e importá la playlist a otra.",
        )
    title, video_ids = await _youtube_playlist(link.youtube_playlist_id, youtube_token)
    link.youtube_name = title
    link.destination_name = destination["name"]

    handled, pending = link_service.known_videos(db, link)
    waiting = [pending[v] for v in video_ids if v in pending]
    new_ids = [v for v in video_ids if v not in handled and v not in pending]
    # Private and deleted videos are absent from the answer. They are asked
    # for again every time, so one that comes back is picked up.
    videos = await youtube_service.fetch_videos_bulk(new_ids)
    batch = videos[: sync_service.MAX_PLAYLIST_ITEMS]
    response = LinkCheckResponse(
        new_count=len(batch),
        remaining_count=len(videos) - len(batch),
        pending_count=len(waiting),
        pending_sync_id=max(waiting, default=None),
        unavailable_count=len(new_ids) - len(videos),
    )
    if not batch:
        if not waiting:
            link.last_synced_at = datetime.now(timezone.utc)
        db.commit()
        return response

    items = await sync_service.match_videos(
        spotify_token,
        batch,
        on_progress=lambda done, total: sync_service.playlist_progress.__setitem__(link.user_id, (done, total)),
    )
    correction_service.apply_to_matches(db, link.user_id, items)
    sync, _ = sync_service.create_pending_playlist_sync(
        db,
        link.user_id,
        title,
        items,
        source_playlist_id=link.youtube_playlist_id,
        destination_playlist_id=link.destination_playlist_id,
    )
    response.sync_id = sync.id
    return response


@router.post("/{link_id}/check", response_model=LinkCheckResponse)
async def check(
    link_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    spotify_token: str = Depends(get_valid_access_token),
    youtube_token: str = Depends(get_valid_youtube_access_token),
):
    """Analyzes only the songs added since the last time, as a pending review.
    Writes nothing to Spotify."""
    link = _get_link(db, link_id, user_id)
    key = (user_id, link.youtube_playlist_id)
    if key in link_service.checking:
        raise HTTPException(status_code=409, detail="Ya se están buscando novedades de esta playlist.")
    link_service.checking.add(key)
    try:
        return await _check(db, link, spotify_token, youtube_token)
    finally:
        link_service.checking.discard(key)
        sync_service.playlist_progress.pop(user_id, None)
