import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import RemoveDuplicates from './RemoveDuplicates'
import type { DuplicateVersion } from '../types'

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  getDuplicates: vi.fn(),
  removeDuplicates: vi.fn(),
}))

import { getDuplicates, removeDuplicates } from '../api'

function version(id: string, name: string, copies: number): DuplicateVersion {
  return {
    id,
    uri: `spotify:track:${id}`,
    name,
    artists: 'Artist',
    album: 'Album',
    album_image: null,
    external_url: `https://open.spotify.com/track/${id}`,
    duration_ms: 200_000,
    copies,
  }
}

describe('removing duplicates', () => {
  beforeEach(() => {
    vi.mocked(getDuplicates).mockResolvedValue({
      playlist_name: 'Gym',
      can_modify: true,
      groups: [
        { same_recording: true, versions: [version('a', 'Alpha', 3)] },
        { same_recording: false, versions: [version('b', 'Bravo', 1), version('b2', 'Bravo - Live', 1)] },
      ],
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.mocked(removeDuplicates).mockReset()
  })

  it('leaves different versions alone unless the user picks one, and confirms the count', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.mocked(removeDuplicates).mockResolvedValue({
      playlist_name: 'Gym',
      removed_count: 2,
      needs_readd: [version('a', 'Alpha', 1)],
      skipped: [],
      stopped: true,
    })
    render(<RemoveDuplicates playlistId="p1" />)

    await userEvent.click(await screen.findByRole('button', { name: 'Quitar 2 copias' }))

    expect(confirm.mock.calls[0][0]).toContain('¿Quitar 2 copias de la playlist "Gym"')
    expect(removeDuplicates).toHaveBeenCalledWith('p1', [
      { versions: [{ uri: 'spotify:track:a', copies: 3, keep: true }] },
    ])
    expect(await screen.findByRole('link', { name: 'Alpha — Artist' })).toHaveAttribute(
      'href',
      'https://open.spotify.com/track/a',
    )
  })

  it('counts the version the user chose to drop', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    render(<RemoveDuplicates playlistId="p1" />)

    await userEvent.click(await screen.findByRole('radio', { name: /Dejar solo: Bravo - Live/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Quitar 3 copias' }))

    expect(removeDuplicates).not.toHaveBeenCalled()
  })

  it('offers nothing on a playlist the user does not own', async () => {
    vi.mocked(getDuplicates).mockResolvedValue({ playlist_name: 'Gym', can_modify: false, groups: [] })
    render(<RemoveDuplicates playlistId="p1" />)

    expect(await screen.findByText(/que creaste vos/)).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
