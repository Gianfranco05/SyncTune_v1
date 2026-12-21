from contextlib import contextmanager

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.security import get_current_user_id, get_valid_access_token, get_valid_youtube_access_token
from app.models import Sync, SyncStatus
from app.schemas.sync import (
    DraftRequest,
    NotFoundSong,
    PlaylistConfirmRequest,
    PlaylistPreviewItem,
    PlaylistProgress,
    PlaylistPreviewRequest,
    PlaylistPreviewResponse,
    SyncConfirmRequest,
    SyncOut,
    SyncPreviewRequest,
    SyncPreviewResponse,
    SyncReviewResponse,
    UndoPreviewResponse,
    UndoRequest,
    UndoResponse,
    UndoSong,
)
from app.services import correction_service, spotify_service, sync_service, undo_service, youtube_service

router = APIRouter(prefix="/api/sync", tags=["sync"])


def _get_pending_sync(db: Session, sync_id: int, user_id: int) -> Sync:
    """The user's sync, still awaiting review. Someone else's id is a 404."""
    sync = db.get(Sync, sync_id)
    if not sync or sync.user_id != user_id:
        raise HTTPException(status_code=404, detail="Sincronización no encontrada.")
    if sync.status == SyncStatus.completed:
        raise HTTPException(status_code=409, detail="Esta sincronización ya fue confirmada.")
    if sync.status == SyncStatus.cancelled:
        raise HTTPException(status_code=409, detail="Esta revisión fue descartada.")
    return sync


@contextmanager
def _confirming(sync_id: int):
    if sync_id in sync_service.confirming:
        raise HTTPException(status_code=409, detail="Esta sincronización se está confirmando.")
    sync_service.confirming.add(sync_id)
    try:
        yield
    finally:
        sync_service.confirming.discard(sync_id)


def _get_undoable_sync(db: Session, sync_id: int, user_id: int) -> Sync:
    sync = db.get(Sync, sync_id)
    if not sync or sync.user_id != user_id:
        raise HTTPException(status_code=404, detail="Sincronización no encontrada.")
    if sync.undone_at:
        raise HTTPException(status_code=409, detail="Esta importación ya se deshizo.")
    if sync.status == SyncStatus.completed and not sync.destination_playlist_id:
        raise HTTPException(
            status_code=409,
            detail="Esta importación es anterior a la función de deshacer: no quedó guardada la playlist.",
        )
    if not sync.can_undo:
        raise HTTPException(status_code=409, detail="Esta importación no tiene canciones para quitar.")
    return sync


@contextmanager
def _playlist_must_exist():
    try:
        yield
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 404:
            raise
        raise HTTPException(status_code=404, detail="No encontramos la playlist en Spotify.")


def _undo_song(item, reason: str | None = None) -> UndoSong:
    return UndoSong(
        item_id=item.id,
        title=item.destination_title or item.source_title,
        artists=item.destination_artist,
        reason=reason,
    )


@router.post("/preview", response_model=SyncPreviewResponse)
async def preview(
    body: SyncPreviewRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    access_token: str = Depends(get_valid_access_token),
):
    try:
        result = await sync_service.analyze_youtube_video(access_token, body.youtube_url)
    except ValueError:
        raise HTTPException(status_code=400, detail="El enlace no parece ser una URL válida de YouTube.")
    except youtube_service.VideoNotFoundError:
        raise HTTPException(status_code=404, detail="No encontramos ese video en YouTube.")

    correction_service.apply_to_matches(db, user_id, [result])
    sync = sync_service.create_pending_sync(db, user_id, result["video"], result["candidates"])
    return SyncPreviewResponse(sync_id=sync.id, video=result["video"], candidates=result["candidates"])


@router.post("/{sync_id}/confirm", response_model=SyncOut)
async def confirm(
    sync_id: int,
    body: SyncConfirmRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    access_token: str = Depends(get_valid_access_token),
):
    sync = _get_pending_sync(db, sync_id, user_id)
    track = {
        "id": body.track_id,
        "uri": body.track_uri,
        "name": body.track_name,
        "artists": body.track_artists,
        "confidence": body.confidence,
        "album_image": body.track_album_image,
    }
    with _confirming(sync_id):
        return await sync_service.confirm_sync(db, sync, access_token, track, body.playlist_id, body.playlist_name)


@router.post("/playlist/preview", response_model=PlaylistPreviewResponse)
async def preview_playlist(
    body: PlaylistPreviewRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    spotify_token: str = Depends(get_valid_access_token),
    youtube_token: str = Depends(get_valid_youtube_access_token),
):
    try:
        result = await sync_service.analyze_youtube_playlist(
            spotify_token,
            youtube_token,
            body.youtube_url,
            body.offset,
            on_progress=lambda done, total: sync_service.playlist_progress.__setitem__(user_id, (done, total)),
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="El enlace no parece ser una URL de playlist de YouTube válida.")
    except youtube_service.PlaylistNotFoundError:
        raise HTTPException(status_code=404, detail="No encontramos esa playlist en YouTube.")
    finally:
        sync_service.playlist_progress.pop(user_id, None)

    correction_service.apply_to_matches(db, user_id, result["items"])
    sync, item_ids = sync_service.create_pending_playlist_sync(
        db, user_id, result["title"], result["items"], source_playlist_id=result["playlist_id"]
    )
    return PlaylistPreviewResponse(
        sync_id=sync.id,
        playlist_title=result["title"],
        total_video_count=result["total_video_count"],
        offset=result["offset"],
        next_offset=result["next_offset"],
        items=[
            PlaylistPreviewItem(item_id=item_id, video=entry["video"], candidates=entry["candidates"])
            for item_id, entry in zip(item_ids, result["items"])
        ],
    )


