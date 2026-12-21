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

  it('retries after a failed load', async () => {
    const user = userEvent.setup()
    vi.mocked(getPlaylistLinks).mockReset().mockRejectedValueOnce(new Error('down')).mockResolvedValue([link])
    render(<Links />, { wrapper: MemoryRouter })

    await user.click(await screen.findByRole('button', { name: 'Reintentar' }))

    expect(await screen.findByText('Mix')).toBeInTheDocument()
  })
})

describe('checking every link', () => {
  const links = [link, { ...link, id: 4, youtube_name: 'Rock' }, { ...link, id: 5, youtube_name: 'Jazz' }]
  const checkedIds = () => vi.mocked(checkPlaylistLink).mock.calls.map(([id]) => id)

  // Each check stays open until the test settles it.
  function openChecks() {
    const pending: { resolve: (check: LinkCheck) => void; reject: (error: Error) => void }[] = []
    vi.mocked(checkPlaylistLink).mockImplementation(
      () => new Promise((resolve, reject) => pending.push({ resolve, reject })),
    )
    return pending
  }

  async function start() {
    const user = userEvent.setup()
    const view = render(<Links />, { wrapper: MemoryRouter })
    await user.click(await screen.findByRole('button', { name: 'Buscar novedades en todas' }))
    return { user, ...view }
  }

  beforeEach(() => {
    vi.mocked(getPlaylistLinks).mockReset().mockResolvedValue(links)
    vi.mocked(checkPlaylistLink).mockReset()
  })

  it('is not offered with a single link', async () => {
    vi.mocked(getPlaylistLinks).mockResolvedValue([link])
    render(<Links />, { wrapper: MemoryRouter })

    expect(await screen.findByText('Mix')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /en todas/i })).not.toBeInTheDocument()
  })

  it('goes one by one, in order, and ends with a summary', async () => {
    const pending = openChecks()
    await start()

    expect(screen.getByText('Revisando 1 de 3')).toBeInTheDocument()
    expect(checkedIds()).toEqual([3])
    for (const button of screen.getAllByRole('button', { name: /^(buscar novedades|quitar vínculo)/i })) {
      expect(button).toBeDisabled()
    }

    pending[0].resolve({ ...nothing, sync_id: 9, new_count: 50, remaining_count: 10 })
    expect(await screen.findByText('Revisando 2 de 3')).toBeInTheDocument()
    expect(checkedIds()).toEqual([3, 4])
    pending[1].resolve(nothing)
    expect(await screen.findByText('Revisando 3 de 3')).toBeInTheDocument()
    pending[2].resolve({ ...nothing, sync_id: 10, new_count: 1 })

    expect(await screen.findByText('Encontramos 61 canciones nuevas en 2 playlists.')).toBeInTheDocument()
    expect(checkedIds()).toEqual([3, 4, 5])
    expect(screen.getAllByRole('link', { name: /revisar y confirmar/i })).toHaveLength(2)
    expect(screen.getByRole('button', { name: /en todas/i })).toBeEnabled()
  })

  it('keeps going when one fails, and leaves the error under it', async () => {
    vi.mocked(checkPlaylistLink)
      .mockRejectedValueOnce(new ApiError(404, 'No encontramos esa playlist en YouTube.'))
      .mockRejectedValueOnce(new ApiError(409, 'Ya no está en tus playlists.'))
      .mockResolvedValue({ ...nothing, sync_id: 9, new_count: 2 })
    await start()

    expect(
      await screen.findByText('Encontramos 2 canciones nuevas en 1 playlist. 2 no se pudieron revisar.'),
    ).toBeInTheDocument()
    expect(screen.getByText('Mix').closest('li')).toHaveTextContent('No encontramos esa playlist')
    expect(screen.getByText('Rock').closest('li')).toHaveTextContent('Ya no está en tus playlists')
  })

  it('stops at a 401', async () => {
    vi.mocked(checkPlaylistLink).mockRejectedValue(
      new ApiError(401, 'Tu conexión con YouTube expiró. Reconectá tu cuenta para continuar.'),
    )
    await start()

    expect(await screen.findByText('Se revisaron 1 de 3 playlists. Una no se pudo revisar.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Reconectar YouTube' })).toBeInTheDocument()
    expect(checkedIds()).toEqual([3])
  })

  it('stops after the current one when asked', async () => {
    const pending = openChecks()
    const { user } = await start()

    await user.click(screen.getByRole('button', { name: 'Detener después de esta' }))
    pending[0].resolve(nothing)

    expect(
      await screen.findByText('Se revisaron 1 de 3 playlists. No encontramos canciones nuevas.'),
    ).toBeInTheDocument()
    expect(checkedIds()).toEqual([3])
  })

  it('stops when leaving the page', async () => {
    const pending = openChecks()
    const { unmount } = await start()

    unmount()
    pending[0].resolve(nothing)
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(checkedIds()).toEqual([3])
  })
})
