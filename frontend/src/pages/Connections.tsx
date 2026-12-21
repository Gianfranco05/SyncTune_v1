import { useCallback, useEffect, useState } from 'react'
import { getYoutubeStatus, spotifyDisconnect, youtubeDisconnect, youtubeLoginUrl } from '../api'
import { friendlyError } from '../format'
import type { SpotifyMe, YoutubeMe } from '../types'
import ErrorNotice from './ErrorNotice'

function ConnectionCard({
  name,
  connection,
  connectHref,
  onDisconnect,
  error,
  onRetry,
}: {
  name: string
  connection: SpotifyMe | YoutubeMe | null
  connectHref?: string
  onDisconnect: () => void
  error: string | null
  onRetry?: () => void
}) {
  const head = (
    <div className="connection-card-head">
      <span className={`connection-icon connection-icon-${name.toLowerCase()}`} aria-hidden="true">
        {name === 'Spotify' ? '♪' : '▶'}
      </span>
      <h3>{name}</h3>
    </div>
  )

  if (connection === null) {
    return (
      <div className="connection-card">
        {head}
        {error ? (
          <ErrorNotice message={error} onRetry={onRetry} />
        ) : (
          <p className="connection-account">Cargando...</p>
        )}
      </div>
    )
  }

  return (
    <div className="connection-card">
      {head}
      {connection.authenticated ? (
        <>
          <p className="connection-status connection-status-on">● Conectado</p>
          {connection.display_name && <p className="connection-account">Cuenta: {connection.display_name}</p>}
          <button className="link-button" onClick={onDisconnect}>
            Desconectar
          </button>
        </>
      ) : (
        <>
          <p className="connection-status connection-status-off">○ No conectado</p>
          {connectHref && (
            <a className="button" href={connectHref}>
              Conectar {name}
            </a>
          )}
        </>
      )}
      {error && <ErrorNotice message={error} />}
    </div>
  )
}

export default function Connections({
  spotifyMe,
  onSpotifyChange,
}: {
  spotifyMe: SpotifyMe
  onSpotifyChange: (me: SpotifyMe) => void
}) {
  const [youtubeMe, setYoutubeMe] = useState<YoutubeMe | null>(null)
  const [spotifyError, setSpotifyError] = useState<string | null>(null)
  const [youtubeError, setYoutubeError] = useState<string | null>(null)

  const loadYoutube = useCallback(() => {
    getYoutubeStatus()
      .then(setYoutubeMe)
      .catch((e) => setYoutubeError(friendlyError(e)))
  }, [])

  useEffect(loadYoutube, [loadYoutube])

  async function handleDisconnectSpotify() {
    if (!confirm('Esto desconecta tu cuenta de Spotify de SyncTune y borra el token guardado. ¿Continuar?')) return
    setSpotifyError(null)
    try {
      await spotifyDisconnect()
      onSpotifyChange({ authenticated: false })
    } catch (e) {
      setSpotifyError(friendlyError(e))
    }
  }

  async function handleDisconnectYoutube() {
    setYoutubeError(null)
    try {
      await youtubeDisconnect()
      setYoutubeMe({ authenticated: false })
    } catch (e) {
      setYoutubeError(friendlyError(e))
    }
  }

  return (
    <div>
      <h2>Conexiones</h2>
      <p className="connections-note">
        Acá administrás qué cuentas están conectadas a SyncTune. Nunca mostramos tokens ni secretos — solo el estado
        y la cuenta conectada.
      </p>
      <div className="connections-grid">
        <ConnectionCard
          name="Spotify"
          connection={spotifyMe}
          onDisconnect={handleDisconnectSpotify}
          error={spotifyError}
        />
        <ConnectionCard
          name="YouTube"
          connection={youtubeMe}
          connectHref={youtubeLoginUrl()}
          onDisconnect={handleDisconnectYoutube}
          error={youtubeError}
          onRetry={() => {
            setYoutubeError(null)
            loadYoutube()
          }}
        />
      </div>
      <p className="connections-note">
        YouTube usa una app de Google todavía sin verificar (uso personal): puede pedirte reconectar cada 7 días.
      </p>
    </div>
  )
}
