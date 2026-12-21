// Review UI shared by the import screens and by resuming a pending review.
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { CONFIDENCE_LABEL } from '../format'
import type { ReviewItem, SpotifyTrackCandidate, Sync } from '../types'
import ErrorNotice from './ErrorNotice'
import ManualSearch from './ManualSearch'
import type { Destination, Selections } from './reviewActions'

const REMEMBERED_LABEL = 'Elegida por vos antes'

function RememberedBadge() {
  return <span className="badge badge-alta">{REMEMBERED_LABEL}</span>
}

// The automatic candidates plus the tracks picked by hand, each one once.
function withPicks(candidates: SpotifyTrackCandidate[], picks: (SpotifyTrackCandidate | null | undefined)[]) {
  const options = [...candidates]
  for (const pick of picks) {
    if (pick && !options.some((c) => c.id === pick.id)) options.push(pick)
  }
  return options
}

export function DraftNotice({ failed }: { failed: boolean }) {
  if (!failed) return null
  return (
    <p className="empty-hint" role="status">
      No pudimos guardar tus cambios. Si cerrás la página, se pierden.
    </p>
  )
}

export function SongResult({ sync }: { sync: Sync }) {
  const item = sync.items[0]
  if (!item) return null
  return (
    <div className="result-banner">
      {item.status === 'duplicate' ? (
        <p>
          ⚠ "{item.destination_title}" ya estaba en <strong>{sync.destination_name}</strong> — no se agregó de nuevo.
        </p>
      ) : (
        <p>
          ✓ "{item.destination_title}" se agregó a <strong>{sync.destination_name}</strong>.
        </p>
      )}
      <Link to="/history">Ver en el historial</Link>
    </div>
  )
}

export function PlaylistResult({ results, children }: { results: Sync[]; children?: ReactNode }) {
  const counts = { imported: 0, duplicate: 0, skipped: 0 }
  for (const item of results.flatMap((sync) => sync.items)) {
    if (item.status === 'imported') counts.imported++
    else if (item.status === 'duplicate') counts.duplicate++
    else if (item.status === 'skipped') counts.skipped++
  }
  return (
    <div className="result-banner">
      <p>
        ✓ {counts.imported} agregadas, {counts.duplicate} ya existían, {counts.skipped} ignoradas — playlist{' '}
        <strong>{results[0]?.destination_name}</strong>.
      </p>
      {children}
      <Link to="/history">Ver en el historial</Link>
    </div>
  )
}

