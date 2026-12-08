import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  confirmPlaylist,
  createPlaylist,
  getPlaylistProgress,
  getPlaylists,
  getYoutubePlaylists,
  getYoutubeStatus,
  previewPlaylist,
  spotifyLoginUrl,
  youtubeLoginUrl,
} from '../api'
import { CONFIDENCE_LABEL, friendlyError } from '../format'
import { loadSettings, type SyncSettings } from '../settings'
import type {
  Playlist,
  PlaylistPreviewItem,
  PlaylistPreviewResponse,
  PlaylistProgress,
  Sync,
  SpotifyTrackCandidate,
  YoutubePlaylist,
} from '../types'
import ManualSearch from './ManualSearch'

// item_id -> chosen candidate, or null to skip that song.
type Selections = Record<number, SpotifyTrackCandidate | null>

const PROGRESS_POLL_MS = 700

// Worth a human look: nothing found, or the best match isn't a confident one.
function isDoubtful(item: PlaylistPreviewItem): boolean {
  return item.candidates[0]?.confidence_level !== 'alta'
}

function topPicks(batch: PlaylistPreviewResponse): Selections {
  return Object.fromEntries(batch.items.map((item) => [item.item_id, item.candidates[0] ?? null]))
}

export default function PlaylistImport() {
  const [settings] = useState<SyncSettings>(loadSettings)
  const isSimple = settings.displayMode === 'simple'
  const [youtubeConnected, setYoutubeConnected] = useState<boolean | null>(null)
  const [youtubeUrl, setYoutubeUrl] = useState('')
  // Each 50-song batch is its own Sync on the backend; they are reviewed as one list.
  const [batches, setBatches] = useState<PlaylistPreviewResponse[]>([])
  const [previewUrl, setPreviewUrl] = useState('')
  const [analyzing, setAnalyzing] = useState(false)
  const [progress, setProgress] = useState<PlaylistProgress | null>(null)
  const [onlyDoubtful, setOnlyDoubtful] = useState(false)
  const stopRequested = useRef(false)
  const [selections, setSelections] = useState<Selections>({})
  // Candidates picked by hand, per item — offered in that row's dropdown.
  const [manualCandidates, setManualCandidates] = useState<Record<number, SpotifyTrackCandidate[]>>({})
  const [searchingItem, setSearchingItem] = useState<number | null>(null)
  const [playlists, setPlaylists] = useState<Playlist[]>([])
  const [youtubePlaylists, setYoutubePlaylists] = useState<YoutubePlaylist[]>([])
  const [selectedPlaylistId, setSelectedPlaylistId] = useState('')
  const [newPlaylistName, setNewPlaylistName] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Confirmed batches, in the same order as `batches`.
  const [results, setResults] = useState<Sync[]>([])

  useEffect(() => {
    getYoutubeStatus()
      .then((me) => {
        setYoutubeConnected(me.authenticated)
        if (me.authenticated) {
          // Best effort: without the list the user can still paste a URL.
          getYoutubePlaylists()
            .then(setYoutubePlaylists)
            .catch(() => setYoutubePlaylists([]))
        }
      })
      .catch(() => setYoutubeConnected(false))
    getPlaylists().then(setPlaylists).catch(() => setPlaylists([]))
  }, [])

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
    setManualCandidates({})
    setSearchingItem(null)
    setOnlyDoubtful(false)
    try {
      const data = await fetchBatch(url, offset)
      setPreviewUrl(url)
      setSelections(topPicks(data))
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
        setSelections((prev) => ({ ...prev, ...topPicks(data) }))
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
      let playlistId = selectedPlaylistId
      let playlistName = playlists.find((p) => p.id === selectedPlaylistId)?.name ?? ''
      if (!playlistId && newPlaylistName.trim()) {
        const created = await createPlaylist(newPlaylistName.trim())
        playlistId = created.id
        playlistName = created.name
        setPlaylists((prev) => [...prev, created])
        setSelectedPlaylistId(created.id)
        setNewPlaylistName('')
      }
      if (!playlistId) {
        setError('Elegí una playlist o creá una nueva antes de confirmar.')
        return
      }

      // One at a time: duplicate detection must see the previous batch's songs.
      for (const batch of batches.slice(results.length)) {
        const sync = await confirmPlaylist(batch.sync_id, {
          playlist_id: playlistId,
          playlist_name: playlistName,
          selections: batch.items.map((item) => {
            const chosen = selections[item.item_id]
            return {
              item_id: item.item_id,
              track_id: chosen?.id ?? null,
              track_uri: chosen?.uri ?? null,
              track_name: chosen?.name ?? null,
              track_artists: chosen?.artists ?? null,
              // A hand-picked track has no real match score to record.
              confidence: chosen && !chosen.manual ? chosen.confidence : null,
              skip: !chosen,
            }
          }),
        })
        // Recorded right away, so a retry after a failure skips this batch.
        setResults((prev) => [...prev, sync])
      }
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  function pickManual(itemId: number, candidate: SpotifyTrackCandidate) {
    setManualCandidates((prev) => ({ ...prev, [itemId]: [...(prev[itemId] ?? []), candidate] }))
    setSelections((prev) => ({ ...prev, [itemId]: candidate }))
    setSearchingItem(null)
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
  const pendingItems = batches.slice(results.length).flatMap((batch) => batch.items)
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

  if (youtubeConnected === false) {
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
    const counts = { imported: 0, duplicate: 0, skipped: 0 }
    for (const item of results.flatMap((sync) => sync.items)) {
      if (item.status === 'imported') counts.imported++
      else if (item.status === 'duplicate') counts.duplicate++
      else if (item.status === 'skipped') counts.skipped++
    }
    return (
      <div className="result-banner">
        <p>
          ✓ {counts.imported} agregadas, {counts.duplicate} ya existían, {counts.skipped} ignoradas — playlist{' '}
          <strong>{results[0].destination_name}</strong>.
        </p>
        {nextBatch && <p>{nextBatch}</p>}
        <Link to="/history">Ver en el historial</Link>
      </div>
    )
  }

  return (
    <div>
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

      {error && (
        <p className="error">
          {error}{' '}
          {error.includes('YouTube') && (
            <a href={youtubeLoginUrl()} className="link-button">
              Reconectar YouTube
            </a>
          )}
          {error.includes('Spotify') && (
            <a href={spotifyLoginUrl()} className="link-button">
              Reconectar Spotify
            </a>
          )}
        </p>
      )}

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
              <label className="checkbox-inline">
                <input type="checkbox" checked={onlyDoubtful} onChange={(e) => setOnlyDoubtful(e.target.checked)} />
                Ver solo las dudosas ({doubtfulCount})
              </label>
            )}
            {last.next_offset !== null && results.length === 0 && (
              <button className="button-ghost" onClick={handleLoadAll} disabled={loading}>
                Analizar toda la playlist ({last.total_video_count - last.next_offset} más)
              </button>
            )}
          </div>

          {onlyDoubtful && doubtfulCount === 0 && <p className="empty-hint">No hay coincidencias dudosas.</p>}

          <ul className="playlist-rows">
            {visibleItems.map((item) => {
              const chosen = selections[item.item_id]
              const options = [...item.candidates, ...(manualCandidates[item.item_id] ?? [])]
              const canSearch = !isSimple || item.candidates.length === 0
              return (
                <li key={item.item_id} className="playlist-row">
                  <div className="playlist-row-source">{item.video.title}</div>
                  {isSimple ? (
                    <div className="playlist-row-source">{chosen ? `${chosen.name} — ${chosen.artists}` : 'Ignorar'}</div>
                  ) : (
                    <select
                      aria-label={`Coincidencia para ${item.video.title}`}
                      value={chosen ? chosen.id : ''}
                      onChange={(e) => {
                        const candidate = options.find((c) => c.id === e.target.value) ?? null
                        setSelections((prev) => ({ ...prev, [item.item_id]: candidate }))
                      }}
                    >
                      <option value="">Ignorar</option>
                      {options.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name} — {c.artists}
                          {c.manual ? ' (manual)' : ` (${c.confidence.toFixed(0)}%)`}
                        </option>
                      ))}
                    </select>
                  )}
                  {!isSimple &&
                    (chosen ? (
                      chosen.manual ? (
                        <span className="badge">manual</span>
                      ) : (
                        <span
                          className={`badge badge-${chosen.confidence_level}`}
                          title={CONFIDENCE_LABEL[chosen.confidence_level]}
                        >
                          {chosen.confidence.toFixed(0)}%
                        </span>
                      )
                    ) : (
                      <span className="badge">—</span>
                    ))}
                  {canSearch && (
                    <div className="playlist-row-manual">
                      <button
                        className="link-button"
                        onClick={() => setSearchingItem(searchingItem === item.item_id ? null : item.item_id)}
                      >
                        Buscar manualmente
                      </button>
                      {searchingItem === item.item_id && (
                        <ManualSearch onPick={(candidate) => pickManual(item.item_id, candidate)} />
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>

          <div className="playlist-picker">
            <select
              aria-label="Playlist destino en Spotify"
              value={selectedPlaylistId}
              onChange={(e) => setSelectedPlaylistId(e.target.value)}
            >
              <option value="">Elegí una playlist destino</option>
              <optgroup label="♪ Spotify — tus playlists">
                {playlists.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </optgroup>
            </select>
            <span>o</span>
            <input
              type="text"
              placeholder="Nombre de playlist nueva"
              value={newPlaylistName}
              onChange={(e) => setNewPlaylistName(e.target.value)}
            />
          </div>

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
