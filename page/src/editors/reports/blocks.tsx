import { Fragment, type ReactNode } from 'react'
import { useRestoreReport } from '@/api/queries'
import type {
  CitedFigure,
  FigureRun,
  GateOutcome,
  HydratedBlock,
  HydratedGate,
  HydratedNarrative,
  HydratedReport,
  HydratedSection,
  HydratedTable,
  LeadRun,
  ListedSource,
  ReportSummary,
  ReportWords,
  SectionItem,
  TableLayout,
} from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { formatAgo, said } from '@/lib/format'
import { useIdentity } from '@/window/identity'
import { Headline, Opening, ProductImage } from './Opening'
import { captionsOf, itemSpan, namesItself, sectionName } from './sections'
import { useProseTarget } from './selection'
import { Chart } from './Charts'
import { StageGraph } from './StageGraph'

type Tone = 'success' | 'warning' | 'destructive' | 'outline'

const OUTCOME_TONE: Record<GateOutcome, Tone> = { pass: 'success', warn: 'warning', fail: 'destructive' }

const FOLDED_FEW = '@2xl:hidden'
const LAID_FEW = 'hidden @2xl:block'

interface DrawnColumn {
  key: string
  header: string
  unit: string | null
  title: string | undefined
  numeric: boolean
  separate: boolean
}

interface DrawnCell {
  key: string
  printed: string
  number: boolean
  term: string | null
}

interface DrawnRow {
  key: string
  header: string
  unit: string | null
  title: string | undefined
  cells: DrawnCell[]
  separate: boolean
}

interface DrawnTable {
  columns: DrawnColumn[]
  rows: DrawnRow[]
}

function numericColumn(cells: DrawnCell[]): boolean {
  const printed = cells.filter((cell) => cell.printed !== '')
  return printed.length > 0 && printed.every((cell) => cell.number)
}

/** The table as it is drawn: a transposed comparison turns an indicator into a row and a source into a column, and every other table stands as the answer lays it. */
function drawnTable(table: HydratedTable, layout: TableLayout): DrawnTable {
  const matrix = table.kind === 'stage_matrix'
  const kept = table.columns
    .map((column, at) => ({ column, at }))
    .filter(({ column }) => !table.unprinted.includes(column.key) && !(matrix && column.key === 'unit'))
  if (!layout.transposed) {
    const rows = table.rows.map((row) => ({
      key: row.key,
      header: row.label,
      unit: matrix ? row.unit : null,
      title: undefined,
      separate: row.separate,
      cells: kept.map(({ column, at }) => ({
        key: column.key,
        printed: row.printed[at],
        number: typeof row.cells[at] === 'number',
        term: row.terms[at] ?? null,
      })),
    }))
    return {
      columns: kept.map(({ column }, at) => ({
        key: column.key,
        header: column.short_label,
        unit: column.unit,
        title: column.label,
        numeric: matrix ? true : numericColumn(rows.map((row) => row.cells[at])),
        separate: column.separate,
      })),
      rows,
    }
  }
  const rows = kept.map(({ column, at }) => ({
    key: column.key,
    header: column.short_label,
    unit: column.unit,
    title: column.label,
    separate: false,
    cells: table.rows.map((row) => ({
      key: row.key,
      printed: row.printed[at],
      number: typeof row.cells[at] === 'number',
      term: row.terms[at] ?? null,
    })),
  }))
  return {
    columns: table.rows.map((row, at) => ({
      key: row.key,
      header: row.label,
      unit: null,
      title: undefined,
      numeric: numericColumn(rows.map((drawnRow) => drawnRow.cells[at])),
      separate: false,
    })),
    rows,
  }
}

function Row({ row, columns, separateTop }: { row: DrawnRow; columns: DrawnColumn[]; separateTop: boolean }) {
  return (
    <div className={'flex flex-col gap-0.5 border-b pb-1' + (separateTop ? ' border-t-2 pt-1' : '')}>
      <p className="text-xs font-medium">{row.header}</p>
      {row.unit === null ? null : <p className="text-[11px] text-muted-foreground">{row.unit}</p>}
      <ul className="flex flex-col gap-0.5 text-[11px] text-muted-foreground">
        {columns.map((column, at) =>
          row.cells[at].printed === '' ? null : (
            <li key={column.key}>
              {column.header}: <span className={(row.cells[at].key === 'spread' ? 'whitespace-nowrap ' : '') + 'tabular-nums'}>{row.cells[at].printed}</span>
            </li>
          ),
        )}
      </ul>
    </div>
  )
}