@router.get("/playlist/progress", response_model=PlaylistProgress)
def playlist_progress(user_id: int = Depends(get_current_user_id)):
    done, total = sync_service.playlist_progress.get(user_id, (0, 0))
    return PlaylistProgress(done=done, total=total)


@router.post("/{sync_id}/playlist/confirm", response_model=SyncOut)
async def confirm_playlist(
    sync_id: int,
    body: PlaylistConfirmRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    access_token: str = Depends(get_valid_access_token),
):
    sync = _get_pending_sync(db, sync_id, user_id)
    selections = [s.model_dump() for s in body.selections]
    with _confirming(sync_id):
        return await sync_service.confirm_playlist_sync(
            db, sync, access_token, selections, body.playlist_id, body.playlist_name
        )


@router.get("/{sync_id}/review", response_model=SyncReviewResponse)
def review(sync_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    sync = _get_pending_sync(db, sync_id, user_id)
    correction_service.apply_to_items(db, user_id, sync.items)
    return sync_service.get_review(sync)


@router.post("/{sync_id}/rematch", response_model=SyncReviewResponse)
async def rematch(
    sync_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    access_token: str = Depends(get_valid_access_token),
):
    sync = _get_pending_sync(db, sync_id, user_id)
    await sync_service.search_missing_candidates(db, sync, access_token)
    correction_service.apply_to_items(db, user_id, sync.items)
    return sync_service.get_review(sync)


@router.put("/{sync_id}/draft")
def save_draft(
    sync_id: int,
    body: DraftRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """Keeps what the user chose so far, so a reopened review continues there."""
    sync = _get_pending_sync(db, sync_id, user_id)
    sync_service.save_draft(db, sync, {i.item_id: i.track.model_dump() if i.track else None for i in body.items})
    return {"ok": True}


@router.post("/{sync_id}/discard", response_model=SyncOut)
def discard(sync_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    sync = _get_pending_sync(db, sync_id, user_id)
    if sync_id in sync_service.confirming:
        raise HTTPException(status_code=409, detail="Esta sincronización se está confirmando.")
    return sync_service.discard_sync(db, sync)


@router.get("/{sync_id}/undo", response_model=UndoPreviewResponse)
async def undo_preview(
    sync_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    access_token: str = Depends(get_valid_access_token),
):
    sync = _get_undoable_sync(db, sync_id, user_id)
    with _playlist_must_exist():
        # The current name: the playlist may have been renamed since.
        playlist = await spotify_service.get_playlist(access_token, sync.destination_playlist_id)
        plan = await undo_service.plan_undo(db, sync, access_token)
    return UndoPreviewResponse(
        playlist_name=playlist["name"],
        removable=[_undo_song(item) for item in plan["removable"]],
        gone_count=len(plan["gone"]),
        kept=[_undo_song(item, reason) for item, reason in plan["kept"]],
    )


@router.post("/{sync_id}/undo", response_model=UndoResponse)
async def undo(
    sync_id: int,
    body: UndoRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    access_token: str = Depends(get_valid_access_token),
):
    sync = _get_undoable_sync(db, sync_id, user_id)
    if sync_id in undo_service.undoing:
        raise HTTPException(status_code=409, detail="Esta importación se está deshaciendo.")
    undo_service.undoing.add(sync_id)
    try:
        with _playlist_must_exist():
            plan = await undo_service.undo_sync(db, sync, access_token, body.item_ids)
    finally:
        undo_service.undoing.discard(sync_id)
    return UndoResponse(
        sync=SyncOut.model_validate(sync),
        removed_count=len(plan["removable"]),
        kept=[_undo_song(item, reason) for item, reason in plan["kept"]],
    )


@router.get("/history", response_model=list[SyncOut])
def history(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    return db.scalars(
        select(Sync)
        .where(Sync.user_id == user_id)
        .options(selectinload(Sync.items))
        .order_by(Sync.created_at.desc())
    ).all()


@router.get("/not-found", response_model=list[NotFoundSong])
def not_found(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    return sync_service.list_not_found(db, user_id)


@router.get("/{sync_id}", response_model=SyncOut)
def detail(sync_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    sync = db.scalar(
        select(Sync).where(Sync.id == sync_id, Sync.user_id == user_id).options(selectinload(Sync.items))
    )
    if not sync:
        raise HTTPException(status_code=404, detail="Sincronización no encontrada.")
    return sync
