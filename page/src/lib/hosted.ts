import type { Theme } from '@/lib/theme'

/** The name a host gives the iframe it holds this page in. */
export const HOSTED_NAME = 'ecosemantic-hosted'

/** Whether a window is displayed inside a host frame named for this page. */
export function hosted(view: Pick<Window, 'name' | 'parent'>): boolean {
  return view.name === HOSTED_NAME && view.parent !== view
}

/** The address and product system the page shows, told to the host that frames it, and whether the host's history gains an entry for it. */
export interface PageAt { source: 'ecosemantic-page'; kind: 'at'; path: string; system: string | null; title: string; state: unknown; entry: 'new' | 'same' }

/** The theme a hosted page shows, told to the host that frames it. */
export interface PageTheme { source: 'ecosemantic-page'; kind: 'theme'; theme: Theme }

/** The address a host asks the framed page to show, with the state the page gave it, as a move of its own or as an entry the host already holds. */
export interface HostGo { source: 'ecosemantic-host'; kind: 'go'; path: string; state: unknown; entry: 'new' | 'same' }

function refused(path: string): Error {
  return new Error(`the host asked for a path off this site: ${path}`)
}

/** The HostGo from the frame's parent on its own origin, or null for every other message; a path that would leave the site throws. */
export function goOf(event: MessageEvent, view: Window): HostGo | null {
  if (event.source !== view.parent || event.origin !== view.location.origin) return null
  const data: unknown = event.data
  if (typeof data !== 'object' || data === null) return null
  const message = data as Partial<HostGo>
  if (
    message.source !== 'ecosemantic-host' ||
    message.kind !== 'go' ||
    typeof message.path !== 'string' ||
    (message.entry !== 'new' && message.entry !== 'same')
  ) return null
  const path = message.path
  if (!path.startsWith('/') || path.startsWith('//')) throw refused(path)
  if (new URL(path, view.location.origin).origin !== view.location.origin) throw refused(path)
  return { source: 'ecosemantic-host', kind: 'go', path, state: message.state ?? null, entry: message.entry }
}

/** Makes a hosted page's moves replace its own history entry, since its host keeps the tab's. */
export function leaveEntries(view: Window): void {
  view.history.pushState = view.history.replaceState.bind(view.history)
}

/** Opens an address in the top window while hosted, and in this one otherwise, refusing a missing top window. */
export function leave(view: Window, href: string): void {
  if (!hosted(view)) {
    view.location.assign(href)
    return
  }
  const top = view.top
  if (top === null) throw new Error(`the host frame holds no top window for ${href}`)
  top.location.assign(href)
}
