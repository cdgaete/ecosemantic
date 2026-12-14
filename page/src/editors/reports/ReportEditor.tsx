import { useRef, useState, type ReactNode } from 'react'
import { useParams } from 'react-router-dom'
import { ApiError, api } from '@/api/client'
import { useDeletedReports, useReport, useReportWrite } from '@/api/queries'
import { useUndoOffer } from '@/api/undoOffers'
import type {
  HydratedReport,
  HydratedSection,
  NamedGroup,
  PlacedBlock,
  ReportBlock,
  ReportDocument,
  ReportWritten,
  SectionItem,
} from '@/api/types'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { BlockSettings } from '@/editors/reports/BlockSettings'
import { DeletedReport, ReportBody, type BodyEdit } from '@/editors/reports/blocks'
import { freshId, useBlockDraft } from '@/editors/reports/drafts'
import { KindPicker, type NewBlockKind } from '@/editors/reports/KindPicker'
import { BlockPlace, DragHandle, DraggingProvider, Outline } from '@/editors/reports/Outline'
import { NewProse, ProseEditor } from '@/editors/reports/ProseEditor'
import { ReportSettings } from '@/editors/reports/ReportSettings'
import { SectionSettings } from '@/editors/reports/SectionSettings'
import { SourcesPanel } from '@/editors/reports/SourcesPanel'
import { TemplateSettings } from '@/editors/reports/TemplateSettings'
import { RemovedNotice } from '@/editors/reports/StandingNotice'
import {
  EditingContext,
  ProseEditingContext,
  useEditing,
  type Editing,
  type ProseEditing,
  type ProseTarget,
  type Selection,
} from '@/editors/reports/selection'
import { CONTRIBUTION_LIMITS, KIND_NAMES } from '@/editors/reports/settings'
import { useUndo } from '@/editors/reports/undo'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { cn } from '@/lib/utils'
import { useIdentity } from '@/window/identity'
import { useMinWidth } from '@/window/useMinWidth'

const WIDE = 1024

const CONTROL = 'rounded-sm border px-1.5 py-0.5 text-xs disabled:opacity-50'

interface Placed {
  group: NamedGroup
  position: number
  block: ReportBlock
}

function placeOf(report: HydratedReport, blockId: string): Placed | null {
  for (const group of report.document.groups) {
    const position = group.blocks.findIndex((block) => block.id === blockId)
    if (position !== -1) return { group, position, block: group.blocks[position] }
  }
  return null
}

function newBlock(report: HydratedReport, kind: NewBlockKind): ReportBlock {
  const id = freshId('b')
  const first = report.sources[0]?.alias ?? ''
  const sources = first === '' ? [] : [first]
  if (kind === 'comparison_matrix') return { kind, id, title: '', show_as: 'table', width: 'full', aliases: sources, method_ids: [] }
  if (kind === 'contribution') {
    return { kind, id, title: '', show_as: 'chart', width: 'full', alias: first, method_id: '', by: 'process', ...CONTRIBUTION_LIMITS }
  }
  if (kind === 'portfolio_rollup') return { kind, id, title: '', show_as: 'chart', width: 'full', aliases: sources, method_id: '', by: 'stage' }
  if (kind === 'difference_attribution') return { kind, id, title: '', show_as: 'chart', width: 'full', base_alias: first, other_alias: '', method_id: '' }
  if (kind === 'sensitivity') return { kind, id, title: '', show_as: 'chart', width: 'full', alias: first, mode: 'monte_carlo', run_id: null }
  if (kind === 'narrative') return { kind, id, title: '', width: 'full', body: '', declared_ranks: [], declared_signs: [], pinned: {}, pinned_hashes: {} }
  if (kind === 'compliance_gate') return { kind, id, title: '', width: 'full', checks: [], required_metadata: {}, notices: [] }
  return { kind: 'source_table', id, title: '', width: 'full' }
}

