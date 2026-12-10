import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import History from './History'
import type { Sync } from '../types'

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  getSyncHistory: vi.fn(),
  getUndoPreview: vi.fn(),
  undoSync: vi.fn(),
}))

import { getSyncHistory, getUndoPreview, undoSync } from '../api'

const sync: Sync = {
  id: 7,
  source: 'youtube',
  destination: 'spotify',
  source_name: 'Gym Mix',
  destination_name: 'Gym',
  status: 'completed',
  created_at: '2026-09-22T12:00:00Z',
  completed_at: '2026-09-22T12:01:00Z',
  undone_at: null,
  can_undo: true,
  items: [
    {
      id: 1,
      source_title: 'A',
      source_artist: null,
      destination_title: 'A',
      destination_artist: 'X',
      status: 'imported',
      confidence: 90,
      removed_at: null,
    },
  ],
}

function show() {
  render(
    <MemoryRouter>
      <History />
    </MemoryRouter>,
  )
}

describe('undoing an import', () => {
  beforeEach(() => {
    vi.mocked(getSyncHistory).mockResolvedValue([sync])
    vi.mocked(getUndoPreview).mockResolvedValue({
      playlist_name: 'Gym',
      removable: [{ item_id: 1, title: 'A', artists: 'X', reason: null }],
      gone_count: 0,
      kept: [],
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.mocked(undoSync).mockReset()
  })

  it('confirms with the count and playlist, then shows it as undone', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.mocked(undoSync).mockResolvedValue({
      sync: { ...sync, undone_at: '2026-09-22T13:00:00Z', can_undo: false },
      removed_count: 1,
      kept: [],
    })
    show()

    await userEvent.click(await screen.findByRole('button', { name: 'Deshacer importación' }))

    expect(confirm.mock.calls[0][0]).toContain('¿Quitar 1 canción de la playlist "Gym"')
    expect(undoSync).toHaveBeenCalledWith(7, [1])
    expect(await screen.findByText('Deshecha')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Deshacer importación' })).not.toBeInTheDocument()
  })

  it('does nothing when the user backs out', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    show()

    await userEvent.click(await screen.findByRole('button', { name: 'Deshacer importación' }))

    expect(undoSync).not.toHaveBeenCalled()
  })

  it('says why an old import cannot be undone', async () => {
    vi.mocked(getSyncHistory).mockResolvedValue([{ ...sync, can_undo: false }])
    show()

    expect(await screen.findByText(/no se puede deshacer/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Deshacer importación' })).not.toBeInTheDocument()
  })
})
