// YouTube playlists linked to a Spotify one: bring only what was added.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  checkPlaylistLink,
  getPlaylistLinks,
  getPlaylistProgress,
  removePlaylistLink,
  spotifyLoginUrl,
  youtubeLoginUrl,
} from '../api'
import { formatDate, friendlyError } from '../format'
import type { LinkCheck, PlaylistLink, PlaylistProgress } from '../types'

const PROGRESS_POLL_MS = 700

const songs = (n: number) => (n === 1 ? '1 canción nueva' : `${n} canciones nuevas`)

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
  const [error, setError] = useState<{ linkId: number; text: string } | null>(null)
  const [checkingId, setCheckingId] = useState<number | null>(null)
  const [progress, setProgress] = useState<PlaylistProgress | null>(null)
  const [checks, setChecks] = useState<Record<number, LinkCheck>>({})

  useEffect(() => {
    getPlaylistLinks()
      .then(setLinks)
      .catch((e) => setLoadError(friendlyError(e)))
  }, [])

  async function handleCheck(linkId: number) {
    setError(null)
    setChecks(({ [linkId]: _old, ...rest }) => rest)
    setCheckingId(linkId)
    const poll = setInterval(() => {
      // Only draws the bar: a failed poll must not fail the check.
      getPlaylistProgress()
        .then(setProgress)
        .catch(() => {})
    }, PROGRESS_POLL_MS)
    try {
      const check = await checkPlaylistLink(linkId)
      setChecks((prev) => ({ ...prev, [linkId]: check }))
      // Names and the last-synced date may have changed.
      getPlaylistLinks()
        .then(setLinks)
        .catch(() => {})
    } catch (e) {
      setError({ linkId, text: friendlyError(e) })
    } finally {
      clearInterval(poll)
      setProgress(null)
      setCheckingId(null)
    }
  }

  async function handleRemove(link: PlaylistLink) {
    const question = `¿Quitar el vínculo de «${link.youtube_name}»? No se borra nada de Spotify ni del historial.`
    if (!window.confirm(question)) return
    setError(null)
    try {
      await removePlaylistLink(link.id)
      setLinks((prev) => prev && prev.filter((l) => l.id !== link.id))
    } catch (e) {
      setError({ linkId: link.id, text: friendlyError(e) })
    }
  }

  if (loadError) return <p className="error">{loadError}</p>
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

  return (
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
            <button onClick={() => handleCheck(link.id)} disabled={checkingId !== null}>
              Buscar novedades
            </button>
            <button className="link-button" onClick={() => handleRemove(link)} disabled={checkingId !== null}>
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
          {error?.linkId === link.id && (
            <p className="error">
              {error.text}{' '}
              {error.text.includes('YouTube') && (
                <a href={youtubeLoginUrl()} className="link-button">
                  Reconectar YouTube
                </a>
              )}
              {error.text.includes('Reconectá') && (
                <a href={spotifyLoginUrl()} className="link-button">
                  Reconectar Spotify
                </a>
              )}
            </p>
          )}
        </li>
      ))}
    </ul>
  )
}
