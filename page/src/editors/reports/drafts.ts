import { useRef, useState } from 'react'
import type { ReportBlock, ReportDocument } from '@/api/types'

/**
 * Tells whether two values stand for the same thing, whatever order their keys were written in.
 * A report compares the version on screen with the draft a person holds, so a block that reads
 * differently only by the order of its keys is the same block.
 */
export function sameValue(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true
  if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null) return false
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false
    return a.every((one, at) => sameValue(one, b[at]))
  }
  const left = a as Record<string, unknown>
  const right = b as Record<string, unknown>
  const keys = Object.keys(left)
  if (keys.length !== Object.keys(right).length) return false
  return keys.every((key) => Object.prototype.hasOwnProperty.call(right, key) && sameValue(left[key], right[key]))
}

let made = 0

/** Answers an id no other call of this page answers, named for the block or the section it stands for. */
export function freshId(prefix: 'b' | 'g'): string {
  made += 1
  return prefix + '_' + Date.now().toString(36) + made.toString(36)
}

/** The fields of one side panel: the value it holds, whether the person changed it, and the write it waits on. */
export interface Draft<T> {
  draft: T
  edited: boolean
  moved: T | null
  set: (patch: Partial<T>) => void
  reset: () => void
  keepMine: () => void
  takeCurrent: () => void
}

interface Held<T> {
  seq: number
  base: T
  draft: T
}

/**
 * Holds the fields of a side panel over the value the version on screen answers: an untouched
 * draft follows every write, a touched one keeps what the person typed and names the value that
 * changed under it, and one the version on screen holds exactly is caught up to it, so a write
 * of the person's own is not offered back as another's change. Keeping mine keeps the fields the
 * person changed and takes the rest from the version on screen.
 */
export function useDraft<T extends object>(current: T, seq: number): Draft<T> {
  const [held, setHeld] = useState<Held<T>>(() => ({ seq, base: current, draft: current }))
  const touched = !sameValue(held.draft, held.base)
  if (held.seq !== seq && (!touched || sameValue(current, held.draft))) setHeld({ seq, base: current, draft: current })
  const base = touched ? held.base : current
  const draft = touched ? held.draft : current
  const set = (patch: Partial<T>): void => setHeld((state) => ({ ...state, draft: { ...state.draft, ...patch } }))
  return {
    draft,
    edited: touched,
    moved: touched && !sameValue(current, held.base) ? current : null,
    set,
    reset: () => setHeld({ seq, base, draft: base }),
    keepMine: () =>
      setHeld((state) => {
        const kept = { ...current }
        for (const key of Object.keys(state.draft) as (keyof T)[]) {
          if (!sameValue(state.draft[key], state.base[key])) kept[key] = state.draft[key]
        }
        return { seq, base: current, draft: kept }
      }),
    takeCurrent: () => setHeld({ seq, base: current, draft: current }),
  }
}

/** What became of the block a side panel holds, as the version on screen answers it. */
export type Standing =
  | { kind: 'current' }
  | { kind: 'moved'; current: ReportBlock }
  | { kind: 'removed'; groupId: string; position: number }

/** The settings of one block, held over the version on screen as a side panel draws them. */
export interface BlockDraft {
  draft: ReportBlock
  edited: boolean
  standing: Standing
  set: (patch: Partial<ReportBlock>) => void
  reset: () => void
  keepMine: () => void
  takeCurrent: () => void
}

interface Placed {
  groupId: string
  position: number
  block: ReportBlock
}

function placedIn(document: ReportDocument, id: string): Placed | null {
  for (const group of document.groups) {
    const position = group.blocks.findIndex((block) => block.id === id)
    if (position !== -1) return { groupId: group.id, position, block: group.blocks[position] }
  }
  return null
}

/**
 * Holds one block's settings against the version on screen, over the draft every side panel keeps:
 * the block as the version last held it, the group and the place it stood at, and the draft the
 * person types into. A block no version holds yet answers current, and one a version took away
 * answers removed with where it stood.
 */
export function useBlockDraft(document: ReportDocument, seq: number, start: ReportBlock, placed: boolean): BlockDraft {
  const where = placedIn(document, start.id)
  const held = useRef<Placed>({ groupId: '', position: 0, block: start })
  const seen = useRef(placed)
  if (where !== null) {
    held.current = where
    seen.current = true
  }
  const draft = useDraft(held.current.block, seq)
  const standing: Standing =
    where === null
      ? seen.current
        ? { kind: 'removed', groupId: held.current.groupId, position: held.current.position }
        : { kind: 'current' }
      : draft.moved === null
        ? { kind: 'current' }
        : { kind: 'moved', current: draft.moved }
  return {
    draft: draft.draft,
    edited: draft.edited,
    standing,
    set: draft.set,
    reset: draft.reset,
    keepMine: draft.keepMine,
    takeCurrent: draft.takeCurrent,
  }
}

