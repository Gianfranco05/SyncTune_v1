import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Connections from './Connections'
import PlaylistTools from './PlaylistTools'

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  getPlaylists: vi.fn(),
  getYoutubeStatus: vi.fn(),
  youtubeDisconnect: vi.fn(),
}))

import { ApiError, getPlaylists, getYoutubeStatus, youtubeDisconnect } from '../api'

describe('Connections', () => {
  beforeEach(() => {
    vi.mocked(getYoutubeStatus).mockReset().mockResolvedValue({ authenticated: true })
  })

  it('shows a failed YouTube status instead of "No conectado", and retries it', async () => {
    const user = userEvent.setup()
    vi.mocked(getYoutubeStatus).mockRejectedValueOnce(new ApiError(503, 'YouTube no está respondiendo.'))
    render(<Connections spotifyMe={{ authenticated: true }} onSpotifyChange={vi.fn()} />)

    expect(await screen.findByRole('alert')).toHaveTextContent('YouTube no está respondiendo.')
    expect(screen.queryByText(/no conectado/i)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Reintentar' }))

    expect(await screen.findAllByRole('button', { name: 'Desconectar' })).toHaveLength(2)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows a failed disconnect and keeps the account connected', async () => {
    const user = userEvent.setup()
    vi.mocked(youtubeDisconnect).mockRejectedValue(new Error('boom'))
    render(<Connections spotifyMe={{ authenticated: false }} onSpotifyChange={vi.fn()} />)

    await user.click(await screen.findByRole('button', { name: 'Desconectar' }))

    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Desconectar' })).toBeInTheDocument()
  })
})

describe('PlaylistTools', () => {
  it('shows a failed playlist list and retries it', async () => {
    const user = userEvent.setup()
    vi.mocked(getPlaylists)
      .mockRejectedValueOnce(new ApiError(503, 'Spotify no está respondiendo.'))
      .mockResolvedValue([{ id: 'p1', name: 'Gym' }])
    render(<PlaylistTools />)

    await user.click(await screen.findByRole('button', { name: 'Reintentar' }))

    expect(await screen.findAllByRole('option', { name: 'Gym' })).toHaveLength(2)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
