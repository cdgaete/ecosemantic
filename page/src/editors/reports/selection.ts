import { createContext, useContext } from 'react'
import type { CitedFigure, HydratedReport, ReportBlock } from '@/api/types'

/**
 * What the side panel holds of the report on screen: the report itself, one of its sections, one of
 * its blocks, a block the person is placing where "+" was pressed, the report's sources, or its
 * look and cover.
 */
export type Selection =
  | { kind: 'report' }
  | { kind: 'section'; groupId: string }
  | { kind: 'block'; blockId: string }
  | { kind: 'new'; groupId: string; position: number; block: ReportBlock }
  | { kind: 'sources' }
  | { kind: 'look' }

/** The report the edit view draws and what of it the side panel holds. */
export interface Editing {
  report: HydratedReport
  selection: Selection | null
  select: (selection: Selection | null) => void
}

export const EditingContext = createContext<Editing | null>(null)

/** What the edit view holds of the report it draws, read by every control that selects an item. */
export function useEditing(): Editing {
  const editing = useContext(EditingContext)
  if (editing === null) throw new Error('a selection is read inside the report editor')
  return editing
}

/** What a narrative's body takes while a person edits it: one figure of the report, inserted where its caret stands. */
export interface ProseTarget {
  insert: (figure: CitedFigure) => void
}

/** The body of the report the edit view is typing into, and the hold a body takes and gives back. */
export interface ProseEditing {
  target: ProseTarget | null
  hold: (target: ProseTarget | null) => void
}

export const ProseEditingContext = createContext<ProseEditing | null>(null)

/** The narrative body a figure picked anywhere in the edit view lands in, and none while no body is edited. */
export function useProseTarget(): ProseTarget | null {
  return useContext(ProseEditingContext)?.target ?? null
}

/** The hold of the body a narrative is typed into, which only the body itself takes and gives back. */
export function useProseEditing(): ProseEditing {
  const editing = useContext(ProseEditingContext)
  if (editing === null) throw new Error('a narrative is typed inside the report editor')
  return editing
}
