import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import NotFound from './NotFound'

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  getNotFoundSongs: vi.fn(),
}))

import { getNotFoundSongs } from '../api'

const song = {
  video_id: 'abc',
  title: 'Faro / Vivo?',
  channel_title: 'Canal Uno',
  source_name: 'Mix',
  created_at: '2026-09-22T12:00:00Z',
}

describe('songs without a match', () => {
  beforeEach(() => {
    vi.mocked(getNotFoundSongs).mockReset().mockResolvedValue([song])
  })

  afterEach(() => vi.restoreAllMocks())

  it('lists each song with its links', async () => {
    render(<NotFound />, { wrapper: MemoryRouter })

    expect(await screen.findByText('Faro / Vivo?')).toBeInTheDocument()
    expect(screen.getByText('Canal Uno')).toBeInTheDocument()
    expect(screen.getByText(/De: Mix/)).toBeInTheDocument()
    const youtube = screen.getByRole('link', { name: 'Ver en YouTube' })
    const spotify = screen.getByRole('link', { name: 'Buscar en Spotify' })
    expect(youtube).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc')
    expect(spotify).toHaveAttribute('href', 'https://open.spotify.com/search/Faro%20%2F%20Vivo%3F')
    for (const link of [youtube, spotify]) {
      expect(link).toHaveAttribute('target', '_blank')
      expect(link).toHaveAttribute('rel', 'noreferrer')
    }
  })

  it('shows an empty state, with nothing to download', async () => {
    vi.mocked(getNotFoundSongs).mockResolvedValue([])
    render(<NotFound />, { wrapper: MemoryRouter })

    expect(await screen.findByText('No hay canciones sin coincidencia.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Descargar CSV' })).not.toBeInTheDocument()
  })

  it('retries after a failed load', async () => {
    const user = userEvent.setup()
    vi.mocked(getNotFoundSongs).mockRejectedValueOnce(new Error('down'))
    render(<NotFound />, { wrapper: MemoryRouter })

    await user.click(await screen.findByRole('button', { name: 'Reintentar' }))

    expect(await screen.findByText('Faro / Vivo?')).toBeInTheDocument()
  })

  it('downloads the list as a CSV file', async () => {
    const user = userEvent.setup()
    // jsdom has no object URLs.
    const createObjectURL = vi.fn((_blob: Blob) => 'blob:csv')
    Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    render(<NotFound />, { wrapper: MemoryRouter })

    await user.click(await screen.findByRole('button', { name: 'Descargar CSV' }))

    expect(click).toHaveBeenCalledOnce()
    expect((click.mock.contexts[0] as HTMLAnchorElement).download).toBe('canciones-sin-coincidencia.csv')
    const bytes = new Uint8Array(await createObjectURL.mock.calls[0][0].arrayBuffer())
    expect([...bytes.slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf])
  })
})
