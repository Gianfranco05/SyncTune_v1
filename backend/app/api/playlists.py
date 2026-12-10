from fastapi import APIRouter, Depends, HTTPException

from app.core.security import get_valid_access_token
from app.schemas.playlist import (
    DuplicatesResponse,
    MergeConfirmRequest,
    MergeConfirmResponse,
    MergePreviewRequest,
    MergePreviewResponse,
    PlaylistCompareResponse,
    PlaylistHealthResponse,
    RemoveDuplicatesRequest,
    RemoveDuplicatesResponse,
)
from app.services import dedupe_service, playlist_service

router = APIRouter(prefix="/api/playlists", tags=["playlists"])


@router.get("/compare", response_model=PlaylistCompareResponse)
async def compare(
    playlist_a_id: str,
    playlist_b_id: str,
    access_token: str = Depends(get_valid_access_token),
):
    return await playlist_service.compare_playlists(access_token, playlist_a_id, playlist_b_id)


@router.get("/{playlist_id}/health", response_model=PlaylistHealthResponse)
async def health(playlist_id: str, access_token: str = Depends(get_valid_access_token)):
    return await playlist_service.get_playlist_health(access_token, playlist_id)


@router.get("/{playlist_id}/duplicates", response_model=DuplicatesResponse)
async def duplicates(playlist_id: str, access_token: str = Depends(get_valid_access_token)):
    return await dedupe_service.get_duplicates(access_token, playlist_id)


@router.post("/{playlist_id}/duplicates/remove", response_model=RemoveDuplicatesResponse)
async def remove_duplicates(
    playlist_id: str,
    body: RemoveDuplicatesRequest,
    access_token: str = Depends(get_valid_access_token),
):
    if not await dedupe_service.can_modify(access_token, playlist_id):
        raise HTTPException(status_code=403, detail="Solo podés quitar duplicados de playlists que creaste vos.")
    if playlist_id in dedupe_service.cleaning:
        raise HTTPException(status_code=409, detail="Ya se están quitando duplicados de esta playlist.")
    dedupe_service.cleaning.add(playlist_id)
    try:
        groups = [[v.model_dump() for v in group.versions] for group in body.groups]
        return await dedupe_service.remove_duplicates(access_token, playlist_id, groups)
    finally:
        dedupe_service.cleaning.discard(playlist_id)


@router.post("/merge/preview", response_model=MergePreviewResponse)
async def merge_preview(body: MergePreviewRequest, access_token: str = Depends(get_valid_access_token)):
    if len(body.source_playlist_ids) < 2:
        raise HTTPException(status_code=400, detail="Elegí al menos 2 playlists para fusionar.")
    return await playlist_service.merge_preview(access_token, body.source_playlist_ids, body.dedupe)


@router.post("/merge/confirm", response_model=MergeConfirmResponse)
async def merge_confirm(body: MergeConfirmRequest, access_token: str = Depends(get_valid_access_token)):
    if len(body.source_playlist_ids) < 2:
        raise HTTPException(status_code=400, detail="Elegí al menos 2 playlists para fusionar.")
    if not body.destination_playlist_id and not body.new_playlist_name:
        raise HTTPException(status_code=400, detail="Indicá una playlist destino o un nombre para la nueva playlist.")
    return await playlist_service.merge_confirm(
        access_token,
        body.source_playlist_ids,
        body.dedupe,
        body.destination_playlist_id,
        body.new_playlist_name,
    )
