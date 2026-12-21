import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getSyncHistory } from '../api'
import { formatDate, friendlyError, statusKey, statusLabel } from '../format'
import type { Sync } from '../types'
import ErrorNotice from './ErrorNotice'
import { discardReview } from './reviewActions'
import { undoImport } from './undoActions'

export default function History() {
  const [syncs, setSyncs] = useState<Sync[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [undoingId, setUndoingId] = useState<number | null>(null)
  const [undoMessage, setUndoMessage] = useState<{ syncId: number; text: string } | null>(null)

  const load = useCallback(() => {
    getSyncHistory()
      .then(setSyncs)
      .catch((e) => setError(e instanceof ApiError ? e.message : 'No pudimos cargar el historial.'))
  }, [])

  useEffect(load, [load])

  function retry() {
    setError(null)
    load()
  }

  async function handleDiscard(syncId: number) {
    setActionError(null)
    try {
      const discarded = await discardReview(syncId)
      if (discarded) setSyncs((prev) => prev && prev.map((s) => (s.id === syncId ? discarded : s)))
    } catch (e) {
      setActionError(friendlyError(e))
    }
  }

  async function handleUndo(syncId: number) {
    setActionError(null)
    setUndoMessage(null)
    setUndoingId(syncId)
    try {
      const { sync, message } = await undoImport(syncId)
      if (sync) setSyncs((prev) => prev && prev.map((s) => (s.id === syncId ? sync : s)))
      if (message) setUndoMessage({ syncId, text: message })
    } catch (e) {
      setActionError(friendlyError(e))
      // Part of the songs may be gone already: show what was recorded.
      getSyncHistory()
        .then(setSyncs)
        .catch(() => {})
    } finally {
      setUndoingId(null)
    }
  }

  if (error) return <ErrorNotice message={error} onRetry={retry} />
  if (syncs === null) return <p className="loading">Cargando...</p>

  if (syncs.length === 0) {
    return (
      <div className="empty-state">
        <p>Todavía no sincronizaste ninguna canción.</p>
      </div>
    )
  }

  return (
    <>
      <p className="connections-note">
        <Link to="/not-found">Ver canciones sin coincidencia</Link>
      </p>
      {actionError && <ErrorNotice message={actionError} />}
      <ul className="history-list">
        {syncs.map((sync) => {
          // A playlist sync can have many items — a single video sync has
          // exactly one. Summarize the former instead of only ever showing
          // the first song and silently hiding the rest.
          const isBatch = sync.items.length > 1
          const item = sync.items[0]
          // Nothing was imported yet (or ever), so there are no results to count.
          const unconfirmed = sync.status === 'review' || sync.status === 'cancelled'
          const counts = isBatch
            ? sync.items.reduce(
                (acc, i) => {
                  if (i.status === 'imported') acc.imported++
                  else if (i.status === 'duplicate') acc.duplicate++
                  else if (i.status === 'skipped') acc.skipped++
                  return acc
                },
                { imported: 0, duplicate: 0, skipped: 0 },
              )
            : null

          const removed = sync.items.filter((i) => i.removed_at).length
          // Confirmed before the playlist was recorded: there is nothing safe to undo.
          const tooOld =
            sync.status === 'completed' &&
            !sync.undone_at &&
            sync.can_undo === false &&
            sync.items.some((i) => i.status === 'imported' && !i.removed_at)

          return (
            <li key={sync.id} className="history-item">
              <div className="history-main">
                <strong>{sync.source_name}</strong>
                <span className={`status status-${statusKey(sync)}`}>{statusLabel(sync)}</span>
              </div>
              {counts ? (
                <div className="history-detail">
                  {sync.items.length} canciones
                  {!unconfirmed &&
                    ` — ${counts.imported} agregadas, ${counts.duplicate} ya existían, ${counts.skipped} ignoradas`}
                </div>
              ) : (
                item?.destination_title && (
                  <div className="history-detail">
                    → {item.destination_title} ({item.destination_artist}){' '}
                    {item.status === 'duplicate' && <em>ya existía</em>}
                    {item.confidence != null && <span> · {item.confidence.toFixed(0)}% de confianza</span>}
                  </div>
                )
              )}
              <div className="history-meta">
                {sync.destination_name && <span>Playlist: {sync.destination_name} · </span>}
                {formatDate(sync.created_at)}
              </div>
              {removed > 0 && (
                <div className="history-detail">
                  Quitadas de la playlist: {removed}
                  {!sync.undone_at && ' (deshacer quedó a medias)'}
                </div>
              )}
              {sync.can_undo && (
                <div className="history-detail">
                  <button className="link-button" onClick={() => handleUndo(sync.id)} disabled={undoingId !== null}>
                    {undoingId === sync.id ? 'Deshaciendo...' : 'Deshacer importación'}
                  </button>
                </div>
              )}
              {tooOld && (
                <div className="history-meta">No se puede deshacer: se importó antes de que existiera esta función.</div>
              )}
              {undoMessage?.syncId === sync.id && (
                <div className="history-detail" role="status" style={{ whiteSpace: 'pre-line' }}>
                  {undoMessage.text}
                </div>
              )}
              {sync.status === 'review' && (
                <div className="review-toolbar history-detail">
                  <Link to={`/history/${sync.id}`}>Retomar revisión</Link>
                  <button className="link-button" onClick={() => handleDiscard(sync.id)}>
                    Descartar
                  </button>
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </>
  )
}
