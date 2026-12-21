// YouTube playlists linked to a Spotify one: bring only what was added.
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, checkPlaylistLink, getPlaylistLinks, getPlaylistProgress, removePlaylistLink } from '../api'
import { formatDate, friendlyError } from '../format'
import type { LinkCheck, PlaylistLink, PlaylistProgress } from '../types'
import ErrorNotice from './ErrorNotice'

const PROGRESS_POLL_MS = 700

const songs = (n: number) => (n === 1 ? '1 canción nueva' : `${n} canciones nuevas`)

interface CheckAll {
  current: number
  total: number
  stopping: boolean
}

function summarize(results: LinkCheck[], failed: number, total: number): string {
  // Counts what is left for a later check too: those songs are also new.
  const found = results.map((r) => r.new_count + r.remaining_count).filter((n) => n > 0)
  const newSongs = found.reduce((sum, n) => sum + n, 0)
  const reviewed = results.length + failed
  const parts: string[] = []
  if (reviewed < total) parts.push(`Se revisaron ${reviewed} de ${total} playlists.`)
  if (newSongs > 0) {
    parts.push(`Encontramos ${songs(newSongs)} en ${found.length === 1 ? '1 playlist' : `${found.length} playlists`}.`)
  } else if (results.length > 0) {
    parts.push('No encontramos canciones nuevas.')
  }
  if (failed > 0) parts.push(failed === 1 ? 'Una no se pudo revisar.' : `${failed} no se pudieron revisar.`)
  return parts.join(' ')
}

function without<T>(record: Record<number, T>, id: number): Record<number, T> {
  const { [id]: _removed, ...rest } = record
  return rest
}

function CheckResult({ check }: { check: LinkCheck }) {
  const { sync_id, new_count, remaining_count, pending_count, pending_sync_id, unavailable_count } = check
  return (
    <div className="history-detail" role="status">
      {sync_id !== null && (
        <p>
          {songs(new_count)} para revisar. <Link to={`/history/${sync_id}`}>Revisar y confirmar</Link>
          {remaining_count > 0 && ` · Quedan ${remaining_count} más: después de confirmar, volvé a buscar.`}
        </p>
      )}
      {pending_sync_id !== null && (
        <p>
          {pending_count === 1 ? '1 canción ya está' : `${pending_count} canciones ya están`} en una revisión
          pendiente. <Link to={`/history/${pending_sync_id}`}>Retomar revisión</Link>
        </p>
      )}
      {sync_id === null && pending_sync_id === null && <p>No hay canciones nuevas.</p>}
      {unavailable_count > 0 && (
        <p>Videos privados o borrados en YouTube que no se pueden traer: {unavailable_count}.</p>
      )}
    </div>
  )
}

