// Hash routes, which work on static hosts (spec §7.1):
//   #/                       Home
//   #/sample/{id}/{ply}      a classic, restorable on reload
//   #/g/{id}/{ply}           a game saved in this browser (Recent), restorable on reload; {id} is its content
//                            hash (storage gameId). The older #/recent/{id}/{ply} still opens.
//   …/{ply}/overview         the overview opened over that move
//   #/p/{moves}/{ply}?w=… a shared link carrying the game itself (shareLink.ts); it opens as a saved game or a new
//                            analysis and is never left in the history
//   #/report                 a report opened from a file that could not be saved (not restorable)
//   #/live                   a live analysis (not restorable; it becomes #/g/{id} when it finishes)

export type ReviewSource = 'sample' | 'recent' | 'file' | 'live' | 'shared'

export type Route =
  | { view: 'home' }
  | { view: 'review'; source: ReviewSource; id?: string; ply?: number; /** The overview opened over `ply`. */ overview?: boolean }

export const HOME: Route = { view: 'home' }

const ID = /^[A-Za-z0-9_-]+$/

/** A ply from a path segment: a whole number, otherwise 0 (the overview). */
function parsePly(text: string | undefined): number {
  return text !== undefined && /^\d{1,4}$/.test(text) ? Number(text) : 0
}

/** The route a `location.hash` stands for; anything unknown is Home. */
export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#\/?/, '').split(/[?]/)[0].replace(/\/+$/, '')
  const [kind, id, ply, extra] = path.split('/')
  switch (kind) {
    case 'sample':
    case 'recent':
    case 'g': {
      if (!id || !ID.test(id)) return HOME
      const at = parsePly(ply)
      const route: Route = { view: 'review', source: kind === 'sample' ? 'sample' : 'recent', id, ply: at }
      return at > 0 && extra === 'overview' ? { ...route, overview: true } : route
    }
    case 'p':
      return id && ID.test(id) ? { view: 'review', source: 'shared', id } : HOME
    case 'report':
      return { view: 'review', source: 'file' }
    case 'live':
      return { view: 'review', source: 'live' }
    default:
      return HOME
  }
}

/** The hash for a route: "#/", "#/sample/opera/17", "#/report". */
export function formatRoute(route: Route): string {
  if (route.view === 'home') return '#/'
  switch (route.source) {
    case 'sample':
    case 'recent': {
      const ply = route.ply ?? 0
      const over = route.overview && ply > 0 ? '/overview' : ''
      return `#/${route.source === 'sample' ? 'sample' : 'g'}/${route.id ?? ''}/${ply}${over}`
    }
    case 'file':
      return '#/report'
    case 'live':
      return '#/live'
    case 'shared':
      return `#/p/${route.id ?? ''}`
  }
}

export const sampleRoute = (id: string, ply = 0): Route => ({ view: 'review', source: 'sample', id, ply })
export const recentRoute = (id: string, ply = 0): Route => ({ view: 'review', source: 'recent', id, ply })
export const FILE_ROUTE: Route = { view: 'review', source: 'file' }
export const LIVE_ROUTE: Route = { view: 'review', source: 'live' }

/** Only routes that name a game can be opened again after a reload. */
export function isRestorable(route: Route): boolean {
  return route.view === 'review' && (route.source === 'sample' || route.source === 'recent')
}

/** The same route at another ply, with the overview open over it or not (only restorable routes carry these). */
export function withPly(route: Route, ply: number, overview = false): Route {
  if (route.view !== 'review' || !isRestorable(route)) return route
  const { overview: _drop, ...rest } = route
  return overview && ply > 0 ? { ...rest, ply, overview: true } : { ...rest, ply }
}

/** Do two routes name the same screen, ignoring the ply? */
export function sameScreen(a: Route, b: Route): boolean {
  if (a.view !== b.view) return false
  if (a.view === 'home' || b.view === 'home') return true
  return a.source === b.source && a.id === b.id
}