function Cell({ cell, numeric, figures, separateColumn }: { cell: DrawnCell; numeric: boolean; figures: CitedFigure[]; separateColumn: boolean }) {
  const target = useProseTarget()
  const className = (cell.number || cell.key === 'spread' ? 'whitespace-nowrap ' : '') + 'px-1.5 py-1 ' + (numeric ? 'text-right tabular-nums' : 'text-left break-words') + (separateColumn ? ' border-l-2' : '')
  if (target === null || cell.term === null) return <td className={className}>{cell.printed}</td>
  const figure = figures.find((one) => one.key === cell.term)
  if (figure === undefined) throw new Error('the report holds no figure ' + cell.term)
  return (
    <td className={className}>
      <button
        type="button"
        title={figure.label}
        className="rounded-sm px-0.5 hover:bg-accent hover:underline"
        onMouseDown={(event) => event.preventDefault()}
        onClick={(event) => {
          event.stopPropagation()
          target.insert(figure)
        }}
      >
        {cell.printed}
      </button>
    </td>
  )
}

function Table({ table, figures, layout }: { table: HydratedTable; figures: CitedFigure[]; layout: TableLayout | null }) {
  if (layout === null) throw new Error('the table ' + table.id + ' holds no layout')
  const shown = drawnTable(table, layout)
  const matrix = table.kind === 'stage_matrix'
  const wide = layout.wide
  const leading = table.kind !== 'source_table'
  const folds = leading && !matrix && !wide && shown.columns.length >= 4
  const fixed = wide && !matrix
  const separateColumn = shown.columns.findIndex((column) => column.separate)
  const width = (leading ? 12 : 0) + 7 * shown.columns.length
  return (
    <>
      {folds ? (
        <div className={FOLDED_FEW + ' flex flex-col gap-2'}>
          {shown.rows.map((row, at) => (
            <Row key={row.key} row={row} columns={shown.columns} separateTop={row.separate && (at === 0 || !shown.rows[at - 1].separate)} />
          ))}
        </div>
      ) : null}
      <div className={folds ? LAID_FEW + ' w-full overflow-x-auto' : 'w-full overflow-x-auto'}>
        <table className={(fixed ? 'table-fixed min-w-full' : 'w-full') + ' text-xs'} style={fixed ? { width: width + 'rem' } : undefined}>
          <thead>
            <tr>
              {leading ? (
                <td className={matrix ? 'sticky left-0 z-10 bg-background' : wide ? 'w-[12rem]' : undefined} />
              ) : null}
              {shown.columns.map((column, at) => (
                <th
                  key={column.key}
                  scope="col"
                  title={column.title}
                  className={
                    (matrix
                      ? 'whitespace-normal px-1.5 py-1 align-bottom font-semibold '
                      : (table.kind === 'parameter_table' && column.key === 'spread' ? 'break-words whitespace-nowrap ' : 'break-words ') +
                        'px-1.5 py-1 align-bottom font-semibold ') +
                    (column.numeric ? 'text-right' : 'text-left') +
                    (fixed ? ' w-[7rem]' : '') +
                    (at === separateColumn ? ' border-l-2' : '')
                  }
                >
                  {column.header}
                  {column.unit === null ? null : <span className="block font-normal text-muted-foreground">{column.unit}</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.rows.map((row, at) => (
              <tr key={row.key} className={row.separate && (at === 0 || !shown.rows[at - 1].separate) ? 'border-t-2' : 'border-t'}>
                {leading ? (
                  <th
                    scope="row"
                    title={row.title}
                    className={
                      matrix
                        ? 'sticky left-0 z-10 min-w-[7rem] break-words bg-background px-1.5 py-1 text-left font-normal'
                        : 'break-words px-1.5 py-1 text-left font-normal' + (wide ? ' w-[12rem]' : '')
                    }
                  >
                    {row.header}
                    {row.unit === null ? null : <span className="block text-[11px] font-normal text-muted-foreground">{row.unit}</span>}
                  </th>
                ) : null}
                {row.cells.map((cell, at) => (
                  <Cell key={cell.key} cell={cell} numeric={shown.columns[at].numeric} figures={figures} separateColumn={at === separateColumn} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Lead({ runs }: { runs: LeadRun[] }) {
  if (runs.length === 0) return null
  return (
    <p className="text-sm">
      {runs.map((run, at) =>
        run.style === 'strong' ? (
          <strong key={at}>{run.text}</strong>
        ) : run.style === 'code' ? (
          <code key={at} className="font-mono">
            {run.text}
          </code>
        ) : (
          <span key={at}>{run.text}</span>
        ),
      )}
    </p>
  )
}

function Listed({ sources }: { sources: ListedSource[] }) {
  if (sources.length === 0) return null
  return (
    <div className="flex flex-col gap-2 text-xs">
      {sources.map((source) => (
        <div key={source.number} className="flex flex-col gap-1">
          <p className="font-semibold">
            {source.number} {source.label}
          </p>
          <div className="grid grid-cols-[minmax(0,12rem)_minmax(0,1fr)] gap-x-4 gap-y-0.5">
            {source.fields.map((field) => (
              <Fragment key={field.key}>
                <span className="text-muted-foreground">{field.key}</span>
                <span>{field.value}</span>
              </Fragment>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function Gate({ gate }: { gate: HydratedGate }) {
  return (
    <div className="flex flex-col gap-1.5 text-xs">
      <p>
        <Badge variant={gate.passed ? 'success' : 'destructive'}>{gate.passed ? 'the gate passes' : 'the gate fails'}</Badge>
      </p>
      <ul className="flex flex-col gap-1">
        {gate.findings.map((finding) => (
          <li key={finding.check} className="flex flex-wrap items-baseline gap-2">
            <Badge variant={OUTCOME_TONE[finding.outcome]}>{finding.check_label}</Badge>
            <span className="break-words">{finding.detail}</span>
          </li>
        ))}
      </ul>
      {gate.notices.length === 0 ? null : (
        <ul className="list-disc pl-4 text-muted-foreground">
          {gate.notices.map((notice) => (
            <li key={notice}>{notice}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function citeLines(cite: CitedFigure, captions: Record<string, string>): string[] {
  const lines: string[] = []
  if (cite.block_id !== null) {
    const caption = captions[cite.block_id]
    if (caption === undefined) throw new Error('the report numbers no block ' + cite.block_id)
    lines.push('block ' + caption)
  }
  if (cite.alias !== null && cite.short_hash !== null) lines.push('source ' + cite.alias + ' at ' + cite.short_hash)
  return lines
}

function Cited({ run, captions }: { run: FigureRun; captions: Record<string, string> }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0} className="cursor-help border-b border-dotted border-accent">
          {run.text}
        </span>
      </TooltipTrigger>
      <TooltipContent className="flex max-w-xs flex-col gap-1">
        <span>{run.derivation}</span>
        {run.cites.map((cite) =>
          citeLines(cite, captions).map((line) => (
            <span key={cite.key + line} className="block text-[11px] opacity-80">
              {line}
            </span>
          )),
        )}
      </TooltipContent>
    </Tooltip>
  )
}

/** The engine's own lines for a block, folded under a disclosure the reader opens, and drawn open where the report is edited. */
function Engine({ editing, children }: { editing: boolean; children: ReactNode }) {
  if (editing) return <div className="flex flex-col gap-1 text-xs text-muted-foreground">{children}</div>
  return (
    <Collapsible defaultOpen={false} className="flex flex-col gap-1">
      <CollapsibleTrigger className="self-start rounded-sm border px-2 py-0.5 text-xs">Details</CollapsibleTrigger>
      <CollapsibleContent className="flex flex-col gap-1 text-xs text-muted-foreground">{children}</CollapsibleContent>
    </Collapsible>
  )
}

function Prose({
  item,
  block,
  captions,
  editing,
}: {
  item: SectionItem
  block: HydratedNarrative
  captions: Record<string, string>
  editing: boolean
}) {
  if (block.runs === null) {
    if (block.prompt !== '') {
      return item.gap === null ? null : <p className="text-xs text-muted-foreground">{item.gap}</p>
    }
    const open = block.check.open_points
    return (
      <div className="flex flex-col gap-1">
        {item.gap === null ? null : <p className="text-xs text-muted-foreground">{item.gap}</p>}
        <Engine editing={editing}>
          {block.check.missing.length === 0 ? null : (
            <ul className="list-disc pl-4">
              {block.check.missing.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          )}
          <p>{'The prose cites a figure that does not resolve, and it leaves ' + said(open.length, 'point', 'points') + ' open.'}</p>
          {open.length === 0 ? null : (
            <ul className="list-disc pl-4">
              {open.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
          )}
        </Engine>
      </div>
    )
  }
  return (
    <p className="whitespace-pre-wrap break-words text-sm">
      {block.runs.map((run, at) =>
        run.kind === 'text' ? <span key={at}>{run.text}</span> : <Cited key={at} run={run} captions={captions} />,
      )}
    </p>
  )
}

function Caption({ item, words, aside }: { item: SectionItem; words: ReportWords; aside?: ReactNode }) {
  const label = item.label === null || item.number === null ? null : item.label === 'figure' ? words.figure : words.table
  const caption =
    item.caption === '' ? null : label === null ? (
      <p className="text-xs text-muted-foreground">{item.caption}</p>
    ) : (
      <p className="text-xs text-muted-foreground">
        <span className="font-semibold text-foreground">
          {label} {item.number}
        </span>{' '}
        {item.caption}
      </p>
    )
  if (caption === null && aside === undefined) return null
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
      {caption}
      {aside}
    </div>
  )
}

/** One block of the report as the page draws it: its number and caption, its chart, its table, its prose or its gate, the reader's line where the server answered it no figure, the engine's own lines behind a disclosure, and its footnote. */
export function ReportItem({
  item,
  block,
  reportId,
  opening,
  captions,
  figures,
  words,
  prose,
  controls,
  editing,
}: {
  item: SectionItem
  block: HydratedBlock
  reportId: string
  opening: boolean
  captions: Record<string, string>
  figures: CitedFigure[]
  words: ReportWords
  prose?: ReactNode
  controls?: ReactNode
  editing: boolean
}) {
  const sourceTable = block.form === 'table' && block.kind === 'source_table'
  const charts = block.form === 'table' ? block.drawn : []
  const captioned = !opening || !namesItself(block)
  if (block.form === 'image' && block.awaiting) return null
  const gap = item.gap === null ? null : <p className="text-xs text-muted-foreground">{item.gap}</p>
  const engine =
    block.form === 'table' || block.form === 'headline' || block.form === 'graph' ? (
      block.reason === null || block.reason === '' ? null : (
        <Engine editing={editing}>
          <p>{block.reason}</p>
        </Engine>
      )
    ) : null
  const caption =
    block.form === 'graph' ? (
      <Caption item={item} words={words} aside={<p className="text-xs text-muted-foreground">{block.counts}</p>} />
    ) : (
      <Caption item={item} words={words} />
    )
  return (
    <div data-block={item.id} className="flex flex-col gap-1.5">
      {sourceTable || !captioned ? null : caption}
      {controls === undefined ? null : <div className="flex flex-wrap items-center gap-1">{controls}</div>}
      {block.form === 'gate' ? (
        <Gate gate={block} />
      ) : block.form === 'prose' ? (
        (prose ?? <Prose item={item} block={block} captions={captions} editing={editing} />)
      ) : block.form === 'headline' ? (
        <div className="flex flex-col gap-1">
          {block.value === null ? null : <Headline block={block} />}
          {gap}
          {engine}
        </div>
      ) : block.form === 'image' ? (
        <ProductImage reportId={reportId} block={block} />
      ) : block.form === 'graph' ? (
        <div className="flex flex-col gap-1">
          {block.graph === null ? null : (
            <StageGraph block={block} words={words} name={block.title === '' ? item.caption : block.title} />
          )}
          {gap}
          {engine}
        </div>
      ) : charts.length === 0 && !item.table ? (
        <div className="flex flex-col gap-1">
          {gap}
          {engine}
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          {charts.map((chart, at) => (
            <Chart key={at} chart={chart} words={words} />
          ))}
          {item.table ? (
            block.kind === 'source_table' ? (
              <>
                <Lead runs={block.lead} />
                <Table table={block} figures={figures} layout={item.layout} />
                <Listed sources={block.listed} />
              </>
            ) : (
              <Table table={block} figures={figures} layout={item.layout} />
            )
          ) : null}
          {item.gap === null ? null : <p className="text-xs text-muted-foreground">{item.gap}</p>}
          {block.missing.length === 0 ? null : <p className="text-xs text-warning">{block.missing.join('; ')}</p>}
          {block.reason === null || block.reason === '' ? null : (
            <Engine editing={editing}>
              <p>{block.reason}</p>
            </Engine>
          )}
        </div>
      )}
      {sourceTable && captioned ? <Caption item={item} words={words} /> : null}
      {item.footnote === null || !captioned ? null : <p className="text-[11px] text-muted-foreground">{item.footnote}</p>}
      {block.form === 'table'
        ? block.notes.map((note) => (
            <p key={note} className="text-[11px] text-muted-foreground">
              {note}
            </p>
          ))
        : null}
    </div>
  )
}

/**
 * The controls the edit view wraps the document's own parts in: the title, each section's heading,
 * each item, and the slot a block is added at, before each item and after the last.
 */
export interface BodyEdit {
  title: (drawn: ReactNode) => ReactNode
  heading: (section: HydratedSection, drawn: ReactNode) => ReactNode
  item: (section: HydratedSection, item: SectionItem, drawn: ReactNode) => ReactNode
  slot: (section: HydratedSection, position: number) => ReactNode
  prose: (item: SectionItem, block: HydratedNarrative) => ReactNode
}

/**
 * The report as the document it is: its title, the line it introduces itself by, its description,
 * and each of its numbered sections with its items, wrapped in the controls an editor hands over
 * where it edits the document in place.
 */
export function ReportBody({ report, edit }: { report: HydratedReport; edit?: BodyEdit }) {
  const captions = captionsOf(report)
  const last = report.log[report.log.length - 1]
  const heading = (section: HydratedSection): ReactNode => {
    const drawn = <h2 className="border-b pb-1 text-sm font-semibold">{sectionName(section)}</h2>
    return edit === undefined ? drawn : edit.heading(section, drawn)
  }
  return (
    <article className="@container flex flex-col gap-4 px-4 py-3">
      <header className="flex flex-col gap-1">
        {edit === undefined ? <h1 className="text-xl font-semibold">{report.document.title}</h1> : edit.title(<h1 className="text-xl font-semibold">{report.document.title}</h1>)}
        <p className="text-xs text-muted-foreground">
          {report.about}
          {last === undefined ? '' : ' · last written by ' + (last.actor.name ?? last.actor.kind) + ', ' + formatAgo(last.timestamp)}
        </p>
        {report.document.description === '' ? null : <p className="text-sm">{report.document.description}</p>}
      </header>
      <Opening report={report} edit={edit} />
      {report.sections.map((section) => (
        <section key={section.id} id={'section-' + section.id} className="flex flex-col gap-2">
          {heading(section)}
          {section.description === '' ? null : <p className="text-xs text-muted-foreground">{section.description}</p>}
          <div className="grid gap-3 @5xl:grid-cols-2">
            {section.items.map((item, position) => {
              const block = report.blocks[item.id]
              return (
                <Fragment key={item.id}>
                  {edit === undefined ? null : edit.slot(section, position)}
                  <div className={itemSpan(item, block)}>
                    {edit === undefined ? (
                      <ReportItem
                        item={item}
                        block={block}
                        reportId={report.document.id}
                        opening={false}
                        captions={captions}
                        figures={report.figures}
                        words={report.words}
                        editing={false}
                      />
                    ) : (
                      edit.item(
                        section,
                        item,
                        <ReportItem
                          item={item}
                          block={block}
                          reportId={report.document.id}
                          opening={false}
                          captions={captions}
                          figures={report.figures}
                          words={report.words}
                          editing
                          prose={block.form === 'prose' ? edit.prose(item, block) : undefined}
                        />,
                      )
                    )}
                  </div>
                </Fragment>
              )
            })}
            {edit === undefined ? null : edit.slot(section, section.items.length)}
          </div>
        </section>
      ))}
    </article>
  )
}

/** The state of a report the store holds deleted, with the write that brings it back. */
export function DeletedReport({ report }: { report: ReportSummary }) {
  const { actor, unnamed } = useIdentity()
  const restore = useRestoreReport()
  return (
    <>
      <p className="pb-2">This report is deleted.</p>
      <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>{`deleted ${formatAgo(report.updated_at)} by ${report.updated_by.name ?? report.updated_by.kind}`}</span>
        <Button size="sm" variant="outline" disabled={unnamed || restore.isPending} onClick={() => restore.mutate({ id: report.id, body: { actor, base: report.seq } })}>
          Restore
        </Button>
      </p>
      {restore.error ? <p className="text-destructive">{restore.error.message}</p> : null}
    </>
  )
}
