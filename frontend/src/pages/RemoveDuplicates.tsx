import { useEffect, useState } from 'react'
import { ApiError, getDuplicates, removeDuplicates } from '../api'
import { friendlyError } from '../format'
import type { DuplicatesResponse, PlaylistTrack, RemovableGroup, RemoveDuplicatesResult } from '../types'

// Per group: leave it as is, drop only exact repeats, or the URI of the one
// version to keep.
const SKIP = 'skip'
const EXACT = 'exact'

const copies = (n: number) => (n === 1 ? '1 copia' : `${n} copias`)

function defaultChoice({ versions, same_recording }: RemovableGroup): string {
  if (same_recording) return versions[0].uri
  // Different versions are never preselected for removal.
  return versions.some((v) => v.copies > 1) ? EXACT : SKIP
}

// What would be sent for a group, or null when nothing would be removed.
function plan({ versions }: RemovableGroup, choice: string) {
  if (choice === SKIP) return null
  const chosen = versions.map((v) => ({ ...v, keep: choice === EXACT || v.uri === choice }))
  const removed = chosen.reduce((n, v) => n + v.copies - (v.keep ? 1 : 0), 0)
  return removed ? { versions: chosen, removed } : null
}

function duration(ms: number): string {
  const seconds = Math.round(ms / 1000)
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

function SongLinks({ songs }: { songs: PlaylistTrack[] }) {
  return (
    <ul className="track-list">
      {songs.map((t) => (
        <li key={t.uri}>
          <a href={t.external_url} target="_blank" rel="noreferrer">
            {t.name} — {t.artists}
          </a>
        </li>
      ))}
    </ul>
  )
}

export default function RemoveDuplicates({ playlistId }: { playlistId: string }) {
  const [data, setData] = useState<DuplicatesResponse | null>(null)
  const [choices, setChoices] = useState<string[]>([])
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<RemoveDuplicatesResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Songs to check by hand when we don't know how the removal ended.
  const [atRisk, setAtRisk] = useState<PlaylistTrack[]>([])

  useEffect(() => {
    getDuplicates(playlistId)
      .then((loaded) => {
        setData(loaded)
        setChoices(loaded.groups.map(defaultChoice))
      })
      .catch((e) => setError(friendlyError(e)))
  }, [playlistId])

  const plans = data ? data.groups.map((g, i) => plan(g, choices[i])).filter((p) => p !== null) : []
  const total = plans.reduce((n, p) => n + p.removed, 0)

  async function handleRemove() {
    if (!data) return
    const confirmed = window.confirm(
      `¿Quitar ${copies(total)} de la playlist "${data.playlist_name}" en Spotify?\n\n` +
        'En las canciones repetidas queda una copia en su lugar (Spotify la va a mostrar como agregada hoy). ' +
        'No cierres la pestaña hasta que termine.',
    )
    if (!confirmed) return
    setLoading(true)
    setError(null)
    try {
      setResult(
        await removeDuplicates(
          playlistId,
          plans.map((p) => ({ versions: p.versions.map(({ uri, copies, keep }) => ({ uri, copies, keep })) })),
        ),
      )
    } catch (e) {
      setError(friendlyError(e))
      // A 4xx means it was refused before touching the playlist.
      if (!(e instanceof ApiError) || e.status >= 500) {
        setAtRisk(plans.flatMap((p) => p.versions.filter((v) => v.keep && v.copies > 1)))
      }
    } finally {
      setLoading(false)
    }
  }

  if (result) {
    return (
      <div className="result-banner">
        <p>
          Se quitaron {copies(result.removed_count)} de <strong>{result.playlist_name}</strong>.
        </p>
        {result.needs_readd.length > 0 && (
          <>
            <p className="error">
              No pudimos volver a agregar estas canciones. Agregalas de nuevo a la playlist a mano:
            </p>
            <SongLinks songs={result.needs_readd} />
          </>
        )}
        {result.stopped && (
          <p className="error">Algo falló y frenamos ahí. Volvé a analizar la playlist para ver cómo quedó.</p>
        )}
        {result.skipped.map((s) => (
          <p key={s.name}>
            No tocamos "{s.name}": {s.reason}
          </p>
        ))}
      </div>
    )
  }

  if (error) {
    return (
      <>
        <p className="error">{error}</p>
        {atRisk.length > 0 && (
          <>
            <p>No sabemos cómo terminó. Revisá la playlist y, si falta alguna de estas, volvé a agregarla:</p>
            <SongLinks songs={atRisk} />
          </>
        )}
      </>
    )
  }

  if (!data) return <p className="loading">Revisando qué se puede quitar</p>
  if (!data.can_modify) {
    return <p className="empty-hint">Solo podés quitar duplicados de playlists que creaste vos.</p>
  }
  if (data.groups.length === 0) return null

  return (
    <div className="preview-summary">
      <p>Elegí qué dejar en cada grupo. Revisá bien: pueden ser versiones distintas (en vivo, remaster…).</p>
      {data.groups.map((group, i) => {
        const { versions } = group
        const radio = (value: string, label: string) => (
          <label className="checkbox-inline">
            <input
              type="radio"
              name={`dup-${i}`}
              checked={choices[i] === value}
              disabled={loading}
              onChange={() => setChoices((prev) => prev.map((c, j) => (j === i ? value : c)))}
            />
            {label}
          </label>
        )
        return (
          <fieldset key={versions[0].uri}>
            <legend>
              {versions[0].name} — {versions[0].artists}
            </legend>
            {versions.map((v) => (
              <div key={v.uri}>
                {radio(v.uri, `Dejar solo: ${v.name} · ${v.album} · ${duration(v.duration_ms)} (${copies(v.copies)})`)}{' '}
                <a href={v.external_url} target="_blank" rel="noreferrer">
                  Escuchar
                </a>
              </div>
            ))}
            {versions.length > 1 && versions.some((v) => v.copies > 1) && (
              <div>{radio(EXACT, 'Dejar una copia de cada versión')}</div>
            )}
            <div>{radio(SKIP, 'No tocar')}</div>
          </fieldset>
        )
      })}
      <button onClick={handleRemove} disabled={loading || total === 0}>
        {loading ? 'Quitando…' : `Quitar ${copies(total)}`}
      </button>
    </div>
  )
}
