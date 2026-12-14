import { createContext, useContext, useState, type DragEvent, type ReactNode } from 'react'
import { api } from '@/api/client'
import { useReportWrite } from '@/api/queries'
import type { HydratedReport, ReportDocument, ReportWritten, SectionItem } from '@/api/types'
import { freshId } from '@/editors/reports/drafts'
import { blockMove, sectionMove, stepped } from '@/editors/reports/moves'
import { useEditing } from '@/editors/reports/selection'
import { cn } from '@/lib/utils'
import { useIdentity } from '@/window/identity'

const CONTROL = 'rounded-sm border px-1.5 py-0.5 text-xs disabled:opacity-50'

type Dragged = { kind: 'block'; blockId: string } | { kind: 'section'; groupId: string }

interface Dragging {
  held: Dragged | null
  hold: (dragged: Dragged | null) => void
  moveBlock: (blockId: string, groupId: string, slot: number) => void
  moveSection: (groupId: string, slot: number) => void
  step: (id: string, by: -1 | 1) => void
  refusal: string | null
}

const DraggingContext = createContext<Dragging | null>(null)

function useDragging(): Dragging {
  const dragging = useContext(DraggingContext)
  if (dragging === null) throw new Error('a drag is read inside the report editor')
  return dragging
}

/**
 * Holds the block or the section a drag of the edit view carries until it is dropped or let go, and
 * the writes a drag or a step of a row sends. It stands inside the editing context of the report.
 */
export function DraggingProvider({ children }: { children: ReactNode }) {
  const { report } = useEditing()
  const [held, setHeld] = useState<Dragged | null>(null)
  const moves = useReportMoves(report)
  return <DraggingContext.Provider value={{ held, hold: setHeld, ...moves }}>{children}</DraggingContext.Provider>
}

function startDrag(event: DragEvent<HTMLElement>, dragged: Dragged, hold: Dragging['hold']): void {
  event.dataTransfer.setData('text/plain', dragged.kind === 'block' ? dragged.blockId : dragged.groupId)
  event.dataTransfer.effectAllowed = 'move'
  hold(dragged)
}

function useReportMoves(report: HydratedReport): {
  moveBlock: (blockId: string, groupId: string, slot: number) => void
  moveSection: (groupId: string, slot: number) => void
  step: (id: string, by: -1 | 1) => void
  refusal: string | null
} {
  const { actor } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const document = report.document
  const base = report.seq
  const moveBlock = (blockId: string, groupId: string, slot: number): void => {
    const move = blockMove(document, blockId, groupId, slot)
    if (move === null) return
    write.mutate(() => api.moveReportBlock(document.id, blockId, { actor, base, group_id: move.groupId, position: move.position }))
  }
  const moveSection = (groupId: string, slot: number): void => {
    const position = sectionMove(document, groupId, slot)
    if (position === null) return
    write.mutate(() => api.changeReportGroup(document.id, groupId, { actor, base, position }))
  }
  const step = (id: string, by: -1 | 1): void => {
    const move = stepped(document, id, by)
    if (move === null) return
    const position = move.position
    if (move.kind === 'block') write.mutate(() => api.moveReportBlock(document.id, id, { actor, base, group_id: move.groupId, position }))
    else write.mutate(() => api.changeReportGroup(document.id, id, { actor, base, position }))
  }
  return { moveBlock, moveSection, step, refusal: write.error === null ? null : write.error.message }
}

function DropPlace({ place, className, onDrop }: { place: string; className?: string; onDrop: () => void }) {
  return (
    <div
      data-place={place}
      aria-hidden="true"
      className={cn('my-0.5 h-1 w-full rounded-sm bg-primary/30', className)}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault()
        onDrop()
      }}
    />
  )
}

/**
 * The place of a section a block lands on, drawn while a block of the outline or of the document
 * is being dragged, and the move it writes or none where the block would stand where it stands.
 */
export function BlockPlace({
  groupId,
  slot,
  where,
  className,
}: {
  groupId: string
  slot: number
  where: 'outline' | 'document'
  className?: string
}) {
  const { held, moveBlock } = useDragging()
  if (held === null || held.kind !== 'block') return null
  return <DropPlace place={where + ':' + groupId + ':' + slot} className={className} onDrop={() => moveBlock(held.blockId, groupId, slot)} />
}

/** The place of the document a section lands on, drawn while a section is being dragged. */
export function SectionPlace({ slot }: { slot: number }) {
  const { held, moveSection } = useDragging()
  if (held === null || held.kind !== 'section') return null
  return <DropPlace place={'section:' + slot} onDrop={() => moveSection(held.groupId, slot)} />
}

