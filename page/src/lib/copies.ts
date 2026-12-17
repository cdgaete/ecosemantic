import type { CopiedFrom } from '@/api/types'
import { shortHash, shortId } from './format'

/** Where a copy came from, the engine or the organisation it names and the state it left at, as a
 * card and a system's page word it, and null for a system that records no origin. */
export function copyOrigin(copiedFrom: CopiedFrom | null): string | null {
  if (copiedFrom === null) return null
  const place = copiedFrom.place === 'engine' ? 'this computer' : 'EcoSemantic Cloud'
  const named = copiedFrom.place === 'engine' ? `engine ${shortId(copiedFrom.source)}` : `organisation ${copiedFrom.source}`
  return `Copied from ${place} · ${named} · ${shortHash(copiedFrom.hash)}`
}
