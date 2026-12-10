import { getUndoPreview, undoSync } from '../api'
import type { Sync, UndoPreview, UndoSong } from '../types'

const songs = (n: number) => (n === 1 ? '1 canción' : `${n} canciones`)

function keptSummary(kept: UndoSong[]): string {
  return kept.map((s) => `• ${s.title}: ${s.reason}`).join('\n')
}

function question({ playlist_name, removable, gone_count, kept }: UndoPreview): string {
  const lines = [
    removable.length
      ? `¿Quitar ${songs(removable.length)} de la playlist "${playlist_name}" en Spotify? La playlist no se borra.`
      : `No queda nada para quitar de la playlist "${playlist_name}". ¿Marcar la importación como deshecha?`,
  ]
  if (gone_count) lines.push(`Ya no están en la playlist: ${songs(gone_count)}.`)
  if (kept.length) lines.push(`Se van a dejar ${songs(kept.length)} para no borrar de más:\n${keptSummary(kept)}`)
  return lines.join('\n\n')
}

// Asks first. Returns the updated sync (null if nothing was done) and what to
// tell the user.
export async function undoImport(syncId: number): Promise<{ sync: Sync | null; message: string | null }> {
  const preview = await getUndoPreview(syncId)
  const { removable, gone_count, kept, playlist_name } = preview
  if (!removable.length && !gone_count) {
    return {
      sync: null,
      message: `No se puede quitar ninguna canción de "${playlist_name}" sin riesgo de borrar de más:\n${keptSummary(kept)}`,
    }
  }
  if (!window.confirm(question(preview))) return { sync: null, message: null }

  const result = await undoSync(
    syncId,
    removable.map((s) => s.item_id),
  )
  const message = [`Quitadas de "${playlist_name}": ${songs(result.removed_count)}.`]
  if (result.kept.length) message.push(`Se dejaron ${songs(result.kept.length)}:\n${keptSummary(result.kept)}`)
  return { sync: result.sync, message: message.join('\n') }
}
