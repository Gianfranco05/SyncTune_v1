import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ResumeReview from './ResumeReview'
import History from './History'
import type { Sync, SyncReview } from '../types'

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  getPlaylists: vi.fn(),
  getSyncReview: vi.fn(),
  getSyncHistory: vi.fn(),
  rematchSync: vi.fn(),
  discardSync: vi.fn(),
  confirmSync: vi.fn(),
  confirmPlaylist: vi.fn(),
  saveDraft: vi.fn(),
}))

import {
  ApiError,
  confirmPlaylist,
  confirmSync,
  discardSync,
  getPlaylists,
  getSyncHistory,
  getSyncReview,
  rematchSync,
  saveDraft,
} from '../api'

const candidate = {
  id: 't1',
  uri: 'spotify:track:t1',
  name: 'Blinding Lights',
  artists: 'The Weeknd',
  album: 'After Hours',
  album_image: null,
  external_url: 'x',
  duration_ms: 200000,
  confidence: 97,
  confidence_level: 'alta' as const,
}

function item(id: number, candidates = [candidate]) {
  return {
    item_id: id,
    video: { video_id: `v${id}`, title: `Video ${id}`, channel_title: 'c', duration_ms: 1000 },
    candidates,
  }
}

function review(overrides: Partial<SyncReview> = {}): SyncReview {
  return {
    sync_id: 7,
    source_name: 'Gym Mix',
    from_playlist: false,
    destination_playlist_id: null,
    needs_search: false,
    items: [item(1)],
    ...overrides,
  }
}

const pending: Sync = {
  id: 7,
  source: 'youtube',
  destination: 'spotify',
  source_name: 'Gym Mix',
  destination_name: null,
  status: 'review',
  created_at: '2026-09-22T12:00:00Z',
  completed_at: null,
  items: [],
}

const done: Sync = {
  ...pending,
  status: 'completed',
  destination_name: 'Gym',
  items: [
    {
      id: 1,
      source_title: 'v',
      source_artist: null,
      destination_title: 'Blinding Lights',
      destination_artist: 'The Weeknd',
      status: 'imported',
      confidence: 97,
    },
  ],
}

function renderAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/history" element={<History />} />
        <Route path="/history/:syncId" element={<ResumeReview />} />
      </Routes>
    </MemoryRouter>,
  )
}

async function pickDestination(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByRole('option', { name: 'Gym' })
  await user.selectOptions(screen.getByLabelText(/playlist destino/i), 'p1')
}

