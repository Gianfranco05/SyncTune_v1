import { useEffect, useRef, useState } from 'react'
import { previewSync } from '../api'
import { friendlyError } from '../format'
import { loadSettings, type SyncSettings } from '../settings'
import type { Sync, SpotifyTrackCandidate, SyncPreviewResponse } from '../types'
import ErrorNotice from './ErrorNotice'
import { DraftNotice, SongResult, SongReview } from './review'
import { confirmSong, NO_DESTINATION_MESSAGE, useDestination, useDraft } from './reviewActions'

export default function SongImport() {
  const [settings] = useState<SyncSettings>(loadSettings)
  const [youtubeUrl, setYoutubeUrl] = useState('')
  const [preview, setPreview] = useState<SyncPreviewResponse | null>(null)
  const [selectedCandidate, setSelectedCandidate] = useState<SpotifyTrackCandidate | null>(null)
  const destination = useDestination()
  const draft = useDraft()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Sync | null>(null)
  const autoConfirmedFor = useRef<number | null>(null)
  const isSimple = settings.displayMode === 'simple'

  async function handlePreview() {
    if (!youtubeUrl.trim()) return
    setLoading(true)
    setError(null)
    setPreview(null)
    setSelectedCandidate(null)
    setResult(null)
    autoConfirmedFor.current = null
    try {
      const data = await previewSync(youtubeUrl.trim())
      setPreview(data)
      if (data.candidates.length > 0) {
        setSelectedCandidate(data.candidates[0])
      }
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  async function handleConfirm() {
    if (!preview || !selectedCandidate) return
    setLoading(true)
    setError(null)
    try {
      const target = await destination.resolve()
      if (!target) {
        setError(NO_DESTINATION_MESSAGE)
        return
      }
      const sync = await confirmSong(preview.sync_id, selectedCandidate, target)
      setResult(sync)
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  // Modo rápido (spec §22): once a destination playlist is picked, a
  // high-confidence single-song match confirms itself instead of waiting
  // for the extra click. Never applies to playlists (spec §21 — those are
  // a "big operation" and always need explicit confirmation).
  useEffect(() => {
    if (settings.safetyMode !== 'rapido') return
    if (!preview || !selectedCandidate || !destination.selectedId) return
    // A hand-picked track never auto-confirms: fast mode trusts the match
    // score, and a manual pick has none.
    if (selectedCandidate.manual || selectedCandidate.confidence < settings.fastModeThreshold) return
    if (autoConfirmedFor.current === preview.sync_id) return
    autoConfirmedFor.current = preview.sync_id
    handleConfirm()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [destination.selectedId, selectedCandidate, preview, settings.safetyMode, settings.fastModeThreshold])


  return (
    <div>
      <div className="search-row">
        <input
          type="text"
          placeholder="Pegá una URL de YouTube"
          value={youtubeUrl}
          onChange={(e) => setYoutubeUrl(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handlePreview()}
        />
        <button onClick={handlePreview} disabled={loading}>
          Buscar
        </button>
      </div>

      {error && <ErrorNotice message={error} />}

      {result && <SongResult sync={result} />}

      {preview && !result && (
        <div className="results">
          <p className="video-title">
            Video: <strong>{preview.video.title}</strong> — {preview.video.channel_title}
          </p>

          <DraftNotice failed={draft.failedSyncIds.includes(preview.sync_id)} />

          <SongReview
            key={preview.sync_id}
            candidates={preview.candidates}
            selected={selectedCandidate}
            onSelect={(candidate) => {
              setSelectedCandidate(candidate)
              draft.save(preview.sync_id, null, candidate)
            }}
            isSimple={isSimple}
            destination={destination}
            loading={loading}
            onConfirm={handleConfirm}
          />
        </div>
      )}
    </div>
  )
}
