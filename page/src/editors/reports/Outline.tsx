import { createContext, useContext, useState, type ReactNode } from 'react'
import { api } from '@/api/client'
import { useReportWrite } from '@/api/queries'
import type { HydratedReport, HydratedSection, ReportDocument, ReportWords, ReportWritten, SectionItem } from '@/api/types'
import { freshId } from '@/editors/reports/drafts'
import { blockMove, placesOf, sectionMove, stepped } from '@/editors/reports/moves'
import { startDrag, type Dragged } from '@/editors/reports/outlineDrag'
import { DropPlace, OutlineHandle } from '@/editors/reports/outlineHandle'
import { useStepFocus } from '@/editors/reports/outlineFocus'
import { sectionName } from '@/editors/reports/sections'
import { useEditing } from '@/editors/reports/selection'
import { openingGroup, openingRefusal } from '@/editors/reports/settings'
import { useIdentity } from '@/window/identity'

const CONTROL = 'rounded-sm border px-1.5 py-0.5 text-xs disabled:opacity-50'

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

function useReportMoves(report: HydratedReport): {
  moveBlock: (blockId: string, groupId: string, slot: number) => void
  moveSection: (groupId: string, slot: number) => void
  step: (id: string, by: -1 | 1) => void
  refusal: string | null
} {
  const { actor } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const document = report.document
  const places = placesOf(document)
  const base = report.seq
  const moveBlock = (blockId: string, groupId: string, slot: number): void => {
    const move = blockMove(places, blockId, groupId, slot)
    if (move === null) return
    write.mutate(() => api.moveReportBlock(document.id, blockId, { actor, base, group_id: move.groupId, position: move.position }))
  }
  const moveSection = (groupId: string, slot: number): void => {
    const position = sectionMove(places, groupId, slot)
    if (position === null) return
    write.mutate(() => api.changeReportGroup(document.id, groupId, { actor, base, position }))
  }
  const step = (id: string, by: -1 | 1): void => {
    const move = stepped(places, id, by)
    if (move === null) return
    const position = move.position
    if (move.kind === 'block') write.mutate(() => api.moveReportBlock(document.id, id, { actor, base, group_id: move.groupId, position }))
    else write.mutate(() => api.changeReportGroup(document.id, id, { actor, base, position }))
  }
  return { moveBlock, moveSection, step, refusal: write.error === null ? null : write.error.message }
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
  dragged?: Dragged
  selected: boolean
  onSelect: () => void
  onStep?: (by: -1 | 1) => void
}) {
  const { hold } = useDragging()
  return (
    <OutlineHandle
      className="w-full"
      dragged={dragged}
      selected={selected}
      onSelect={onSelect}
      onStep={onStep}
      onDragStart={(event, dragged) => startDrag(event, dragged, hold)}
      onDragEnd={() => hold(null)}
    >
      <span className="truncate">{label}</span>
    </OutlineHandle>
  )
}

function itemLabel(item: SectionItem, words: ReportWords): ReactNode {
  if (item.label === null || item.number === null) return item.caption
  return (
    <>
      {item.label === 'figure' ? words.figure : words.table} {item.number} {item.caption}
    </>
  )
}

function ItemRows({
  report,
  group,
  onStep,
}: {
  report: HydratedReport
  group: HydratedSection
  onStep: (id: string, by: -1 | 1) => void
}) {
  const { selection, select } = useEditing()
  return (
    <ol className="flex flex-col gap-1 pl-3">
      {group.items.map((item, position) => (
        <li key={item.id} className="flex flex-col gap-1">
          <BlockPlace groupId={group.id} slot={position} where="outline" />
          <Row
            label={itemLabel(item, report.words)}
            dragged={{ kind: 'block', blockId: item.id }}
            selected={selection !== null && selection.kind === 'block' && selection.blockId === item.id}
            onSelect={() => select({ kind: 'block', blockId: item.id })}
            onStep={(by) => onStep(item.id, by)}
          />
        </li>
      ))}
      <li>
        <BlockPlace groupId={group.id} slot={group.items.length} where="outline" />
      </li>
    </ol>
  )
}

/**
 * The opening in the contents rail: a row that selects it and the rows of its blocks, which move
 * into and out of it as the blocks of a section do. It stands first and moves nowhere.
 */
function OpeningRows({
  report,
  opening,
  onStep,
}: {
  report: HydratedReport
  opening: HydratedSection
  onStep: (id: string, by: -1 | 1) => void
}) {
  const { selection, select } = useEditing()
  return (
    <li className="flex flex-col gap-1">
      <Row
        label={sectionName(opening)}
        selected={selection !== null && selection.kind === 'section' && selection.groupId === opening.id}
        onSelect={() => select({ kind: 'section', groupId: opening.id })}
      />
      <ItemRows report={report} group={opening} onStep={onStep} />
    </li>
  )
}

/** The opening a report gains while it holds none, and where it cannot, the reason why. */
export function AddOpening({ report }: { report: HydratedReport }) {
  const { select } = useEditing()
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const refusal = openingRefusal(report)
  const add = () => {
    const group = openingGroup(report)
    write.mutate(() => api.addReportGroup(report.document.id, { actor, base: report.seq, group }), {
      onSuccess: () => select({ kind: 'section', groupId: group.id }),
    })
  }
  return (
    <div className="flex flex-wrap items-center gap-2 py-1">
      <button type="button" className={CONTROL} disabled={unnamed || refusal !== null || write.isPending} onClick={add}>
        Add an opening
      </button>
      {refusal === null ? null : <p className="text-xs text-muted-foreground">{refusal}</p>}
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
    </div>
  )
}

/**
 * The contents rail of the edit view: the opening first where the report holds one, then each
 * section and each of its items as a row that selects, drags and steps, a place a drag lands on
 * between them, and *+ add a section* at the foot.
 */
export function Outline({ report }: { report: HydratedReport }) {
  const { selection, select } = useEditing()
  const { step, refusal } = useDragging()
  const places = placesOf(report.document)
  const focusAfter = useStepFocus(report.document)
  const stepRow = (id: string, by: -1 | 1): void => {
    if (stepped(places, id, by) === null) return
    focusAfter(id, 'handle')
    step(id, by)
  }
  return (
    <nav aria-label="Outline" className="flex flex-col gap-1 py-3 pr-2 pl-4 text-xs">
      <p className="font-semibold">Outline</p>
      {report.opening === null ? <AddOpening report={report} /> : null}
      <ol className="flex flex-col gap-1">
        {report.opening === null ? null : <OpeningRows report={report} opening={report.opening} onStep={stepRow} />}
        {report.sections.map((section, at) => (
          <li key={section.id} className="flex flex-col gap-1">
            <SectionPlace slot={at} />
            <Row
              label={sectionName(section)}
              dragged={{ kind: 'section', groupId: section.id }}
              selected={selection !== null && selection.kind === 'section' && selection.groupId === section.id}
              onSelect={() => select({ kind: 'section', groupId: section.id })}
              onStep={(by) => stepRow(section.id, by)}
            />
            <ItemRows report={report} group={section} onStep={stepRow} />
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
          group: { id: groupId, title: 'New section', description: '', place: 'section', blocks: [] },
          position: report.document.groups.length,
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

