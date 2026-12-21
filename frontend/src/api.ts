import type {
  ConfirmedGroup,
  DashboardResponse,
  DraftItem,
  DuplicatesResponse,
  LinkCheck,
  PlaylistLink,
  RemoveDuplicatesResult,
  MergeConfirmResponse,
  MergePreviewResponse,
  NotFoundSong,
  Playlist,
  PlaylistCompareResponse,
  PlaylistHealthResponse,
  PlaylistPreviewResponse,
  PlaylistProgress,
  PlaylistSelection,
  PlaylistTrack,
  Sync,
  SpotifyMe,
  SyncPreviewResponse,
  SyncReview,
  UndoPreview,
  UndoResult,
  YoutubeMe,
  YoutubePlaylist,
} from './types'

// Empty when the backend also serves this page (docs/DEPLOY.md): same origin.
const BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new ApiError(response.status, body.detail || 'Ocurrió un error inesperado.')
  }
  return response.json() as Promise<T>
}

export function spotifyLoginUrl(): string {
  return `${BASE_URL}/api/spotify/login`
}

export function getSpotifyMe(): Promise<SpotifyMe> {
  return request('/api/spotify/me')
}

export function spotifyLogout(): Promise<{ ok: boolean }> {
  return request('/api/spotify/logout', { method: 'POST' })
}

export function spotifyDisconnect(): Promise<{ ok: boolean }> {
  return request('/api/spotify/disconnect', { method: 'POST' })
}

export function youtubeLoginUrl(): string {
  return `${BASE_URL}/api/youtube/login`
}

export function getYoutubeStatus(): Promise<YoutubeMe> {
  return request('/api/youtube/status')
}

export function getYoutubePlaylists(): Promise<YoutubePlaylist[]> {
  return request('/api/youtube/playlists')
}

export function youtubeDisconnect(): Promise<{ ok: boolean }> {
  return request('/api/youtube/disconnect', { method: 'POST' })
}

export function getPlaylists(): Promise<Playlist[]> {
  return request('/api/spotify/playlists')
}

export function createPlaylist(name: string): Promise<Playlist> {
  return request('/api/spotify/playlists', {
    method: 'POST',
    body: JSON.stringify({ name }),
  })
}

export function previewSync(youtubeUrl: string): Promise<SyncPreviewResponse> {
  return request('/api/sync/preview', {
    method: 'POST',
    body: JSON.stringify({ youtube_url: youtubeUrl }),
  })
}

export interface ConfirmSyncBody {
  track_id: string
  track_uri: string
  track_name: string
  track_artists: string
  confidence: number | null
  track_album_image: string | null
  playlist_id: string
  playlist_name: string
}

export function confirmSync(syncId: number, body: ConfirmSyncBody): Promise<Sync> {
  return request(`/api/sync/${syncId}/confirm`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function getSyncHistory(): Promise<Sync[]> {
  return request('/api/sync/history')
}

export function getSyncDetail(syncId: number): Promise<Sync> {
  return request(`/api/sync/${syncId}`)
}

export function getSyncReview(syncId: number): Promise<SyncReview> {
  return request(`/api/sync/${syncId}/review`)
}

export function rematchSync(syncId: number): Promise<SyncReview> {
  return request(`/api/sync/${syncId}/rematch`, { method: 'POST' })
}

export function saveDraft(syncId: number, items: DraftItem[]): Promise<{ ok: boolean }> {
  return request(`/api/sync/${syncId}/draft`, { method: 'PUT', body: JSON.stringify({ items }) })
}

export function getNotFoundSongs(): Promise<NotFoundSong[]> {
  return request('/api/sync/not-found')
}

export function discardSync(syncId: number): Promise<Sync> {
  return request(`/api/sync/${syncId}/discard`, { method: 'POST' })
}

export function getUndoPreview(syncId: number): Promise<UndoPreview> {
  return request(`/api/sync/${syncId}/undo`)
}

export function undoSync(syncId: number, itemIds: number[]): Promise<UndoResult> {
  return request(`/api/sync/${syncId}/undo`, { method: 'POST', body: JSON.stringify({ item_ids: itemIds }) })
}

export function getPlaylistLinks(): Promise<PlaylistLink[]> {
  return request('/api/links')
}

export function checkPlaylistLink(linkId: number): Promise<LinkCheck> {
  return request(`/api/links/${linkId}/check`, { method: 'POST' })
}

export function removePlaylistLink(linkId: number): Promise<{ ok: boolean }> {
  return request(`/api/links/${linkId}`, { method: 'DELETE' })
}

export function getDashboard(): Promise<DashboardResponse> {
  return request('/api/dashboard')
}

export function getPlaylistProgress(): Promise<PlaylistProgress> {
  return request('/api/sync/playlist/progress')
}

export function previewPlaylist(youtubeUrl: string, offset = 0): Promise<PlaylistPreviewResponse> {
  return request('/api/sync/playlist/preview', {
    method: 'POST',
    body: JSON.stringify({ youtube_url: youtubeUrl, offset }),
  })
}

export function searchTracks(query: string): Promise<PlaylistTrack[]> {
  return request(`/api/spotify/search?${new URLSearchParams({ q: query })}`)
}

export function confirmPlaylist(
  syncId: number,
  body: { playlist_id: string; playlist_name: string; selections: PlaylistSelection[] },
): Promise<Sync> {
  return request(`/api/sync/${syncId}/playlist/confirm`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function comparePlaylists(playlistAId: string, playlistBId: string): Promise<PlaylistCompareResponse> {
  const params = new URLSearchParams({ playlist_a_id: playlistAId, playlist_b_id: playlistBId })
  return request(`/api/playlists/compare?${params}`)
}

export function getPlaylistHealth(playlistId: string): Promise<PlaylistHealthResponse> {
  return request(`/api/playlists/${playlistId}/health`)
}

export function getDuplicates(playlistId: string): Promise<DuplicatesResponse> {
  return request(`/api/playlists/${playlistId}/duplicates`)
}

export function removeDuplicates(playlistId: string, groups: ConfirmedGroup[]): Promise<RemoveDuplicatesResult> {
  return request(`/api/playlists/${playlistId}/duplicates/remove`, {
    method: 'POST',
    body: JSON.stringify({ groups }),
  })
}

export function mergePreview(sourcePlaylistIds: string[], dedupe: boolean): Promise<MergePreviewResponse> {
  return request('/api/playlists/merge/preview', {
    method: 'POST',
    body: JSON.stringify({ source_playlist_ids: sourcePlaylistIds, dedupe }),
  })
}

export function mergeConfirm(body: {
  source_playlist_ids: string[]
  dedupe: boolean
  destination_playlist_id?: string
  new_playlist_name?: string
}): Promise<MergeConfirmResponse> {
  return request('/api/playlists/merge/confirm', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}