function EditBar({ id, report }: { id: string; report: HydratedReport }) {
  const offer = useUndoOffer(id)
  const { selection, select } = useEditing()
  const sources = selection !== null && selection.kind === 'sources'
  const template = selection !== null && selection.kind === 'template'
  return (
    <div role="toolbar" aria-label="Edit view" className="flex flex-wrap items-center gap-2 border-b px-4 py-2 text-xs">
      <span className="font-semibold">{'Editing ' + report.document.title}</span>
      <button
        type="button"
        aria-pressed={sources}
        className={CONTROL + (sources ? ' bg-accent' : '')}
        onClick={() => select({ kind: 'sources' })}
      >
        {'Sources (' + report.sources.length + ')'}
      </button>
      <button
        type="button"
        aria-pressed={template}
        className={CONTROL + (template ? ' bg-accent' : '')}
        onClick={() => select({ kind: 'template' })}
      >
        Template
      </button>
      <span className="ml-auto flex items-center gap-2">
        <Button type="button" size="sm" variant="outline" disabled={offer === null} onClick={() => offer?.undo()}>
          Undo
        </Button>
        <AppLink to={paths.report(id)} className="rounded-sm border px-2 py-0.5 hover:underline">
          Done
        </AppLink>
      </span>
    </div>
  )
}

function Item({ report, section, item, drawn }: { report: HydratedReport; section: HydratedSection; item: SectionItem; drawn: ReactNode }) {
  const { selection, select } = useEditing()
  const { actor, unnamed } = useIdentity()
  const placed = useReportWrite<ReportWritten<PlacedBlock>>(report.document.id)
  const gone = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const undo = useUndo()
  const found = placeOf(report, item.id)
  const selected = selection !== null && selection.kind === 'block' && selection.blockId === item.id
  const duplicate = () => {
    if (found === null) return
    const copy = structuredClone(found.block)
    copy.id = freshId('b')
    placed.mutate(() =>
      api.addReportBlock(report.document.id, {
        actor,
        base: report.seq,
        group_id: found.group.id,
        block: copy,
        position: found.position + 1,
      }),
    )
  }
  const remove = () => {
    if (found === null) return
    const block = found.block
    const caption = item.caption !== '' ? item.caption : block.title !== '' ? block.title : block.id
    gone
      .mutateAsync(() => api.removeReportBlock(report.document.id, item.id, { actor, base: report.seq }))
      .then(
        (written) =>
          undo(
            report.document.id,
            { base: written.logged.seq, seq: written.logged.seq - 1 },
            'Removed ' + caption + ' from section ' + section.number,
          ),
        () => undefined,
      )
  }
  return (
    <div
      onClick={() => select({ kind: 'block', blockId: item.id })}
      className={cn(
        'flex flex-col gap-1 rounded-sm p-1',
        selected ? 'outline-2 outline-ring' : 'hover:outline-1 hover:outline-border',
      )}
    >
      {selected ? (
        <div className="flex flex-wrap items-center gap-1">
          <DragHandle blockId={item.id} />
          <button type="button" className={CONTROL} disabled={unnamed || placed.isPending} onClick={duplicate}>
            Duplicate
          </button>
          <button type="button" className={CONTROL} disabled={unnamed || gone.isPending} onClick={remove}>
            Remove
          </button>
        </div>
      ) : null}
      {drawn}
    </div>
  )
}

function Slot({ report, section, position }: { report: HydratedReport; section: HydratedSection; position: number }) {
  const { selection, select } = useEditing()
  const place = <BlockPlace groupId={section.id} slot={position} where="document" className="col-span-full" />
  if (selection !== null && selection.kind === 'new' && selection.groupId === section.id && selection.position === position) {
    if (selection.block.kind === 'narrative') {
      return (
        <>
          {place}
          <div className="col-span-full rounded-sm border border-dashed border-primary px-2 py-2">
            <NewProse report={report} groupId={section.id} position={position} block={selection.block} />
          </div>
        </>
      )
    }
    return (
      <>
        {place}
        <div className="col-span-full rounded-sm border border-dashed border-primary px-2 py-2 text-center text-xs text-muted-foreground">
          {'New ' + KIND_NAMES[selection.block.kind]}
        </div>
      </>
    )
  }
  return (
    <>
      {place}
      <div className="col-span-full flex justify-center py-0.5">
        <KindPicker onPick={(kind) => select({ kind: 'new', groupId: section.id, position, block: newBlock(report, kind) })} />
      </div>
    </>
  )
}

