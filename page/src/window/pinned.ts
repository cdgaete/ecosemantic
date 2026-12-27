import { createContext } from 'react'

export const PINNED_HEAD = 'sticky top-[var(--pin-head,0px)] z-[1]'

export const TABLE = 'w-full border-separate border-spacing-0 border-l border-t text-[12.5px]'

export const TABLE_BOX = 'overflow-x-clip'

export const PinnedAbove = createContext(0)

/** A part stays pinned while it and the parts above it take at most a third of the room. */
export function pins(top: number, height: number, room: number): boolean {
  return top + height <= room / 3
}

/** The height of the nearest scrolling ancestor, or the window's height when none scrolls. */
export function scrollRoom(element: HTMLElement): number {
  let node = element.parentElement
  while (node) {
    const overflowY = getComputedStyle(node).overflowY
    if (overflowY === 'auto' || overflowY === 'scroll') return node.clientHeight
    node = node.parentElement
  }
  return window.innerHeight
}
