import type { ReactNode } from 'react'

const BREAK_AFTER = '_+-*/^(),='

/** Draws text with a <wbr /> after each underscore and formula operator. */
export function breakable(text: string): ReactNode {
  const nodes: ReactNode[] = []
  let from = 0
  for (let at = 0; at < text.length; at++) {
    if (!BREAK_AFTER.includes(text[at])) continue
    nodes.push(text.slice(from, at + 1), <wbr key={at} />)
    from = at + 1
  }
  if (from < text.length) nodes.push(text.slice(from))
  return nodes
}
