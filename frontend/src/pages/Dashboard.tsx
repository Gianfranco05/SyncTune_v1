import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getDashboard } from '../api'
import { formatDate, statusKey, statusLabel } from '../format'
import type { DashboardResponse } from '../types'
import ErrorNotice from './ErrorNotice'

function StatTile({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="stat-tile">
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  )
}

export default function Dashboard() {
  const [data, setData] = useState<DashboardResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    getDashboard()
      .then(setData)
      .catch((e) => setError(e instanceof ApiError ? e.message : 'No pudimos cargar el dashboard.'))
  }, [])

  useEffect(load, [load])

  function retry() {
    setError(null)
    load()
  }

  if (error) return <ErrorNotice message={error} onRetry={retry} />
  if (data === null) return <p className="loading">Cargando...</p>

  const { stats, recent } = data

  const noActivity = recent.length === 0

  return (
    <div>
      <h2>Dashboard</h2>

      {noActivity ? (
        <div className="empty-state">
          <p>Todavía no sincronizaste ninguna canción.</p>
          <Link className="button" to="/">
            Importar canción
          </Link>
        </div>
      ) : (
        <>
          <div className="stats-grid">
            <StatTile label="Canciones sincronizadas" value={stats.songs_synced} />
            <StatTile label="Playlists con canciones agregadas" value={stats.playlists_touched} />
            <StatTile label="Duplicados evitados" value={stats.duplicates_skipped} />
            <StatTile label="Revisiones pendientes" value={stats.pending_review} />
            <StatTile
              label="Confianza promedio"
              value={stats.average_confidence != null ? `${stats.average_confidence.toFixed(0)}%` : '—'}
            />
            <StatTile
              label="Última sincronización"
              value={stats.last_sync_at ? formatDate(stats.last_sync_at) : '—'}
            />
          </div>

          <h3>Actividad reciente</h3>
          <ul className="history-list">
            {recent.map((sync) => (
              <li key={sync.id} className="history-item">
                <div className="history-main">
                  <strong>{sync.source_name}</strong>
                  <span className={`status status-${statusKey(sync)}`}>{statusLabel(sync)}</span>
                </div>
                <div className="history-meta">
                  {sync.destination_name && <span>Playlist: {sync.destination_name} · </span>}
                  {formatDate(sync.created_at)}
                </div>
                {sync.status === 'review' && (
                  <div className="history-detail">
                    <Link to={`/history/${sync.id}`}>Retomar revisión</Link>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