export function DestinationPicker({ destination, placeholder }: { destination: Destination; placeholder: string }) {
  return (
    <>
      {destination.error && <ErrorNotice message={destination.error} onRetry={destination.reload} />}
      <div className="playlist-picker">
        <select
          aria-label="Playlist destino en Spotify"
          value={destination.selectedId}
          onChange={(e) => destination.setSelectedId(e.target.value)}
        >
          <option value="">{placeholder}</option>
          <optgroup label="♪ Spotify — tus playlists">
            {destination.playlists.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </optgroup>
        </select>
        <span>o</span>
        <input
          type="text"
          placeholder="Nombre de playlist nueva"
          value={destination.newName}
          onChange={(e) => destination.setNewName(e.target.value)}
        />
      </div>
    </>
  )
}

interface SongReviewProps {
  candidates: SpotifyTrackCandidate[]
  selected: SpotifyTrackCandidate | null
  onSelect: (candidate: SpotifyTrackCandidate) => void
  isSimple: boolean
  destination: Destination
  loading: boolean
  onConfirm: () => void
}

// Candidates, manual search, destination and confirmation for a single song.
export function SongReview({
  candidates,
  selected,
  onSelect,
  isSimple,
  destination,
  loading,
  onConfirm,
}: SongReviewProps) {
  // Tracks picked by hand via "Buscar manualmente", listed next to the automatic
  // candidates. A reopened review starts with the one it had, if any.
  const [manualCandidates, setManualCandidates] = useState<SpotifyTrackCandidate[]>(selected ? [selected] : [])
  const [showManual, setShowManual] = useState(false)
  // Simple mode offers no choice, except to correct an earlier one.
  const canSearch =
    !isSimple ||
    candidates.length === 0 ||
    Boolean(candidates[0].remembered) ||
    selected?.id !== candidates[0].id

  return (
    <>
      {candidates.length === 0 && (
        <div className="empty-state">
          <p>No encontramos una coincidencia confiable para esta canción.</p>
        </div>
      )}

      {isSimple ? (
        selected && (
          <div className="candidate selected">
            {selected.album_image && <img src={selected.album_image} alt="" />}
            <div className="candidate-info">
              <div className="candidate-name">{selected.name}</div>
              <div className="candidate-artists">{selected.artists}</div>
            </div>
            {selected.remembered && <RememberedBadge />}
          </div>
        )
      ) : (
        <ul className="candidates">
          {withPicks(candidates, manualCandidates).map((candidate) => (
            <li
              key={candidate.id}
              className={`candidate ${selected?.id === candidate.id ? 'selected' : ''}`}
              onClick={() => onSelect(candidate)}
            >
              {candidate.album_image && <img src={candidate.album_image} alt="" />}
              <div className="candidate-info">
                <div className="candidate-name">{candidate.name}</div>
                <div className="candidate-artists">{candidate.artists}</div>
              </div>
              {candidate.remembered ? (
                <RememberedBadge />
              ) : (
                <span
                  className={`badge badge-${candidate.confidence_level}`}
                  title={CONFIDENCE_LABEL[candidate.confidence_level]}
                >
                  {candidate.manual ? 'manual' : `${candidate.confidence.toFixed(0)}%`}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      {canSearch && (
        <div className="manual-search-toggle">
          <button className="link-button" onClick={() => setShowManual((v) => !v)}>
            Buscar manualmente
          </button>
          {showManual && (
            <ManualSearch
              onPick={(candidate) => {
                setManualCandidates((prev) => [...prev, candidate])
                onSelect(candidate)
                setShowManual(false)
              }}
            />
          )}
        </div>
      )}

      {selected && <DestinationPicker destination={destination} placeholder="Elegí una playlist" />}

      {selected && (
        <div className="preview-summary">
          <p>
            Se va a agregar <strong>{selected.name}</strong> ({selected.artists}) a{' '}
            <strong>{destination.selectedName || destination.newName || '(elegí una playlist)'}</strong>.
          </p>
          <button onClick={onConfirm} disabled={loading}>
            Confirmar cambios
          </button>
        </div>
      )}
    </>
  )
}

export function DoubtfulFilter({
  checked,
  count,
  onChange,
}: {
  checked: boolean
  count: number
  onChange: (checked: boolean) => void
}) {
  return (
    <label className="checkbox-inline">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      Ver solo las dudosas ({count})
    </label>
  )
}

interface PlaylistRowsProps {
  items: ReviewItem[]
  selections: Selections
  onSelect: (itemId: number, candidate: SpotifyTrackCandidate | null) => void
  isSimple: boolean
}

// One row per song: its match, confidence and manual search.
export function PlaylistRows({ items, selections, onSelect, isSimple }: PlaylistRowsProps) {
  // Candidates picked by hand, per item — offered in that row's dropdown.
  const [manualCandidates, setManualCandidates] = useState<Record<number, SpotifyTrackCandidate[]>>({})
  const [searchingItem, setSearchingItem] = useState<number | null>(null)

  function pickManual(itemId: number, candidate: SpotifyTrackCandidate) {
    setManualCandidates((prev) => ({ ...prev, [itemId]: [...(prev[itemId] ?? []), candidate] }))
    onSelect(itemId, candidate)
    setSearchingItem(null)
  }

  return (
    <ul className="playlist-rows">
      {items.map((item) => {
        const chosen = selections[item.item_id]
        const options = withPicks(item.candidates, [item.draft?.track, ...(manualCandidates[item.item_id] ?? [])])
        // Simple mode offers no choice, except to correct an earlier one.
        const canSearch =
          !isSimple ||
          item.candidates.length === 0 ||
          item.candidates[0].remembered ||
          chosen?.id !== item.candidates[0].id
        return (
          <li key={item.item_id} className="playlist-row">
            <div className="playlist-row-source">{item.video.title}</div>
            {isSimple ? (
              <div className="playlist-row-source">{chosen ? `${chosen.name} — ${chosen.artists}` : 'Ignorar'}</div>
            ) : (
              <select
                aria-label={`Coincidencia para ${item.video.title}`}
                value={chosen ? chosen.id : ''}
                onChange={(e) => onSelect(item.item_id, options.find((c) => c.id === e.target.value) ?? null)}
              >
                <option value="">Ignorar</option>
                {options.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} — {c.artists}
                    {c.remembered
                      ? ` (${REMEMBERED_LABEL.toLowerCase()})`
                      : c.manual
                        ? ' (manual)'
                        : ` (${c.confidence.toFixed(0)}%)`}
                  </option>
                ))}
              </select>
            )}
            {isSimple && chosen?.remembered && <RememberedBadge />}
            {!isSimple &&
              (chosen?.remembered ? (
                <RememberedBadge />
              ) : chosen ? (
                chosen.manual ? (
                  <span className="badge">manual</span>
                ) : (
                  <span
                    className={`badge badge-${chosen.confidence_level}`}
                    title={CONFIDENCE_LABEL[chosen.confidence_level]}
                  >
                    {chosen.confidence.toFixed(0)}%
                  </span>
                )
              ) : (
                <span className="badge">—</span>
              ))}
            {canSearch && (
              <div className="playlist-row-manual">
                <button
                  className="link-button"
                  onClick={() => setSearchingItem(searchingItem === item.item_id ? null : item.item_id)}
                >
                  Buscar manualmente
                </button>
                {searchingItem === item.item_id && (
                  <ManualSearch onPick={(candidate) => pickManual(item.item_id, candidate)} />
                )}
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}
