import type { ReportDocument } from '@/api/types'

/** Where a block lands: the section and its position among the blocks that section holds without it. */
export interface BlockMove {
  groupId: string
  position: number
}

/** The move one place up or down makes: a block into a section and position, or a section into a position. */
export type Step = { kind: 'block'; groupId: string; position: number } | { kind: 'section'; position: number }

function sectionAt(document: ReportDocument, groupId: string): number {
  const at = document.groups.findIndex((group) => group.id === groupId)
  if (at < 0) throw new Error('the report holds no section ' + groupId)
  return at
}

function blockAt(document: ReportDocument, blockId: string): { section: number; at: number } {
  for (const [section, group] of document.groups.entries()) {
    const at = group.blocks.findIndex((block) => block.id === blockId)
    if (at >= 0) return { section, at }
  }
  throw new Error('the report holds no block ' + blockId)
}

/**
 * Where a block lands dropped on a place of a section: the place counts the blocks the section
 * holds with the block in it, before, between and after them, and the answer is the position a
 * move reads among the blocks the section holds without it. Null where the block would stand
 * where it stands.
 */
export function blockMove(document: ReportDocument, blockId: string, groupId: string, slot: number): BlockMove | null {
  const from = blockAt(document, blockId)
  const staying = document.groups[from.section].id === groupId
  const position = staying && slot > from.at ? slot - 1 : slot
  if (staying && position === from.at) return null
  return { groupId, position }
}

/**
 * Where a section lands dropped on a place of the document: the place counts the sections the
 * document holds with the section in it, and the answer is the position a change of a section
 * reads among the sections the document holds without it. Null where it would stand where it
 * stands.
 */
export function sectionMove(document: ReportDocument, groupId: string, slot: number): number | null {
  const at = sectionAt(document, groupId)
  const position = slot > at ? slot - 1 : slot
  return position === at ? null : position
}

/**
 * The move one place up or down of a block or a section: a block at the edge of its section
 * moves to the end of the section before it or the start of the section after it, and null where
 * the move leaves the document.
 */
export function stepped(document: ReportDocument, id: string, step: -1 | 1): Step | null {
  for (const [section, group] of document.groups.entries()) {
    const at = group.blocks.findIndex((block) => block.id === id)
    if (at < 0) continue
    const inside = at + step
    if (inside >= 0 && inside < group.blocks.length) return { kind: 'block', groupId: group.id, position: inside }
    const edge = step === -1 ? document.groups[section - 1] : document.groups[section + 1]
    if (edge === undefined) return null
    return { kind: 'block', groupId: edge.id, position: step === -1 ? edge.blocks.length : 0 }
  }
  const at = sectionAt(document, id) + step
  if (at < 0 || at >= document.groups.length) return null
  return { kind: 'section', position: at }
}

