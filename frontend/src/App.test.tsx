import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'

vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  getSpotifyMe: vi.fn(),
  getPlaylists: vi.fn().mockResolvedValue([]),
  getNotFoundSongs: vi.fn().mockResolvedValue([]),
}))

import { getSpotifyMe, spotifyLoginUrl } from './api'

const landingTitle = { level: 1, name: 'Tu lista de YouTube, en Spotify.' }

// BrowserRouter, como en main.tsx: App lee el error de OAuth de window.location.
function renderAt(path: string) {
  window.history.replaceState({}, '', path)
  return render(<App />, { wrapper: BrowserRouter })
}

describe('App', () => {
  beforeEach(() => {
    vi.mocked(getSpotifyMe).mockReset().mockResolvedValue({ authenticated: false })
  })

  afterEach(() => {
    window.history.replaceState({}, '', '/')
  })

  it.each(['/', '/history'])('sin sesión muestra la página de inicio en %s', async (path) => {
    const { container } = renderAt(path)

    expect(await screen.findByRole('heading', landingTitle)).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
    expect(container.querySelector('.container')).toBeNull()
  })

  it('el botón lleva a conectar Spotify', async () => {
    renderAt('/')

    expect(await screen.findByRole('link', { name: 'Conectar Spotify' })).toHaveAttribute('href', spotifyLoginUrl())
  })

  it('mientras no se sabe si hay sesión muestra "Cargando..."', () => {
    vi.mocked(getSpotifyMe).mockReturnValue(new Promise(() => {}))
    renderAt('/')

    expect(screen.getByText('Cargando...')).toBeInTheDocument()
    expect(screen.queryByRole('heading', landingTitle)).not.toBeInTheDocument()
  })

  it('con sesión muestra la pantalla de importar', async () => {
    vi.mocked(getSpotifyMe).mockResolvedValue({ authenticated: true, id: 'u1', display_name: 'Ana' })
    renderAt('/')

    expect(await screen.findByRole('button', { name: /canción/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /playlist/i })).toBeInTheDocument()
    expect(screen.getByRole('navigation')).toBeInTheDocument()
    expect(screen.queryByRole('heading', landingTitle)).not.toBeInTheDocument()
  })

  it('avisa si la cuenta no está autorizada', async () => {
    renderAt('/?spotify_error=not_allowed')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Esa cuenta de Spotify no está autorizada para usar esta instalación.',
    )
  })

  it('con sesión, /not-found muestra las canciones sin coincidencia', async () => {
    vi.mocked(getSpotifyMe).mockResolvedValue({ authenticated: true, id: 'u1', display_name: 'Ana' })
    renderAt('/not-found')

    expect(await screen.findByRole('heading', { name: 'Canciones sin coincidencia' })).toBeInTheDocument()
  })

  it.each(['spotify_error', 'youtube_error'])('avisa si se canceló la autorización (%s) y se puede cerrar', async (param) => {
    const user = userEvent.setup()
    renderAt(`/?${param}=access_denied`)

    expect(await screen.findByRole('alert')).toHaveTextContent('Cancelaste la autorización')
    expect(screen.getByRole('heading', landingTitle)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Cerrar' }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