describe('resuming a pending review', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.mocked(saveDraft).mockReset().mockResolvedValue({ ok: true })
    vi.mocked(getPlaylists).mockReset().mockResolvedValue([{ id: 'p1', name: 'Gym' }])
    vi.mocked(getSyncReview).mockReset()
    vi.mocked(getSyncHistory).mockReset()
    vi.mocked(rematchSync).mockReset()
    vi.mocked(discardSync).mockReset()
    vi.mocked(confirmSync).mockReset().mockResolvedValue(done)
    vi.mocked(confirmPlaylist).mockReset().mockResolvedValue(done)
  })

  afterEach(() => vi.restoreAllMocks())

  it('opens a pending sync from the history and confirms the song', async () => {
    const user = userEvent.setup()
    vi.mocked(getSyncHistory).mockResolvedValue([pending])
    vi.mocked(getSyncReview).mockResolvedValue(review())
    renderAt('/history')

    await user.click(await screen.findByRole('link', { name: /retomar revisión/i }))
    await pickDestination(user)
    await user.click(screen.getByRole('button', { name: /confirmar cambios/i }))

    expect(getSyncReview).toHaveBeenCalledWith(7)
    expect(await screen.findByText(/se agregó a/i)).toBeInTheDocument()
    expect(vi.mocked(confirmSync).mock.calls[0]).toEqual([
      7,
      expect.objectContaining({ track_id: 't1', confidence: 97, playlist_id: 'p1' }),
    ])
  })

  it('confirms a pending playlist batch with every item', async () => {
    const user = userEvent.setup()
    vi.mocked(getSyncReview).mockResolvedValue(review({ items: [item(1), item(2, [])] }))
    renderAt('/history/7')

    await pickDestination(user)
    await user.click(screen.getByRole('button', { name: /confirmar cambios/i }))

    await screen.findByText(/agregadas/i)
    expect(vi.mocked(confirmPlaylist).mock.calls[0][1].selections).toMatchObject([
      { item_id: 1, track_id: 't1', skip: false },
      { item_id: 2, track_id: null, skip: true },
    ])
  })

  it('reviews a linked playlist song as a list, with its destination preselected', async () => {
    const user = userEvent.setup()
    vi.mocked(getSyncReview).mockResolvedValue(
      review({ from_playlist: true, destination_playlist_id: 'p1', items: [item(1, [])] }),
    )
    renderAt('/history/7')

    await screen.findByRole('option', { name: 'Gym' })
    await waitFor(() => expect(screen.getByLabelText(/playlist destino/i)).toHaveValue('p1'))
    await user.click(screen.getByRole('button', { name: /confirmar cambios/i }))

    expect(vi.mocked(confirmPlaylist).mock.calls[0][1].selections).toMatchObject([{ item_id: 1, skip: true }])
  })

  it('searches again for a review saved without candidates', async () => {
    const user = userEvent.setup()
    vi.mocked(getSyncReview).mockResolvedValue(review({ needs_search: true, items: [item(1, [])] }))
    vi.mocked(rematchSync).mockResolvedValue(review())
    renderAt('/history/7')

    await user.click(await screen.findByRole('button', { name: /buscar de nuevo/i }))

    expect(await screen.findByText(/se va a agregar/i)).toBeInTheDocument()
    expect(rematchSync).toHaveBeenCalledWith(7)
  })

  it('shows why a sync cannot be reopened', async () => {
    vi.mocked(getSyncReview).mockRejectedValue(new ApiError(409, 'Esta sincronización ya fue confirmada.'))
    renderAt('/history/7')

    expect(await screen.findByText(/ya fue confirmada/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /confirmar cambios/i })).not.toBeInTheDocument()
  })

  it('discards from the history only after confirming', async () => {
    const user = userEvent.setup()
    const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    vi.mocked(getSyncHistory).mockResolvedValue([pending])
    vi.mocked(discardSync).mockResolvedValue({ ...pending, status: 'cancelled' })
    renderAt('/history')

    const button = await screen.findByRole('button', { name: /descartar/i })
    await user.click(button)
    expect(discardSync).not.toHaveBeenCalled()

    await user.click(button)

    await waitFor(() => expect(screen.getByText('Cancelada')).toBeInTheDocument())
    expect(ask).toHaveBeenCalledTimes(2)
    expect(discardSync).toHaveBeenCalledWith(7)
    expect(screen.queryByRole('link', { name: /retomar revisión/i })).not.toBeInTheDocument()
  })

  const manual = { ...candidate, id: 'm1', uri: 'spotify:track:m1', name: 'Elegida a mano', manual: true }

  it('continues a playlist from the saved choices', async () => {
    const user = userEvent.setup()
    vi.mocked(getSyncReview).mockResolvedValue(
      review({ items: [{ ...item(1), draft: { track: manual } }, { ...item(2), draft: { track: null } }, item(3)] }),
    )
    renderAt('/history/7')

    const first = await screen.findByLabelText('Coincidencia para Video 1')
    expect(first).toHaveValue('m1')
    expect(screen.getByLabelText('Coincidencia para Video 2')).toHaveValue('')
    expect(screen.getByLabelText('Coincidencia para Video 3')).toHaveValue('t1')
    expect(saveDraft).not.toHaveBeenCalled()

    // The manual pick stays available after choosing another track.
    await user.selectOptions(first, 't1')
    await waitFor(() => expect(saveDraft).toHaveBeenCalledWith(7, [{ item_id: 1, track: candidate }]))
    await user.selectOptions(first, 'm1')

    await pickDestination(user)
    await user.click(screen.getByRole('button', { name: /confirmar cambios/i }))
    await screen.findByText(/agregadas/i)
    expect(vi.mocked(confirmPlaylist).mock.calls[0][1].selections).toMatchObject([
      { item_id: 1, track_id: 'm1', confidence: null, skip: false },
      { item_id: 2, skip: true },
      { item_id: 3, track_id: 't1', skip: false },
    ])
  })

  it('continues a single song from a saved manual pick', async () => {
    const user = userEvent.setup()
    vi.mocked(getSyncReview).mockResolvedValue(review({ items: [{ ...item(1), draft: { track: manual } }] }))
    renderAt('/history/7')

    const options = await screen.findAllByRole('listitem')
    expect(options.map((o) => o.classList.contains('selected'))).toEqual([false, true])
    expect(options[1]).toHaveTextContent('Elegida a mano')

    await user.click(options[0])
    await waitFor(() => expect(saveDraft).toHaveBeenCalledWith(7, [{ item_id: 1, track: candidate }]))
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
  })

  it('lets a saved skip be corrected in simple mode', async () => {
    localStorage.setItem('synctune-settings', JSON.stringify({ displayMode: 'simple' }))
    vi.mocked(getSyncReview).mockResolvedValue(
      review({ from_playlist: true, items: [{ ...item(1), draft: { track: null } }] }),
    )
    renderAt('/history/7')

    expect(await screen.findByText('Ignorar')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /buscar manualmente/i })).toBeInTheDocument()
  })

  it('preselects the linked destination once a failed list is retried', async () => {
    const user = userEvent.setup()
    vi.mocked(getPlaylists).mockRejectedValueOnce(new ApiError(503, 'Spotify no está respondiendo.'))
    vi.mocked(getSyncReview).mockResolvedValue(review({ from_playlist: true, destination_playlist_id: 'p1' }))
    renderAt('/history/7')

    await user.click(await screen.findByRole('button', { name: 'Reintentar' }))

    await waitFor(() => expect(screen.getByLabelText(/playlist destino/i)).toHaveValue('p1'))
  })
})
