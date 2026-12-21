import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { PlaylistRows, SongReview } from './review'
import { isDoubtful, topPicks, type Destination } from './reviewActions'

const remembered = {
  id: 't2',
  uri: 'spotify:track:t2',
  name: 'Blinding Lights',
  artists: 'The Weeknd',
  album: '',
  album_image: null,
  external_url: 'x',
  duration_ms: 0,
  confidence: 0,
  confidence_level: 'baja' as const,
  remembered: true,
}

const item = {
  item_id: 1,
  video: { video_id: 'v1', title: 'Video 1', channel_title: 'c', duration_ms: 1000 },
  candidates: [remembered],
}

const destination: Destination = {
  playlists: [],
  selectedId: '',
  setSelectedId: vi.fn(),
  selectedName: '',
  newName: '',
  setNewName: vi.fn(),
  resolve: vi.fn(),
  error: null,
  reload: vi.fn(),
}

describe('remembered track', () => {
  it.each([false, true])('is labelled on a single song and can be changed (simple: %s)', (isSimple) => {
    render(
      <SongReview
        candidates={[remembered]}
        selected={remembered}
        onSelect={vi.fn()}
        isSimple={isSimple}
        destination={destination}
        loading={false}
        onConfirm={vi.fn()}
      />,
      { wrapper: MemoryRouter },
    )

    expect(screen.getByText('Elegida por vos antes')).toBeInTheDocument()
    expect(screen.getByText('Buscar manualmente')).toBeInTheDocument()
  })

  it.each([false, true])('is preselected and labelled in a playlist (simple: %s)', (isSimple) => {
    render(<PlaylistRows items={[item]} selections={topPicks([item])} onSelect={vi.fn()} isSimple={isSimple} />)

    expect(screen.getByText('Elegida por vos antes')).toBeInTheDocument()
    expect(isDoubtful(item)).toBe(false)
  })
})
