// Reopens a review saved earlier and not yet confirmed.
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { getSyncReview, rematchSync } from '../api'
import { friendlyError } from '../format'
import { loadSettings, type SyncSettings } from '../settings'
import type { SpotifyTrackCandidate, Sync, SyncReview } from '../types'
import ErrorNotice from './ErrorNotice'
import {
  DestinationPicker,
  DoubtfulFilter,
  DraftNotice,
  PlaylistResult,
  PlaylistRows,
  SongResult,
  SongReview,
} from './review'
import {
  confirmBatch,
  confirmSong,
  discardReview,
  isDoubtful,
  NO_DESTINATION_MESSAGE,
  savedPicks,
  useDestination,
  useDraft,
  type Selections,
  type Target,
} from './reviewActions'

export default function ResumeReview() {
  const syncId = Number(useParams().syncId)
  const navigate = useNavigate()
  const [settings] = useState<SyncSettings>(loadSettings)
  const isSimple = settings.displayMode === 'simple'
  const destination = useDestination()
  const draft = useDraft()
  const [review, setReview] = useState<SyncReview | null>(null)
  const [selections, setSelections] = useState<Selections>({})
  const [onlyDoubtful, setOnlyDoubtful] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Sync | null>(null)

  function show(data: SyncReview) {
    setSelections(savedPicks(data.items))
    setReview(data)
  }

  useEffect(() => {
    getSyncReview(syncId)
      .then(show)
      .catch((e) => setError(friendlyError(e)))
  }, [syncId])

  // Preselects the linked destination, only if it is still among the playlists
  // and the user did not start naming a new one while they loaded.
  const suggestedId = review?.destination_playlist_id
  const { playlists, setSelectedId } = destination
  const naming = destination.newName.trim() !== ''
  useEffect(() => {
    if (!naming && suggestedId && playlists.some((p) => p.id === suggestedId)) {
      setSelectedId((current) => current || suggestedId)
    }
  }, [suggestedId, playlists, setSelectedId, naming])

  function choose(itemId: number, candidate: SpotifyTrackCandidate | null) {
    setSelections((prev) => ({ ...prev, [itemId]: candidate }))
    draft.save(syncId, itemId, candidate)
  }

  async function run(action: () => Promise<void>) {
    setLoading(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  // A reopened review always waits for the click, even in fast mode.
  function confirm(send: (target: Target) => Promise<Sync>) {
    return run(async () => {
      const target = await destination.resolve()
      if (!target) {
        setError(NO_DESTINATION_MESSAGE)
        return
      }
      setResult(await send(target))
    })
  }

  const handleDiscard = () =>
    run(async () => {
      if (await discardReview(syncId)) navigate('/history')
    })

  const errorBox = error && <ErrorNotice message={error} />

  if (!review) {
    if (!error) return <p className="loading">Cargando...</p>
    return (
      <div>
        {errorBox}
        <Link to="/history">Volver al historial</Link>
      </div>
    )
  }

  const items = review.items
  const isSong = !review.from_playlist && items.length === 1

  if (result) {
    return isSong ? <SongResult sync={result} /> : <PlaylistResult results={[result]} />
  }

  const doubtfulCount = items.filter(isDoubtful).length

  return (
    <div className="results">
      <div className="review-toolbar">
        <Link to="/history">Volver al historial</Link>
        <button className="button-ghost" onClick={handleDiscard} disabled={loading}>
          Descartar revisión
        </button>
      </div>

      <p className="video-title">
        {isSong ? (
          <>
            Video: <strong>{items[0].video.title}</strong>
            {items[0].video.channel_title && ` — ${items[0].video.channel_title}`}
          </>
        ) : (
          <>
            Playlist: <strong>{review.source_name}</strong> — {items.length} canciones
          </>
        )}
      </p>

      {errorBox}
      <DraftNotice failed={draft.failedSyncIds.includes(syncId)} />

      {items.length === 0 ? (
        <p className="empty-hint">Esta revisión no tiene canciones.</p>
      ) : review.needs_search ? (
        <div className="empty-state">
          <p>
            Esta revisión se guardó sin las coincidencias. Podés buscarlas de nuevo en Spotify para retomarla, o
            descartarla.
          </p>
          <button onClick={() => run(async () => show(await rematchSync(syncId)))} disabled={loading}>
            {loading ? 'Buscando coincidencias…' : 'Buscar de nuevo'}
          </button>
        </div>
      ) : isSong ? (
        <SongReview
          candidates={items[0].candidates}
          selected={selections[items[0].item_id] ?? null}
          onSelect={(candidate) => choose(items[0].item_id, candidate)}
          isSimple={isSimple}
          destination={destination}
          loading={loading}
          onConfirm={() => {
            const chosen = selections[items[0].item_id]
            if (chosen) confirm((target) => confirmSong(syncId, chosen, target))
          }}
        />
      ) : (
        <>
          {!isSimple && (
            <div className="review-toolbar">
              <DoubtfulFilter checked={onlyDoubtful} count={doubtfulCount} onChange={setOnlyDoubtful} />
            </div>
          )}
          {onlyDoubtful && doubtfulCount === 0 && <p className="empty-hint">No hay coincidencias dudosas.</p>}

          <PlaylistRows
            items={onlyDoubtful ? items.filter(isDoubtful) : items}
            selections={selections}
            onSelect={choose}
            isSimple={isSimple}
          />

          <DestinationPicker destination={destination} placeholder="Elegí una playlist destino" />

          <div className="preview-summary">
            <p>
              Se van a agregar {items.filter((item) => selections[item.item_id]).length} de {items.length} canciones
              (el resto quedó en "Ignorar").
              {onlyDoubtful && ' Las filas ocultas también se incluyen.'}
            </p>
            <button
              onClick={() => confirm((target) => confirmBatch(syncId, items, selections, target))}
              disabled={loading}
            >
              Confirmar cambios
            </button>
          </div>
        </>
      )}
    </div>
  )
}
