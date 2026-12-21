import { formatDate } from '../format'
import type { NotFoundSong } from '../types'

export const youtubeVideoUrl = (song: NotFoundSong) =>
  `https://www.youtube.com/watch?v=${encodeURIComponent(song.video_id)}`

export const spotifySearchUrl = (song: NotFoundSong) =>
  `https://open.spotify.com/search/${encodeURIComponent(song.title)}`

// Excel only reads the file as UTF-8 when it starts with a BOM.
const BOM = '\uFEFF'
// What Excel splits on in Spanish locales; with a comma it would put every
// field in a single column.
const SEPARATOR = ';'

function cell(value: string): string {
  // YouTube titles are untrusted: Excel would run these as a formula.
  const safe = /^[=+\-@\t\r\n]/.test(value) ? `'${value}` : value
  return `"${safe.replaceAll('"', '""')}"`
}

export function notFoundCsv(songs: NotFoundSong[]): string {
  const rows = [
    ['Título', 'Canal', 'Origen', 'Fecha', 'Video en YouTube', 'Buscar en Spotify'],
    ...songs.map((song) => [
      song.title,
      song.channel_title ?? '',
      song.source_name,
      formatDate(song.created_at),
      youtubeVideoUrl(song),
      spotifySearchUrl(song),
    ]),
  ]
  return BOM + rows.map((row) => row.map(cell).join(SEPARATOR)).join('\r\n') + '\r\n'
}

export function downloadNotFoundCsv(songs: NotFoundSong[]): void {
  const url = URL.createObjectURL(new Blob([notFoundCsv(songs)], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'canciones-sin-coincidencia.csv'
  link.click()
  // Not right away: some browsers have not started reading it yet.
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
