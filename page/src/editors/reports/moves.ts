import type { GroupPlace, Outline, ReportDocument } from '@/api/types'

/** One group of places: its id, its place and the ids of the entries it holds in order. */
export interface PlaceGroup {
  id: string
  place: GroupPlace
  ids: string[]
}

/** The groups and the entries they hold, in order, for a report or a template outline. */
export interface Places {
  groups: PlaceGroup[]
}

/** The places a report document makes of its groups and blocks. */
export function placesOf(document: ReportDocument): Places {
  return {
    groups: document.groups.map((group) => ({
      id: group.id,
      place: group.place,
      ids: group.blocks.map((block) => block.id),
    })),
  }
}

/** The places a template outline makes of its groups and entries. */
export function placesOfOutline(outline: Outline): Places {
  return {
    groups: outline.groups.map((group) => ({
      id: group.id,
      place: group.place,
      ids: group.entries.map((entry) => entry.id),
    })),
  }
}

/** Where a block lands: the section and its position among the blocks that section holds without it. */
export interface BlockMove {
  groupId: string
  position: number
}

/** The move one place up or down makes: a block into a section and position, or a section into a position. */
export type Step = { kind: 'block'; groupId: string; position: number } | { kind: 'section'; position: number }

function sectionAt(places: Places, groupId: string): number {
  const at = places.groups.findIndex((group) => group.id === groupId)
  if (at < 0) throw new Error('the places hold no section ' + groupId)
  return at
}

/** How many groups stand before the first section, the opening counting one where the report holds it. */
function openingOffset(places: Places): number {
  return places.groups[0]?.place === 'opening' ? 1 : 0
}

function blockAt(places: Places, blockId: string): { section: number; at: number } {
  for (const [section, group] of places.groups.entries()) {
    const at = group.ids.findIndex((id) => id === blockId)
    if (at >= 0) return { section, at }
  }
  throw new Error('the places hold no block ' + blockId)
}

/**
 * Where a block lands dropped on a place of a section: the place counts the blocks the section
 * holds with the block in it, before, between and after them, and the answer is the position a
 * move reads among the blocks the section holds without it. Null where the block would stand
 * where it stands.
 */
export function blockMove(places: Places, blockId: string, groupId: string, slot: number): BlockMove | null {
  const from = blockAt(places, blockId)
  const staying = places.groups[from.section].id === groupId
  const position = staying && slot > from.at ? slot - 1 : slot
  if (staying && position === from.at) return null
  return { groupId, position }
}

/**
 * Where a section lands dropped on a place of the document: the place counts the sections the
 * document holds with the section in it, and the answer is the position a change of a section
 * reads among the groups the document holds without it, the opening counting one of them. Null
 * where it would stand where it stands.
 */
export function sectionMove(places: Places, groupId: string, slot: number): number | null {
  const at = sectionAt(places, groupId)
  const offset = openingOffset(places)
  const position = slot > at - offset ? slot - 1 : slot
  return position === at - offset ? null : position + offset
}

/**
 * The move one place up or down of a block or a section: a block at the edge of its section
 * moves to the end of the section before it or the start of the section after it, and null where
 * the move leaves the document or would carry a section above the opening.
 */
export function stepped(places: Places, id: string, step: -1 | 1): Step | null {
  for (const [section, group] of places.groups.entries()) {
    const at = group.ids.findIndex((held) => held === id)
    if (at < 0) continue
    const inside = at + step
    if (inside >= 0 && inside < group.ids.length) return { kind: 'block', groupId: group.id, position: inside }
    const edge = step === -1 ? places.groups[section - 1] : places.groups[section + 1]
    if (edge === undefined) return null
    return { kind: 'block', groupId: edge.id, position: step === -1 ? edge.ids.length : 0 }
  }
  const at = sectionAt(places, id) + step
  if (at < openingOffset(places) || at >= places.groups.length) return null
  return { kind: 'section', position: at }
}

