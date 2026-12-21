// "Export JSON": hand the reader the finished report as a file.

import type { GameReport } from '../types'
import { playerName } from './format'

/** "Paul Morphy" -> "paul-morphy"; accents drop, anything else becomes a hyphen. */
export function slugify(text: string): string {
  return text
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40)
    .replace(/-+$/, '')
}

function isoDate(headers: Record<string, string>, now: Date): string {
  const date = /^(\d{4})\.(\d{2})\.(\d{2})$/.exec(headers.Date ?? headers.UTCDate ?? '')
  if (date && Number(date[2]) >= 1 && Number(date[2]) <= 12 && Number(date[3]) >= 1) return `${date[1]}-${date[2]}-${date[3]}`
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/** "{white}-vs-{black}-{yyyy-mm-dd}.json": the game's date, or today when the PGN has none. */
export function exportFilename(headers: Record<string, string>, now: Date = new Date()): string {
  const white = slugify(playerName(headers, 'white')) || 'white'
  const black = slugify(playerName(headers, 'black')) || 'black'
  return `${white}-vs-${black}-${isoDate(headers, now)}.json`
}

/** Download the report as JSON. Returns false when there is no report yet. */
export function exportReport(report: GameReport | null): boolean {
  if (!report) return false
  const blob = new Blob([`${JSON.stringify(report, null, 2)}\n`], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = exportFilename(report.headers)
  link.hidden = true
  document.body.append(link)
  link.click()
  link.remove()
  // Revoking at once can cancel the download in some browsers.
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
  return true
}
