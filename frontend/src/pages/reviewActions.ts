// Review logic shared by the import screens and by resuming a pending review.
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ApiError,
  confirmPlaylist,
  confirmSync,
  createPlaylist,
  discardSync,
  getPlaylists,
  getSyncDetail,
  saveDraft,
} from '../api'
import { friendlyError } from '../format'
import type { Playlist, PlaylistPreviewItem, ReviewItem, SpotifyTrackCandidate, Sync } from '../types'

// item_id -> chosen candidate, or null to skip that song.
export type Selections = Record<number, SpotifyTrackCandidate | null>

export interface Target {
  id: string
  name: string
}

// Worth a human look: nothing found, or the best match isn't a confident one.
export function isDoubtful(item: PlaylistPreviewItem): boolean {
  // A remembered track was already looked at by the user.
  const top = item.candidates[0]
  return !top?.remembered && top?.confidence_level !== 'alta'
}

export function topPicks(items: PlaylistPreviewItem[]): Selections {
  return Object.fromEntries(items.map((item) => [item.item_id, item.candidates[0] ?? null]))
}

// A reopened review: what the user had chosen, or the top match if untouched.
export function savedPicks(items: ReviewItem[]): Selections {
  return Object.fromEntries(
    items.map((item) => [item.item_id, item.draft ? item.draft.track : (item.candidates[0] ?? null)]),
  )
}

// A hand-picked track, or a remembered one the search did not find, has no
// real match score to record.
function matchScore(candidate: SpotifyTrackCandidate): number | null {
  return candidate.manual || (candidate.remembered && !candidate.confidence) ? null : candidate.confidence
}

export function confirmSong(syncId: number, candidate: SpotifyTrackCandidate, target: Target): Promise<Sync> {
  return confirmSync(syncId, {
    track_id: candidate.id,
    track_uri: candidate.uri,
    track_name: candidate.name,
    track_artists: candidate.artists,
    confidence: matchScore(candidate),
    track_album_image: candidate.album_image,
    playlist_id: target.id,
    playlist_name: target.name,
  })
}

export function confirmBatch(
  syncId: number,
  items: PlaylistPreviewItem[],
  selections: Selections,
  target: Target,
): Promise<Sync> {
  return confirmPlaylist(syncId, {
    playlist_id: target.id,
    playlist_name: target.name,
    selections: items.map((item) => {
      const chosen = selections[item.item_id]
      return {
        item_id: item.item_id,
        track_id: chosen?.id ?? null,
        track_uri: chosen?.uri ?? null,
        track_name: chosen?.name ?? null,
        track_artists: chosen?.artists ?? null,
        confidence: chosen ? matchScore(chosen) : null,
        track_album_image: chosen?.album_image ?? null,
        skip: !chosen,
      }
    }),
  })
}

// Asks first; resolves to null if the user backs out.
export async function discardReview(syncId: number): Promise<Sync | null> {
  if (!window.confirm('¿Descartar esta revisión? No se agrega nada a Spotify y no vas a poder retomarla.')) return null
  return discardSync(syncId)
}

export const NO_DESTINATION_MESSAGE = 'Elegí una playlist o creá una nueva antes de confirmar.'

// The Spotify playlist the songs go to: an existing one, or a new one by name.
export function useDestination() {
  const [playlists, setPlaylists] = useState<Playlist[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [newName, setNewName] = useState('')
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    getPlaylists()
      // Keeps a playlist created meanwhile that Spotify does not list yet.
      .then((list) => setPlaylists((prev) => [...list, ...prev.filter((p) => !list.some((l) => l.id === p.id))]))
      .catch((e) => setError(friendlyError(e)))
  }, [])

  useEffect(load, [load])

  function reload() {
    setError(null)
    load()
  }

  const selectedName = playlists.find((p) => p.id === selectedId)?.name ?? ''

  // Creates the new playlist if that's what was asked; null if nothing was chosen.
  async function resolve(): Promise<Target | null> {
    if (selectedId) return { id: selectedId, name: selectedName }
    if (!newName.trim()) return null
    const created = await createPlaylist(newName.trim())
    setPlaylists((prev) => [...prev, created])
    setSelectedId(created.id)
    setNewName('')
    return { id: created.id, name: created.name }
  }

  return { playlists, selectedId, setSelectedId, selectedName, newName, setNewName, resolve, error, reload }
}

export type Destination = ReturnType<typeof useDestination>

// Saves the user's choices while they review. One request at a time, so an
// older choice can never land after a newer one; what fails stays queued and
// goes out again with the next choice.
export function useDraft() {
  // sync_id -> item_id -> chosen track. A null item_id is a single-song sync's
  // only item: its preview does not say the id.
  const queue = useRef(new Map<number, Map<number | null, SpotifyTrackCandidate | null>>())
  const songItemIds = useRef(new Map<number, number>())
  const saving = useRef(false)
  const changed = useRef(false)
  const [failedSyncIds, setFailedSyncIds] = useState<number[]>([])

  async function songItemId(syncId: number): Promise<number> {
    const known = songItemIds.current.get(syncId)
    if (known !== undefined) return known
    const { id } = (await getSyncDetail(syncId)).items[0]
    songItemIds.current.set(syncId, id)
    return id
  }

  async function flush() {
    if (saving.current) return
    saving.current = true
    while (changed.current) {
      changed.current = false
      for (const [syncId, choices] of [...queue.current]) {
        queue.current.delete(syncId)
        try {
          const items = []
          for (const [itemId, track] of choices) items.push({ item_id: itemId ?? (await songItemId(syncId)), track })
          await saveDraft(syncId, items)
        } catch (e) {
          // Already confirmed or discarded: nothing left to save.
          if (e instanceof ApiError && e.status === 409) continue
          // Choices made meanwhile win over the ones that failed.
          queue.current.set(syncId, new Map([...choices, ...(queue.current.get(syncId) ?? [])]))
        }
      }
    }
    saving.current = false
    setFailedSyncIds([...queue.current.keys()])
  }

  function save(syncId: number, itemId: number | null, track: SpotifyTrackCandidate | null) {
    const choices = queue.current.get(syncId) ?? new Map<number | null, SpotifyTrackCandidate | null>()
    queue.current.set(syncId, choices.set(itemId, track))
    changed.current = true
    void flush()
  }

  return { save, failedSyncIds }
}