/** The handle the edit view drags a selected block of the document by, onto a place between items. */
export function DragHandle({ blockId }: { blockId: string }) {
  const { hold } = useDragging()
  return (
    <span
      draggable
      title="Drag"
      onDragStart={(event) => startDrag(event, { kind: 'block', blockId }, hold)}
      onDragEnd={() => hold(null)}
      className={CONTROL + ' cursor-grab text-muted-foreground'}
    >
      Drag
    </span>
  )
}

function Row({
  label,
  dragged,
  selected,
  onSelect,
  onStep,
}: {
  label: ReactNode
  dragged: Dragged
  selected: boolean
  onSelect: () => void
  onStep: (by: -1 | 1) => void
}) {
  const { hold } = useDragging()
  return (
    <button
      type="button"
      draggable
      onClick={onSelect}
      onDragStart={(event) => startDrag(event, dragged, hold)}
      onDragEnd={() => hold(null)}
      onKeyDown={(event) => {
        if (!event.altKey) return
        if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
        event.preventDefault()
        onStep(event.key === 'ArrowUp' ? -1 : 1)
      }}
      className={cn(
        'flex w-full items-center gap-1 rounded-sm px-1 py-0.5 text-left',
        selected ? 'outline-2 outline-ring' : 'hover:outline-1 hover:outline-border',
      )}
    >
      <span aria-hidden="true" title="Drag" className="cursor-grab text-muted-foreground">
        {'\u283f'}
      </span>
      <span className="truncate">{label}</span>
    </button>
  )
}

function itemLabel(item: SectionItem): ReactNode {
  if (item.label === null) return item.caption
  return (
    <>
      {item.label === 'figure' ? 'Figure' : 'Table'} {item.number} {item.caption}
    </>
  )
}

/**
 * The contents rail of the edit view: each section and each of its items as a row that selects,
 * drags and steps, a place a drag lands on between them, and *+ add a section* at the foot.
 */
export function Outline({ report }: { report: HydratedReport }) {
  const { selection, select } = useEditing()
  const { step, refusal } = useDragging()
  return (
    <nav aria-label="Outline" className="flex flex-col gap-1 py-3 pr-2 pl-4 text-xs">
      <p className="font-semibold">Outline</p>
      <ol className="flex flex-col gap-1">
        {report.sections.map((section, at) => (
          <li key={section.id} className="flex flex-col gap-1">
            <SectionPlace slot={at} />
            <Row
              label={section.number + ' ' + section.title}
              dragged={{ kind: 'section', groupId: section.id }}
              selected={selection !== null && selection.kind === 'section' && selection.groupId === section.id}
              onSelect={() => select({ kind: 'section', groupId: section.id })}
              onStep={(by) => step(section.id, by)}
            />
            <ol className="flex flex-col gap-1 pl-3">
              {section.items.map((item, position) => (
                <li key={item.id} className="flex flex-col gap-1">
                  <BlockPlace groupId={section.id} slot={position} where="outline" />
                  <Row
                    label={itemLabel(item)}
                    dragged={{ kind: 'block', blockId: item.id }}
                    selected={selection !== null && selection.kind === 'block' && selection.blockId === item.id}
                    onSelect={() => select({ kind: 'block', blockId: item.id })}
                    onStep={(by) => step(item.id, by)}
                  />
                </li>
              ))}
              <li>
                <BlockPlace groupId={section.id} slot={section.items.length} where="outline" />
              </li>
            </ol>
          </li>
        ))}
        <li>
          <SectionPlace slot={report.sections.length} />
        </li>
      </ol>
      <AddSection report={report} />
      {refusal === null ? null : <p className="text-destructive">{refusal}</p>}
    </nav>
  )
}

/** The section a person adds at the foot of the document, as the next write of the report. */
export function AddSection({ report }: { report: HydratedReport }) {
  const { select } = useEditing()
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const add = () => {
    const groupId = freshId('g')
    write.mutate(
      () =>
        api.addReportGroup(report.document.id, {
          actor,
          base: report.seq,
          group: { id: groupId, title: 'New section', description: '', blocks: [] },
        }),
      { onSuccess: () => select({ kind: 'section', groupId }) },
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-2 py-1">
      <button type="button" className={CONTROL} disabled={unnamed || write.isPending} onClick={add}>
        + add a section
      </button>
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
    </div>
  )
}

