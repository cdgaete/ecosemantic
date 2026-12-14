import { useServer } from '@/api/queries'
import type { Person } from '@/api/types'
import { useUi } from '@/store/ui'

export interface Identity {
  person: Person | null
  name: string | null
  local: boolean
  unnamed: boolean
  actor: string | null
  account: string | null
  version: string | null
}

/**
 * Who the page writes as: the person the server is signed in as; this browser's own name once the
 * server answers that it names no person; and neither while that answer is still to come, so no
 * form asks for a name it may not need nor posts one the server would ignore. A form writes with
 * `actor`, the name the request carries and `null` where the server writes as the signed-in
 * person, and stays shut while `unnamed` holds.
 */
export function useIdentity(): Identity {
  const details = useServer().data
  const person = details?.person ?? null
  const name = useUi((s) => s.person)
  const local = details !== undefined && person === null
  return {
    person,
    name,
    local,
    unnamed: local && name === null,
    actor: person === null ? name : null,
    account: details?.account ?? null,
    version: details?.version ?? null,
  }
}