function EditedDocument({ report }: { report: HydratedReport }) {
  const { selection, select } = useEditing()
  const edit: BodyEdit = {
    title: (drawn) => (
      <div
        onClick={() => select({ kind: 'report' })}
        className={cn(
          'rounded-sm p-1',
          selection !== null && selection.kind === 'report' ? 'outline-2 outline-ring' : 'hover:outline-1 hover:outline-border',
        )}
      >
        {drawn}
      </div>
    ),
    heading: (section, drawn) => (
      <div
        onClick={() => select({ kind: 'section', groupId: section.id })}
        className={cn(
          'rounded-sm p-1',
          selection !== null && selection.kind === 'section' && selection.groupId === section.id
            ? 'outline-2 outline-ring'
            : 'hover:outline-1 hover:outline-border',
        )}
      >
        {drawn}
      </div>
    ),
    item: (section, item, drawn) => <Item key={item.id} report={report} section={section} item={item} drawn={drawn} />,
    slot: (section, position) => <Slot key={'slot-' + position} report={report} section={section} position={position} />,
    prose: (item, block) => {
      const found = placeOf(report, item.id)
      if (found === null || found.block.kind !== 'narrative') throw new Error('the report holds no narrative ' + item.id)
      return <ProseEditor report={report} block={block} written={found.block} />
    },
  }
  return <ReportBody report={report} edit={edit} />
}

function BlockPanel({ report, block }: { report: HydratedReport; block: ReportBlock }) {
  const { actor, unnamed } = useIdentity()
  const { select } = useEditing()
  const draft = useBlockDraft(report.document, report.seq, block, true)
  const write = useReportWrite<ReportWritten<PlacedBlock>>(report.document.id)
  const standing = draft.standing
  const group = standing.kind === 'removed' ? report.document.groups.find((one) => one.id === standing.groupId) : undefined
  const apply = (made: ReportBlock) =>
    write.mutate(() => api.replaceReportBlock(report.document.id, block.id, { actor, base: report.seq, block: made }))
  const place = (made: ReportBlock) => {
    if (standing.kind !== 'removed') return
    if (group === undefined) return
    const position = Math.min(standing.position, group.blocks.length)
    write.mutate(() =>
      api.addReportBlock(report.document.id, { actor, base: report.seq, group_id: group.id, block: made, position }),
    )
  }
  if (standing.kind === 'removed' && !draft.edited) {
    return <p className="text-xs text-muted-foreground">This block is not in the version on screen.</p>
  }
  return (
    <div className="flex min-w-0 flex-col gap-2">
      {standing.kind === 'removed' ? (
        <RemovedNotice place={group === undefined ? null : () => place(draft.draft)} discard={() => select(null)} />
      ) : null}
      <BlockSettings report={report} draft={draft} onApply={apply} />
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
      {unnamed ? <p className="text-xs text-muted-foreground">Add your name to the page to change a report.</p> : null}
    </div>
  )
}

function NewBlockPanel({ report, selection }: { report: HydratedReport; selection: Extract<Selection, { kind: 'new' }> }) {
  const { select } = useEditing()
  const { actor, unnamed } = useIdentity()
  const draft = useBlockDraft(report.document, report.seq, selection.block, false)
  const write = useReportWrite<ReportWritten<PlacedBlock>>(report.document.id)
  const apply = (made: ReportBlock) =>
    write.mutate(() => api.addReportBlock(report.document.id, { actor, base: report.seq, group_id: selection.groupId, block: made, position: selection.position }), {
      onSuccess: (answer) => select({ kind: 'block', blockId: answer.value.block.id }),
    })
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="text-xs text-muted-foreground">{'A block this section gains at place ' + (selection.position + 1) + '.'}</p>
      <BlockSettings report={report} draft={draft} onApply={apply} />
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
      {unnamed ? <p className="text-xs text-muted-foreground">Add your name to the page to change a report.</p> : null}
    </div>
  )
}

