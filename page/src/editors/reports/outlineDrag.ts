import type { DragEvent, KeyboardEvent } from 'react'

/** The block or section a drag of an outline carries until it is dropped or let go. */
export type Dragged = { kind: 'block'; blockId: string } | { kind: 'section'; groupId: string }

/** Starts a drag of a block or section, naming it in the transfer and holding it. */
export function startDrag(event: DragEvent<HTMLElement>, dragged: Dragged, hold: (dragged: Dragged | null) => void): void {
  event.dataTransfer.setData('text/plain', dragged.kind === 'block' ? dragged.blockId : dragged.groupId)
  event.dataTransfer.effectAllowed = 'move'
  hold(dragged)
}

/** Steps a handle by one place with Alt and an arrow key, where the caller offers a step. */
export function stepByKey(event: KeyboardEvent<HTMLElement>, onStep?: (by: -1 | 1) => void): void {
  if (onStep === undefined || !event.altKey) return
  if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
  event.preventDefault()
  onStep(event.key === 'ArrowUp' ? -1 : 1)
}
