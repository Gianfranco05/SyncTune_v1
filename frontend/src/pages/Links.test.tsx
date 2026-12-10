import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Links from './Links'
import type { LinkCheck } from '../types'

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  getPlaylistLinks: vi.fn(),
  checkPlaylistLink: vi.fn(),
  removePlaylistLink: vi.fn(),
  getPlaylistProgress: vi.fn(),
}))

import { ApiError, checkPlaylistLink, getPlaylistLinks, removePlaylistLink } from '../api'

const link = {
  id: 3,
  youtube_playlist_id: 'PL1',
  youtube_name: 'Mix',
  destination_playlist_id: 'p1',
  destination_name: 'Gym',
  last_synced_at: '2026-09-22T12:00:00Z',
}

const nothing: LinkCheck = {
  sync_id: null,
  new_count: 0,
  remaining_count: 0,
  pending_count: 0,
  pending_sync_id: null,
  unavailable_count: 0,
}

async function check(result: LinkCheck) {
  vi.mocked(checkPlaylistLink).mockResolvedValue(result)
  const user = userEvent.setup()
  render(<Links />, { wrapper: MemoryRouter })
  await user.click(await screen.findByRole('button', { name: /buscar novedades/i }))
}

describe('linked playlists', () => {
  beforeEach(() => {
    vi.mocked(getPlaylistLinks).mockReset().mockResolvedValue([link])
    vi.mocked(checkPlaylistLink).mockReset()
    vi.mocked(removePlaylistLink).mockReset().mockResolvedValue({ ok: true })
  })

  afterEach(() => vi.restoreAllMocks())

  it('offers the review of the new songs', async () => {
    await check({ ...nothing, sync_id: 9, new_count: 50, remaining_count: 10 })

    expect(await screen.findByRole('link', { name: /revisar y confirmar/i })).toHaveAttribute('href', '/history/9')
    expect(screen.getByText(/quedan 10 más/i)).toBeInTheDocument()
    expect(checkPlaylistLink).toHaveBeenCalledWith(3)
  })

  it('says when there is nothing new, and counts unavailable videos', async () => {
    await check({ ...nothing, unavailable_count: 2 })

    expect(await screen.findByText('No hay canciones nuevas.')).toBeInTheDocument()
    expect(screen.getByText(/privados o borrados/i)).toHaveTextContent('2')
  })

  it('points to the pending review instead of analyzing again', async () => {
    await check({ ...nothing, pending_count: 1, pending_sync_id: 4 })

    expect(await screen.findByRole('link', { name: /retomar revisión/i })).toHaveAttribute('href', '/history/4')
  })

  it('shows why the check failed', async () => {
    const user = userEvent.setup()
    vi.mocked(checkPlaylistLink).mockRejectedValue(new ApiError(404, 'No encontramos esa playlist en YouTube.'))
    render(<Links />, { wrapper: MemoryRouter })

    await user.click(await screen.findByRole('button', { name: /buscar novedades/i }))

    expect(await screen.findByText(/no encontramos esa playlist/i)).toBeInTheDocument()
  })

  it('removes a link only after confirming', async () => {
    const user = userEvent.setup()
    vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    render(<Links />, { wrapper: MemoryRouter })

    const button = await screen.findByRole('button', { name: /quitar vínculo/i })
    await user.click(button)
    expect(removePlaylistLink).not.toHaveBeenCalled()
    await user.click(button)

    await waitFor(() => expect(screen.queryByText('Mix')).not.toBeInTheDocument())
    expect(removePlaylistLink).toHaveBeenCalledWith(3)
  })
})
