export interface SpotifyMe {
  authenticated: boolean
  id?: string | null
  display_name?: string | null
}

export interface YoutubeMe {
  authenticated: boolean
  id?: string | null
  display_name?: string | null
}

export interface YoutubeVideo {
  video_id: string
  title: string
  channel_title: string
  duration_ms: number | null
}

export type ConfidenceLevel = 'alta' | 'media' | 'baja'

export interface SpotifyTrackCandidate {
  id: string
  uri: string
  name: string
  artists: string
  album: string
  album_image: string | null
  external_url: string
  duration_ms: number
  confidence: number
  confidence_level: ConfidenceLevel
  // Picked by hand via "Buscar manualmente": the score is not a real match
  // score, so it is never sent to the backend as a confidence.
  manual?: boolean
  // The user chose this track for this video before; the backend lists it
  // first. Its confidence is 0 when the search did not find it.
  remembered?: boolean
}

export interface Playlist {
  id: string
  name: string
}

export interface PlaylistProgress {
  done: number
  total: number
}

export interface YoutubePlaylist {
  id: string
  title: string
  video_count: number | null
  thumbnail: string | null
}

export interface SyncPreviewResponse {
  sync_id: number
  video: YoutubeVideo
  candidates: SpotifyTrackCandidate[]
}

export type SyncStatus =
  | 'pending'
  | 'analyzing'
  | 'matching'
  | 'review'
  | 'importing'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'cancelled'

export type SyncItemStatus =
  | 'matched'
  | 'review'
  | 'not_found'
  | 'selected'
  | 'skipped'
  | 'imported'
  | 'failed'
  | 'duplicate'

export interface SyncItem {
  id: number
  source_title: string
  source_artist: string | null
  destination_title: string | null
  destination_artist: string | null
  status: SyncItemStatus
  confidence: number | null
  // Set when undoing the import took this song out of the playlist.
  removed_at?: string | null
}

export interface Sync {
  id: number
  source: string
  destination: string
  source_name: string
  destination_name: string | null
  status: SyncStatus
  created_at: string
  completed_at: string | null
  undone_at?: string | null
  can_undo?: boolean
  items: SyncItem[]
}

export interface UndoSong {
  item_id: number
  title: string
  artists: string | null
  // Only on songs that stay in the playlist: why.
  reason: string | null
}

export interface UndoPreview {
  playlist_name: string
  removable: UndoSong[]
  gone_count: number
  kept: UndoSong[]
}

export interface UndoResult {
  sync: Sync
  removed_count: number
  kept: UndoSong[]
}

export interface DashboardStats {
  songs_synced: number
  duplicates_skipped: number
  pending_review: number
  playlists_touched: number
  average_confidence: number | null
  last_sync_at: string | null
}

export interface DashboardResponse {
  stats: DashboardStats
  recent: Sync[]
}

export interface PlaylistPreviewItem {
  item_id: number
  video: YoutubeVideo
  candidates: SpotifyTrackCandidate[]
}

export interface PlaylistPreviewResponse {
  sync_id: number
  playlist_title: string
  total_video_count: number
  offset: number
  next_offset: number | null
  items: PlaylistPreviewItem[]
}

export interface PlaylistLink {
  id: number
  youtube_playlist_id: string
  youtube_name: string
  destination_playlist_id: string
  destination_name: string
  last_synced_at: string | null
}

export interface LinkCheck {
  // The review to confirm; null when there was nothing new to analyze.
  sync_id: number | null
  new_count: number
  remaining_count: number
  pending_count: number
  pending_sync_id: number | null
  unavailable_count: number
}

// What the user chose for a song before confirming; a null track skips it.
export interface Draft {
  track: SpotifyTrackCandidate | null
}

export interface DraftItem extends Draft {
  item_id: number
}

export interface ReviewItem extends PlaylistPreviewItem {
  // Null or missing: the user has not touched this song yet.
  draft?: Draft | null
}

// A song of a confirmed import for which the search found nothing.
export interface NotFoundSong {
  video_id: string
  title: string
  channel_title: string | null
  source_name: string
  created_at: string
}

export interface SyncReview {
  sync_id: number
  source_name: string
  // Reviewed as a list even if it has a single song.
  from_playlist: boolean
  // Suggested destination (reviews from a linked playlist).
  destination_playlist_id: string | null
  // Saved before candidates were stored: they must be searched again.
  needs_search: boolean
  items: ReviewItem[]
}

export interface PlaylistSelection {
  item_id: number
  track_id: string | null
  track_uri: string | null
  track_name: string | null
  track_artists: string | null
  confidence: number | null
  track_album_image: string | null
  skip: boolean
}

export interface PlaylistTrack {
  id: string
  uri: string
  name: string
  artists: string
  album: string
  album_image: string | null
  external_url: string
  duration_ms: number
}

export interface PlaylistCompareResponse {
  playlist_a_name: string
  playlist_b_name: string
  common: PlaylistTrack[]
  only_a: PlaylistTrack[]
  only_b: PlaylistTrack[]
}

export interface DuplicateGroup {
  tracks: PlaylistTrack[]
}

export interface PlaylistHealthResponse {
  playlist_name: string
  total_tracks: number
  duplicate_groups: DuplicateGroup[]
  duplicate_track_count: number
}

export interface DuplicateVersion extends PlaylistTrack {
  copies: number
}

export interface RemovableGroup {
  versions: DuplicateVersion[]
  // Same title, artists and length: safe to preselect keeping just one.
  same_recording: boolean
}

export interface DuplicatesResponse {
  playlist_name: string
  // False for playlists the user does not own.
  can_modify: boolean
  groups: RemovableGroup[]
}

export interface ConfirmedGroup {
  versions: { uri: string; copies: number; keep: boolean }[]
}

export interface RemoveDuplicatesResult {
  playlist_name: string
  removed_count: number
  // Removed and could not be added back.
  needs_readd: PlaylistTrack[]
  skipped: { name: string; reason: string }[]
  stopped: boolean
}

export interface MergePreviewResponse {
  tracks_to_add: number
  duplicates_removed: number
  sample: PlaylistTrack[]
}

export interface MergeConfirmResponse {
  playlist_id: string
  playlist_name: string
  added_count: number
}
