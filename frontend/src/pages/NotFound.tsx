// Songs of confirmed imports that Spotify's search did not find.
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getNotFoundSongs } from '../api'
import { formatDate, friendlyError } from '../format'
import type { NotFoundSong } from '../types'
import ErrorNotice from './ErrorNotice'
import { downloadNotFoundCsv, spotifySearchUrl, youtubeVideoUrl } from './notFoundCsv'

function SongList({ songs }: { songs: NotFoundSong[] }) {
  if (songs.length === 0) {
    return (
      <div className="empty-state">
        <p>No hay canciones sin coincidencia.</p>
        <Link to="/history">Volver al historial</Link>
      </div>
    )
  }

  return (
    <>
      <div className="review-toolbar">
        <span>{songs.length === 1 ? '1 canción' : `${songs.length} canciones`}</span>
        <button className="button-ghost" onClick={() => downloadNotFoundCsv(songs)}>
          Descargar CSV
        </button>
      </div>
      <ul className="history-list">
        {songs.map((song) => (
          <li key={song.video_id} className="history-item">
            <div className="history-main">
              <strong title={song.title}>{song.title}</strong>
            </div>
            {song.channel_title && <div className="history-detail">{song.channel_title}</div>}
            <div className="history-meta">
              {/* A song imported on its own has itself as the source. */}
              {song.source_name !== song.title && <span>De: {song.source_name} · </span>}
              {formatDate(song.created_at)}
            </div>
            <div className="history-detail">
              <a href={youtubeVideoUrl(song)} target="_blank" rel="noreferrer">
                Ver en YouTube
              </a>
              {' · '}
              <a href={spotifySearchUrl(song)} target="_blank" rel="noreferrer">
                Buscar en Spotify
              </a>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

export default function NotFound() {
  const [songs, setSongs] = useState<NotFoundSong[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    getNotFoundSongs()
      .then(setSongs)
      .catch((e) => setError(friendlyError(e)))
  }, [])

  useEffect(load, [load])

  function retry() {
    setError(null)
    load()
  }

  return (
    <div>
      <h2>Canciones sin coincidencia</h2>
      <p className="connections-note">
        Son las que no encontramos en Spotify. Salen de esta lista cuando las importás.
      </p>
      {error ? (
        <ErrorNotice message={error} onRetry={retry} />
      ) : songs === null ? (
        <p className="loading">Cargando...</p>
      ) : (
        <SongList songs={songs} />
      )}
    </div>
  )
}
