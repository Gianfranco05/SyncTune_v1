import { useState } from 'react'
import SongImport from './SongImport'
import PlaylistImport from './PlaylistImport'

type ImportMode = 'song' | 'playlist'

export default function Home() {
  const [mode, setMode] = useState<ImportMode>('song')

  return (
    <div>
      <div className="import-mode-switch">
        <button className={mode === 'song' ? 'mode-active' : ''} onClick={() => setMode('song')}>
          🎵 Canción
        </button>
        <button className={mode === 'playlist' ? 'mode-active' : ''} onClick={() => setMode('playlist')}>
          📋 Playlist
        </button>
      </div>
      {mode === 'song' ? <SongImport /> : <PlaylistImport />}
    </div>
  )
}
