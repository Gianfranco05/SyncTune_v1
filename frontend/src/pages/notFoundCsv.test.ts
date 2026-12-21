import { describe, expect, it } from 'vitest'
import type { NotFoundSong } from '../types'
import { notFoundCsv } from './notFoundCsv'

const song: NotFoundSong = {
  video_id: 'abc',
  title: 'Canción',
  channel_title: 'Canal',
  source_name: 'Mix',
  created_at: '2026-09-22T12:00:00Z',
}

const firstCell = (title: string) => notFoundCsv([{ ...song, title }]).split('\r\n"')[1].split('";"')[0]

describe('notFoundCsv', () => {
  it('starts with a BOM and has a header and a row per song', () => {
    const csv = notFoundCsv([song, { ...song, channel_title: null }])

    expect(csv.startsWith('\uFEFF"Título";"Canal";')).toBe(true)
    const rows = csv.trimEnd().split('\r\n')
    expect(rows).toHaveLength(3)
    expect(rows[1]).toMatch(/^"Canción";"Canal";"Mix";/)
    expect(rows[1]).toContain('"https://www.youtube.com/watch?v=abc";"https://open.spotify.com/search/Canci%C3%B3n"')
    expect(rows[2]).toMatch(/^"Canción";"";"Mix";/)
  })

  it('escapes quotes and keeps separators and line breaks inside the cell', () => {
    expect(notFoundCsv([{ ...song, title: 'A "B"; C, D\nE' }])).toContain('\r\n"A ""B""; C, D\nE";"Canal"')
  })

  it.each(['=1+1', '+1', '-1', '@SUM(A1)', '\t=1', '\r=1'])('does not leave %j as a formula', (title) => {
    expect(firstCell(title)).toBe(`'${title}`)
  })

  it('protects the other cells too, and leaves normal titles alone', () => {
    expect(notFoundCsv([{ ...song, channel_title: '=1', source_name: '@x' }])).toContain(`"'=1";"'@x"`)
    expect(firstCell('A = B')).toBe('A = B')
  })
})