function Panel({ report }: { report: HydratedReport }) {
  const { selection } = useEditing()
  const last = useRef(new Map<string, ReportBlock>())
  for (const group of report.document.groups) for (const block of group.blocks) last.current.set(block.id, block)
  if (selection === null) return <p className="text-xs text-muted-foreground">Select a block, a section or the report to change it.</p>
  if (selection.kind === 'report') return <ReportSettings report={report} />
  if (selection.kind === 'sources') return <SourcesPanel report={report} />
  if (selection.kind === 'template') return <TemplateSettings report={report} />
  if (selection.kind === 'section') {
    const section = report.sections.find((one) => one.id === selection.groupId)
    if (section === undefined) return <p className="text-xs text-muted-foreground">This section is not in the version on screen.</p>
    return <SectionSettings report={report} section={section} />
  }
  if (selection.kind === 'block') {
    const found = placeOf(report, selection.blockId)
    const block = found === null ? last.current.get(selection.blockId) : found.block
    if (block === undefined) return <p className="text-xs text-muted-foreground">This block is not in the version on screen.</p>
    return <BlockPanel key={block.id} report={report} block={block} />
  }
  if (selection.kind !== 'new') return null
  if (selection.block.kind === 'narrative') return null
  return <NewBlockPanel key={selection.block.id} report={report} selection={selection} />
}

function Held({ id, report }: { id: string; report: HydratedReport }) {
  const [selection, setSelection] = useState<Selection | null>(null)
  const [target, setTarget] = useState<ProseTarget | null>(null)
  const wide = useMinWidth(WIDE)
  const editing: Editing = { report, selection, select: setSelection }
  const prose: ProseEditing = { target, hold: setTarget }
  const sheetOpen = selection !== null && !(selection.kind === 'new' && selection.block.kind === 'narrative')
  const panel = <Panel report={report} />
  return (
    <EditingContext.Provider value={editing}>
      <ProseEditingContext.Provider value={prose}>
        <DraggingProvider>
          <EditBar id={id} report={report} />
          {wide ? (
            <div className="grid min-h-0 grid-cols-[190px_minmax(0,1fr)_340px]">
              <Outline report={report} />
              <div className="min-w-0 border-x"><EditedDocument report={report} /></div>
              <aside aria-label="Settings panel" className="min-w-0 p-3">
                {panel}
              </aside>
            </div>
          ) : (
            <div className="flex min-h-0 flex-col">
              <Collapsible defaultOpen={false}>
                <CollapsibleTrigger className="m-3 rounded-sm border px-2 py-0.5 text-xs">Outline</CollapsibleTrigger>
                <CollapsibleContent>
                  <Outline report={report} />
                </CollapsibleContent>
              </Collapsible>
              <EditedDocument report={report} />
              <Sheet open={sheetOpen} onOpenChange={(open) => (open ? undefined : setSelection(null))}>
                <SheetContent side="right" className="w-[340px] sm:max-w-sm">
                  <SheetHeader>
                    <SheetTitle>Settings</SheetTitle>
                    <SheetDescription>The fields of the part of the report this selection names.</SheetDescription>
                  </SheetHeader>
                  <div className="px-4 pb-4">{panel}</div>
                </SheetContent>
              </Sheet>
            </div>
          )}
        </DraggingProvider>
      </ProseEditingContext.Provider>
    </EditingContext.Provider>
  )
}

/** A report edited where it stands: its bar, its outline, the document through the reading view's body, and the side panel. */
export function ReportEditor() {
  const { id = '' } = useParams()
  const read = useReport(id)
  const deleted = useDeletedReports()
  if (read.error) {
    const gone =
      read.error instanceof ApiError && read.error.status === 404 ? ((deleted.data?.value ?? []).find((one) => one.id === id) ?? null) : null
    return (
      <div className="flex flex-col gap-2 px-4 py-3">
        <h1 className="text-xl font-semibold">{gone === null ? id : gone.title}</h1>
        {gone === null ? <p className="text-destructive">{read.error.message}</p> : <DeletedReport report={gone} />}
      </div>
    )
  }
  const report = read.data?.value
  if (report === undefined) {
    return (
      <div className="px-4 py-3">
        <p className="text-muted-foreground">Loading…</p>
      </div>
    )
  }
  return <Held id={id} report={report} />
}
