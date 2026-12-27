import { withoutToken } from '@/api/client'
import { useSystem } from '@/api/queries'
import { useUi } from '@/store/ui'
import { useIdentity } from './identity'

export type AccountPart = 'profile' | 'organisations' | 'engines' | 'apps' | 'security' | 'setup'

/** The six account pages, in the order the page lists them. */
export const ACCOUNT_PARTS: { part: AccountPart; label: string; path: string }[] = [
  { part: 'profile', label: 'Profile', path: '' },
  { part: 'organisations', label: 'Organisations', path: '/organisations' },
  { part: 'engines', label: 'Engines', path: '/engines' },
  { part: 'apps', label: 'Connected apps', path: '/apps' },
  { part: 'security', label: 'Security', path: '/security' },
  { part: 'setup', label: 'Setup guide', path: '/setup' },
]

/** The address of an account page, carrying the page it was opened from and the system on the canvas. */
export function accountHref(account: string, part: AccountPart, back: string, name: string | null): string {
  const page = ACCOUNT_PARTS.find((one) => one.part === part)
  if (page === undefined) throw new Error(`no account page: ${part}`)
  const address = `${account}${page.path}?back=${encodeURIComponent(back)}`
  return name === null || name === '' ? address : `${address}&name=${encodeURIComponent(name)}`
}

/** A function giving an account page's address, or null unless a person is signed in and the server names an account. */
export function useAccountHref(): ((part: AccountPart) => string) | null {
  const { person, account } = useIdentity()
  const systemId = useUi((s) => s.canvasSystemId)
  const read = useSystem(systemId ?? '', systemId !== null)
  const name = read.data?.value.name ?? null
  if (person === null || account === null) return null
  return (part) => {
    const here = `${window.location.pathname}${window.location.search}${window.location.hash}`
    const back = `${window.location.origin}${withoutToken(here)}`
    return accountHref(account, part, back, name)
  }
}
