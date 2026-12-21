import type { ReactNode } from 'react'
import { spotifyLoginUrl } from '../api'
import './Landing.css'

interface SampleSong {
  id: string
  title: string
  artist: string
  label: string
  status: 'match' | 'review' | 'repeated'
  cover: ReactNode
}

// Canciones inventadas: la lista es solo una ilustración de cómo se ve una revisión.
const SAMPLE_SONGS: SampleSong[] = [
  {
    id: 'luz-de-neon',
    title: 'Luz de Neón',
    artist: 'Los Satélites',
    label: 'Coincide',
    status: 'match',
    cover: (
      <>
        <rect width="92" height="92" fill="#ff5d3b" />
        <circle cx="46" cy="60" r="30" fill="#ffd34e" />
        <path d="M0 60h92v32H0z" fill="#5b1a4a" />
      </>
    ),
  },
  {
    id: 'faro',
    title: 'Faro',
    artist: 'Marea Alta',
    label: 'Coincide',
    status: 'match',
    cover: (
      <>
        <rect width="92" height="92" fill="#1b3fd6" />
        <path d="M0 66q23-26 46 0t46 0v26H0z" fill="#7fd4ff" />
        <circle cx="66" cy="26" r="12" fill="#fff" />
      </>
    ),
  },
  {
    id: 'kilometro-cero',
    title: 'Kilómetro Cero',
    artist: 'Ciudad Papel',
    label: 'Revisar',
    status: 'review',
    cover: (
      <>
        <rect width="92" height="92" fill="#e9ddff" />
        <path d="M12 92V40h18v52zM37 92V18h18v74zM62 92V52h18v40z" fill="#6b3df0" />
      </>
    ),
  },
  {
    id: 'luz-de-neon-repetida',
    title: 'Luz de Neón',
    artist: 'Los Satélites',
    label: 'Repetida',
    status: 'repeated',
    cover: (
      <>
        <rect width="92" height="92" fill="#0c5a4a" />
        <circle cx="46" cy="46" r="30" fill="none" stroke="#b8ffe0" strokeWidth="9" />
        <circle cx="46" cy="46" r="8" fill="#b8ffe0" />
      </>
    ),
  },
]

interface LandingProps {
  oauthError: string | null
  onDismissError: () => void
}

export default function Landing({ oauthError, onDismissError }: LandingProps) {
  return (
    <div className="landing">
      <header className="landing-header">
        <span className="landing-logo" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="currentColor">
            <path d="M9 3v11.3A4 4 0 1 0 11 18V8h7V3z" />
          </svg>
        </span>
        SyncTune
      </header>

      <main>
        {oauthError && (
          <p className="landing-notice" role="alert">
            {oauthError}
            <button className="landing-notice-close" onClick={onDismissError}>
              Cerrar
            </button>
          </p>
        )}

        <div className="landing-hero">
          <div className="landing-copy">
            <h1 className="landing-title">
              Tu lista de YouTube, en <span className="landing-title-accent">Spotify.</span>
            </h1>
            <p className="landing-lead">Pegás el enlace, revisás las coincidencias y confirmás. Sin repetidos.</p>
            <a className="landing-button" href={spotifyLoginUrl()}>
              Conectar Spotify
            </a>
            <p className="landing-note">Versión personal: solo entran cuentas autorizadas.</p>
          </div>

          <div className="landing-songs" aria-hidden="true">
            {SAMPLE_SONGS.map((song) => (
              <div key={song.id} className={`landing-song landing-song-${song.status}`}>
                <svg className="landing-cover" viewBox="0 0 92 92">
                  {song.cover}
                </svg>
                <div>
                  <span className="landing-song-title">{song.title}</span>
                  <span className="landing-song-artist">{song.artist}</span>
                </div>
                <span className="landing-song-label">{song.label}</span>
              </div>
            ))}
          </div>
        </div>

        <ul className="landing-points">
          <li>
            <strong>Coincidencias claras</strong>
            <span>Cada canción llega con su % de confianza.</span>
          </li>
          <li>
            <strong>Sin duplicados</strong>
            <span>Te avisamos antes de agregar algo repetido.</span>
          </li>
          <li>
            <strong>Vos confirmás</strong>
            <span>Nada se toca en Spotify sin tu visto bueno.</span>
          </li>
        </ul>
      </main>
    </div>
  )
}