export default function Links() {
  const [links, setLinks] = useState<PlaylistLink[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [errors, setErrors] = useState<Record<number, string>>({})
  const [checkingId, setCheckingId] = useState<number | null>(null)
  const [progress, setProgress] = useState<PlaylistProgress | null>(null)
  const [checks, setChecks] = useState<Record<number, LinkCheck>>({})
  const [checkAll, setCheckAll] = useState<CheckAll | null>(null)
  const [summary, setSummary] = useState<string | null>(null)
  // Read by the running loop, which would only see old state.
  const stopRequested = useRef(false)
  const mounted = useRef(false)

  const load = useCallback(() => {
    getPlaylistLinks()
      .then(setLinks)
      .catch((e) => setLoadError(friendlyError(e)))
  }, [])

  useEffect(() => {
    mounted.current = true
    load()
    return () => {
      mounted.current = false
    }
  }, [load])

  function retry() {
    setLoadError(null)
    load()
  }

  // Names and the last-synced date may have changed after a check.
  function refreshLinks() {
    getPlaylistLinks()
      .then(setLinks)
      .catch(() => {})
  }

  // Never throws: the error stays under its link and is also returned.
  async function runCheck(linkId: number): Promise<{ check: LinkCheck } | { error: unknown }> {
    setErrors((prev) => without(prev, linkId))
    setChecks((prev) => without(prev, linkId))
    setCheckingId(linkId)
    let running = true
    const poll = setInterval(() => {
      if (!mounted.current) return
      // Only draws the bar: a failed poll must not fail the check. A late
      // answer is dropped, or it would show up in the next link's bar.
      getPlaylistProgress()
        .then((p) => running && setProgress(p))
        .catch(() => {})
    }, PROGRESS_POLL_MS)
    try {
      const check = await checkPlaylistLink(linkId)
      setChecks((prev) => ({ ...prev, [linkId]: check }))
      return { check }
    } catch (error) {
      setErrors((prev) => ({ ...prev, [linkId]: friendlyError(error) }))
      return { error }
    } finally {
      running = false
      clearInterval(poll)
      setProgress(null)
      setCheckingId(null)
    }
  }

  async function handleCheck(linkId: number) {
    setSummary(null)
    const result = await runCheck(linkId)
    if ('check' in result) refreshLinks()
  }

  // One after another: the backend keeps a single progress bar per user.
  async function handleCheckAll(all: PlaylistLink[]) {
    stopRequested.current = false
    setSummary(null)
    setErrors({})
    setChecks({})
    const results: LinkCheck[] = []
    let failed = 0
    for (const [index, link] of all.entries()) {
      setCheckAll({ current: index + 1, total: all.length, stopping: false })
      const result = await runCheck(link.id)
      if (!mounted.current) return
      if ('check' in result) {
        results.push(result.check)
      } else {
        failed++
        // The session or a connection expired: the rest would fail as well.
        if (result.error instanceof ApiError && result.error.status === 401) break
      }
      if (stopRequested.current) break
    }
    setCheckAll(null)
    setSummary(summarize(results, failed, all.length))
    if (results.length > 0) refreshLinks()
  }

  function handleStop() {
    stopRequested.current = true
    setCheckAll((prev) => prev && { ...prev, stopping: true })
  }

  async function handleRemove(link: PlaylistLink) {
    const question = `¿Quitar el vínculo de «${link.youtube_name}»? No se borra nada de Spotify ni del historial.`
    if (!window.confirm(question)) return
    setErrors((prev) => without(prev, link.id))
    try {
      await removePlaylistLink(link.id)
      setLinks((prev) => prev && prev.filter((l) => l.id !== link.id))
    } catch (e) {
      setErrors((prev) => ({ ...prev, [link.id]: friendlyError(e) }))
    }
  }

  if (loadError) return <ErrorNotice message={loadError} onRetry={retry} />
  if (links === null) return <p className="loading">Cargando...</p>

  if (links.length === 0) {
    return (
      <div className="empty-state">
        <p>
          Todavía no tenés playlists vinculadas. Al confirmar la importación de una playlist de YouTube, queda
          vinculada y desde acá podés traer solo las canciones nuevas.
        </p>
        <Link to="/">Importar una playlist</Link>
      </div>
    )
  }

  // Between two links of a run no single check is active.
  const busy = checkingId !== null || checkAll !== null

  return (
    <>
      {links.length > 1 && (
        <div className="review-toolbar">
          <button onClick={() => handleCheckAll(links)} disabled={busy}>
            Buscar novedades en todas
          </button>
          {checkAll && (
            <>
              <span role="status">
                Revisando {checkAll.current} de {checkAll.total}
              </span>
              <button className="link-button" onClick={handleStop} disabled={checkAll.stopping}>
                {checkAll.stopping ? 'Se detiene al terminar esta...' : 'Detener después de esta'}
              </button>
            </>
          )}
        </div>
      )}
      {summary && (
        <p className="result-banner" role="status">
          {summary}
        </p>
      )}
      <ul className="history-list">
        {links.map((link) => (
          <li key={link.id} className="history-item">
            <div className="history-main">
              <strong>{link.youtube_name}</strong>
            </div>
            <div className="history-detail">→ {link.destination_name}</div>
            {link.last_synced_at && (
              <div className="history-meta">Última sincronización: {formatDate(link.last_synced_at)}</div>
            )}
            <div className="review-toolbar history-detail">
              <button onClick={() => handleCheck(link.id)} disabled={busy}>
                Buscar novedades
              </button>
              <button className="link-button" onClick={() => handleRemove(link)} disabled={busy}>
                Quitar vínculo
              </button>
            </div>
            {checkingId === link.id && (
              <div className="progress-box" role="status">
                <span>
                  Buscando novedades…
                  {progress && progress.total > 0 && ` ${progress.done} de ${progress.total}`}
                </span>
                <progress
                  value={progress && progress.total > 0 ? progress.done : undefined}
                  max={progress?.total || 1}
                />
              </div>
            )}
            {checks[link.id] && <CheckResult check={checks[link.id]} />}
            {errors[link.id] && <ErrorNotice message={errors[link.id]} />}
          </li>
        ))}
      </ul>
    </>
  )
}
