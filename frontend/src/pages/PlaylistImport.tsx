import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getPlaylistProgress,
  getYoutubePlaylists,
  getYoutubeStatus,
  previewPlaylist,
  youtubeLoginUrl,
} from '../api'
import { friendlyError } from '../format'
import { loadSettings, type SyncSettings } from '../settings'
import type {
  PlaylistPreviewResponse,
  PlaylistProgress,
  SpotifyTrackCandidate,
  Sync,
  YoutubePlaylist,
} from '../types'
import ErrorNotice from './ErrorNotice'
import { DestinationPicker, DoubtfulFilter, DraftNotice, PlaylistResult, PlaylistRows } from './review'
import {
  confirmBatch,
  isDoubtful,
  NO_DESTINATION_MESSAGE,
  topPicks,
  useDestination,
  useDraft,
  type Selections,
} from './reviewActions'

const PROGRESS_POLL_MS = 700

export default function PlaylistImport() {
  const [settings] = useState<SyncSettings>(loadSettings)
  const isSimple = settings.displayMode === 'simple'
  const [youtubeConnected, setYoutubeConnected] = useState<boolean | null>(null)
  // The connection status or the account's playlists could not be loaded.
  const [youtubeError, setYoutubeError] = useState<string | null>(null)
  const [youtubeUrl, setYoutubeUrl] = useState('')
  // Each 50-song batch is its own Sync on the backend; they are reviewed as one list.
  const [batches, setBatches] = useState<PlaylistPreviewResponse[]>([])
  const [previewUrl, setPreviewUrl] = useState('')
  const [analyzing, setAnalyzing] = useState(false)
  const [progress, setProgress] = useState<PlaylistProgress | null>(null)
  const [onlyDoubtful, setOnlyDoubtful] = useState(false)
  const stopRequested = useRef(false)
  const [selections, setSelections] = useState<Selections>({})
  const destination = useDestination()
  const draft = useDraft()
  const [youtubePlaylists, setYoutubePlaylists] = useState<YoutubePlaylist[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Confirmed batches, in the same order as `batches`.
  const [results, setResults] = useState<Sync[]>([])

  // Neither failure hides the form: the user can still paste a URL.
  const loadYoutube = useCallback(() => {
    getYoutubeStatus()
      .then(async (me) => {
        setYoutubeConnected(me.authenticated)
        if (me.authenticated) setYoutubePlaylists(await getYoutubePlaylists())
      })
      .catch((e) => setYoutubeError(friendlyError(e)))
  }, [])

  useEffect(loadYoutube, [loadYoutube])

  // Leaving the screen stops the all-batches loop after the current request.
  useEffect(() => () => void (stopRequested.current = true), [])

  async function fetchBatch(url: string, offset: number): Promise<PlaylistPreviewResponse> {
    setAnalyzing(true)
    const poll = setInterval(() => {
      // Only draws the bar: a failed poll must not fail the preview.
      getPlaylistProgress()
        .then(setProgress)
        .catch(() => {})
    }, PROGRESS_POLL_MS)
    try {
      return await previewPlaylist(url, offset)
    } finally {
      clearInterval(poll)
      setProgress(null)
      setAnalyzing(false)
    }
  }

  async function handlePreview(offset = 0, urlOverride?: string) {
    const url = (urlOverride ?? youtubeUrl).trim()
    if (!url || loading) return
    setLoading(true)
    setError(null)
    setBatches([])
    setResults([])
    setOnlyDoubtful(false)
    try {
      const data = await fetchBatch(url, offset)
      setPreviewUrl(url)
      setSelections(topPicks(data.items))
      setBatches([data])
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  // Analyzes every remaining batch. Nothing is written to Spotify until the
  // user confirms; on error, what was already analyzed stays on screen.
  async function handleLoadAll() {
    stopRequested.current = false
    setLoading(true)
    setError(null)
    try {
      let offset = batches[batches.length - 1]?.next_offset ?? null
      while (offset !== null && !stopRequested.current) {
        const data = await fetchBatch(previewUrl, offset)
        setSelections((prev) => ({ ...prev, ...topPicks(data.items) }))
        setBatches((prev) => [...prev, data])
        offset = data.next_offset
      }
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  async function handleConfirm() {
    if (batches.length === 0) return
    setLoading(true)
    setError(null)
    try {
      const target = await destination.resolve()
      if (!target) {
        setError(NO_DESTINATION_MESSAGE)
        return
      }

      // One at a time: duplicate detection must see the previous batch's songs.
      for (const batch of batches.slice(results.length)) {
        const sync = await confirmBatch(batch.sync_id, batch.items, selections, target)
        // Recorded right away, so a retry after a failure skips this batch.
        setResults((prev) => [...prev, sync])
      }
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  function choose(itemId: number, candidate: SpotifyTrackCandidate | null) {
    setSelections((prev) => ({ ...prev, [itemId]: candidate }))
    const batch = pendingBatches.find((b) => b.items.some((item) => item.item_id === itemId))
    if (batch) draft.save(batch.sync_id, itemId, candidate)
  }

  function pickYoutubePlaylist(id: string) {
    if (!id) return
    const url = `https://www.youtube.com/playlist?list=${id}`
    setYoutubeUrl(url)
    handlePreview(0, url)
  }

  const first = batches[0]
  const last = batches[batches.length - 1]
  const loadedCount = batches.reduce((sum, batch) => sum + batch.items.length, 0)
  const pendingBatches = batches.slice(results.length)
  const pendingItems = pendingBatches.flatMap((batch) => batch.items)
  const doubtfulCount = pendingItems.filter(isDoubtful).length
  const visibleItems = onlyDoubtful ? pendingItems.filter(isDoubtful) : pendingItems

  const nextBatch =
    last && last.next_offset !== null ? (
      <button onClick={() => handlePreview(last.next_offset ?? 0, previewUrl)} disabled={loading}>
        Procesar las siguientes canciones ({last.next_offset + 1}–
        {Math.min(last.next_offset + (last.next_offset - last.offset), last.total_video_count)} de{' '}
        {last.total_video_count})
      </button>
    ) : null

  if (youtubeConnected === false && batches.length === 0) {
    return (
      <div className="empty-state">
        <p>Para importar una playlist completa necesitás conectar tu cuenta de YouTube.</p>
        <a className="button" href={youtubeLoginUrl()}>
          Conectar YouTube
        </a>
      </div>
    )
  }

  if (batches.length > 0 && results.length === batches.length) {
    return <PlaylistResult results={results}>{nextBatch && <p>{nextBatch}</p>}</PlaylistResult>
  }

  return (
    <div>
      {youtubeError && (
        <ErrorNotice
          message={youtubeError}
          onRetry={() => {
            setYoutubeError(null)
            loadYoutube()
          }}
        />
      )}
      {youtubePlaylists.length > 0 && (
        <div className="source-picker">
          <label htmlFor="youtube-playlist">Origen · YouTube</label>
          <select
            id="youtube-playlist"
            value=""
            disabled={loading}
            onChange={(e) => pickYoutubePlaylist(e.target.value)}
          >
            <option value="">Elegí una de tus playlists de YouTube</option>
            <optgroup label="▶ YouTube — tus playlists">
              {youtubePlaylists.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                  {p.video_count != null ? ` (${p.video_count})` : ''}
                </option>
              ))}
            </optgroup>
          </select>
          <span className="source-picker-or">o pegá una URL:</span>
        </div>
      )}
      <div className="search-row">
        <input
          type="text"
          placeholder="Pegá una URL de playlist de YouTube"
          value={youtubeUrl}
          onChange={(e) => setYoutubeUrl(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handlePreview()}
        />
        <button onClick={() => handlePreview()} disabled={loading}>
          Buscar
        </button>
      </div>

      {error && <ErrorNotice message={error} />}

      {analyzing && (
        <div className="progress-box" role="status">
          <span>
            Buscando coincidencias…
            {progress && progress.total > 0 && ` ${progress.done} de ${progress.total}`}
            {first && ` · ${loadedCount} de ${first.total_video_count} ya listas`}
          </span>
          <progress
            value={progress && progress.total > 0 ? progress.done : undefined}
            max={progress?.total || 1}
          />
          {first && (
            <button className="link-button" onClick={() => (stopRequested.current = true)}>
              Detener después de esta tanda
            </button>
          )}
        </div>
      )}

      {first && (
        <div className="results">
          <p className="video-title">
            Playlist: <strong>{first.playlist_title}</strong> — {first.total_video_count} canciones
            {(last.next_offset !== null || first.offset > 0) &&
              ` (analizadas: ${first.offset + 1}–${first.offset + loadedCount})`}
          </p>

          <div className="review-toolbar">
            {!isSimple && (
              <DoubtfulFilter checked={onlyDoubtful} count={doubtfulCount} onChange={setOnlyDoubtful} />
            )}
            {last.next_offset !== null && results.length === 0 && (
              <button className="button-ghost" onClick={handleLoadAll} disabled={loading}>
                Analizar toda la playlist ({last.total_video_count - last.next_offset} más)
              </button>
            )}
          </div>

          {onlyDoubtful && doubtfulCount === 0 && <p className="empty-hint">No hay coincidencias dudosas.</p>}

          <DraftNotice failed={pendingBatches.some((batch) => draft.failedSyncIds.includes(batch.sync_id))} />

          <PlaylistRows
            items={visibleItems}
            selections={selections}
            onSelect={choose}
            isSimple={isSimple}
          />

          <DestinationPicker destination={destination} placeholder="Elegí una playlist destino" />

          <div className="preview-summary">
            <p>
              Se van a agregar {pendingItems.filter((item) => selections[item.item_id]).length} de {pendingItems.length}{' '}
              canciones (el resto quedó en "Ignorar").
              {onlyDoubtful && ' Las filas ocultas también se incluyen.'}
              {last.next_offset !== null && ' Después de confirmar podés seguir con la siguiente tanda.'}
              {results.length > 0 && ' Las tandas ya confirmadas no se vuelven a enviar.'}
            </p>
            <button onClick={handleConfirm} disabled={loading}>
              Confirmar cambios
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
