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
  ReportCell,
  ReportSummary,
  SectionItem,
} from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { formatAgo, said } from '@/lib/format'
import { useIdentity } from '@/window/identity'
import { captionsOf, itemSpan } from './sections'
import { useProseTarget } from './selection'

type Tone = 'success' | 'warning' | 'destructive' | 'outline'

const OUTCOME_TONE: Record<GateOutcome, Tone> = { pass: 'success', warn: 'warning', fail: 'destructive' }

const SHARE_UNIT = '%'
const FOLDED_SEVEN = '@5xl:hidden'
const LAID_SEVEN = 'hidden @5xl:block'
const FOLDED_FEW = '@2xl:hidden'
const LAID_FEW = 'hidden @2xl:block'

const TRANSPOSE_FROM = 7

interface DrawnColumn {
  key: string
  header: string
  unit: string | null
  title: string | undefined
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
}

interface DrawnTable {
  columns: DrawnColumn[]
  rows: DrawnRow[]
}

function transposed(table: HydratedTable): boolean {
  return table.kind === 'comparison_matrix' && table.columns.length >= TRANSPOSE_FROM && table.rows.length < table.columns.length
}

/** The table as it is drawn: a wide comparison of more indicators than sources turns an indicator into a row and a source into a column, and every other table stands as the answer lays it. */
function drawnTable(table: HydratedTable): DrawnTable {
  if (!transposed(table)) {
    return {
      columns: table.columns.map((column) => ({ key: column.key, header: column.short_label, unit: column.unit, title: column.label })),
      rows: table.rows.map((row) => ({
        key: row.key,
        header: row.label,
        unit: null,
        title: undefined,
        cells: row.cells.map((cell, at) => ({
          key: table.columns[at].key,
          printed: row.printed[at],
          number: typeof cell === 'number',
          term: row.terms[at] ?? null,
        })),
      })),
    }
  }
  return {
    columns: table.rows.map((row) => ({ key: row.key, header: row.label, unit: null, title: undefined })),
    rows: table.columns.map((column, at) => ({
      key: column.key,
      header: column.short_label,
      unit: column.unit,
      title: column.label,
      cells: table.rows.map((row) => ({
        key: row.key,
        printed: row.printed[at],
        number: typeof row.cells[at] === 'number',
        term: row.terms[at] ?? null,
      })),
    })),
  }
}

function magnitude(cell: ReportCell): number {
  if (typeof cell !== 'number') throw new Error('a bar is drawn from a number, not ' + String(cell))
  return Math.abs(cell)
}

function columnAt(table: HydratedTable, key: string): number {
  const at = table.columns.findIndex((column) => column.key === key)
  if (at < 0) throw new Error('the table ' + table.id + ' holds no column ' + key)
  return at
}

function Bars({ table }: { table: HydratedTable }) {
  const columns = table.columns.filter((column) => column.unit !== SHARE_UNIT)
  const share = table.columns.find((column) => column.unit === SHARE_UNIT)
  if (columns.length === 0) throw new Error('the table ' + table.id + ' holds no column to draw a bar from')
  return (
    <div className="flex flex-col gap-2">
      {columns.map((column) => {
        const at = table.columns.indexOf(column)
        const shareAt = share === undefined ? -1 : table.columns.indexOf(share)
        const top = Math.max(...table.rows.map((row) => magnitude(row.cells[at])), Number.MIN_VALUE)
        return (
          <div key={column.key} className="flex flex-col gap-1">
            {columns.length === 1 ? null : <p className="text-[11px] text-muted-foreground">{column.short_label}</p>}
            {table.rows.map((row) => (
              <div key={row.key} className="grid grid-cols-[minmax(0,1fr)_2.5fr_auto_auto] items-center gap-2 text-xs">
                <span className="truncate" title={row.label}>
                  {row.label}
                </span>
                <span role="img" aria-label={row.label + ': ' + row.printed[at]} className="block h-2.5 w-full rounded-sm bg-primary/15">
                  <span className="block h-2.5 rounded-sm bg-primary" style={{ width: (100 * magnitude(row.cells[at])) / top + '%' }} />
                </span>
                <span className="tabular-nums">{row.printed[at]}</span>
                <span className="tabular-nums text-muted-foreground">{shareAt < 0 ? '' : row.printed[shareAt]}</span>
              </div>
            ))}
          </div>
        )
      })}
    </div>
  )
}

function Intervals({ table }: { table: HydratedTable }) {
  const median = columnAt(table, 'median')
  const low = columnAt(table, 'p2_5')
  const high = columnAt(table, 'p97_5')
  const below = Math.min(...table.rows.map((row) => magnitude(row.cells[low])))
  const above = Math.max(...table.rows.map((row) => magnitude(row.cells[high])))
  const span = above - below === 0 ? 1 : above - below
  const place = (cell: ReportCell): string => (100 * (magnitude(cell) - below)) / span + '%'
  return (
    <div className="flex flex-col gap-1">
      {table.rows.map((row) => (
        <div key={row.key} className="grid grid-cols-[minmax(0,1fr)_2.5fr_auto_auto_auto] items-center gap-2 text-xs">
          <span className="truncate" title={row.label}>
            {row.label}
          </span>
          <span
            role="img"
            aria-label={row.label + ': ' + row.printed[low] + ' to ' + row.printed[high] + ', median ' + row.printed[median]}
            className="relative block h-2.5 w-full rounded-sm bg-primary/15"
          >
            <span
              className="absolute inset-y-0 rounded-sm bg-primary/40"
              style={{ left: place(row.cells[low]), width: (100 * (magnitude(row.cells[high]) - magnitude(row.cells[low]))) / span + '%' }}
            />
            <span className="absolute inset-y-0 w-0.5 bg-primary" style={{ left: place(row.cells[median]) }} />
          </span>
          <span className="tabular-nums">{row.printed[median]}</span>
          <span className="tabular-nums text-muted-foreground">{row.printed[low]}</span>
          <span className="tabular-nums text-muted-foreground">{row.printed[high]}</span>
        </div>
      ))}
    </div>
  )
}

function Row({ row, columns }: { row: DrawnRow; columns: DrawnColumn[] }) {
  return (
    <div className="flex flex-col gap-0.5 border-b pb-1">
      <p className="text-xs font-medium">{row.header}</p>
      {row.unit === null ? null : <p className="text-[11px] text-muted-foreground">{row.unit}</p>}
      <ul className="flex flex-col gap-0.5 text-[11px] text-muted-foreground">
        {columns.map((column, at) =>
          row.cells[at].printed === '' ? null : (
            <li key={column.key}>
              {column.header}: <span className="tabular-nums">{row.cells[at].printed}</span>
            </li>
          ),
        )}
      </ul>
    </div>
  )
}

function Cell({ cell, figures }: { cell: DrawnCell; figures: CitedFigure[] }) {
  const target = useProseTarget()
  const className = (cell.number ? 'whitespace-nowrap ' : '') + 'px-1.5 py-1 text-right tabular-nums'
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
        onClick={() => target.insert(figure)}
      >
        {cell.printed}
      </button>
    </td>
  )
}

function Table({ table, figures }: { table: HydratedTable; figures: CitedFigure[] }) {
  const shown = drawnTable(table)
  const wide = shown.columns.length >= TRANSPOSE_FROM
  const folds = shown.columns.length >= 4
  return (
    <>
      {folds ? (
        <div className={(wide ? FOLDED_SEVEN : FOLDED_FEW) + ' flex flex-col gap-2'}>
          {shown.rows.map((row) => (
            <Row key={row.key} row={row} columns={shown.columns} />
          ))}
        </div>
      ) : null}
      <div className={(folds ? (wide ? LAID_SEVEN : LAID_FEW) : '') + ' w-full overflow-x-auto'}>
        <table className="w-full text-xs">
          <thead>
            <tr>
              <td />
              {shown.columns.map((column) => (
                <th key={column.key} scope="col" title={column.title} className="px-1.5 py-1 text-right align-bottom font-semibold [overflow-wrap:anywhere]">
                  {column.header}
                  {column.unit === null ? null : <span className="block font-normal text-muted-foreground">{column.unit}</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.rows.map((row) => (
              <tr key={row.key} className="border-t">
                <th scope="row" title={row.title} className="px-1.5 py-1 text-left font-normal [overflow-wrap:anywhere]">
                  {row.header}
                  {row.unit === null ? null : <span className="block text-[11px] font-normal text-muted-foreground">{row.unit}</span>}
                </th>
                {row.cells.map((cell) => (
                  <Cell key={cell.key} cell={cell} figures={figures} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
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
            <Badge variant={OUTCOME_TONE[finding.outcome]}>{finding.check}</Badge>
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

function Prose({ block, captions }: { block: HydratedNarrative; captions: Record<string, string> }) {
  if (block.runs === null) {
    const open = block.check.open_points
    return (
      <div className="flex flex-col gap-1 text-xs text-muted-foreground">
        <p>{'The prose cites a figure that does not resolve, and it leaves ' + said(open.length, 'point', 'points') + ' open.'}</p>
        <ul className="list-disc pl-4">
          {open.map((point) => (
            <li key={point}>{point}</li>
          ))}
        </ul>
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

function Caption({ item }: { item: SectionItem }) {
  if (item.label === null) return item.caption === '' ? null : <p className="text-xs text-muted-foreground">{item.caption}</p>
  return (
    <p className="text-xs text-muted-foreground">
      <span className="font-semibold text-foreground">
        {item.label === 'figure' ? 'Figure' : 'Table'} {item.number}
      </span>{' '}
      {item.caption}
    </p>
  )
}

/** One block of the report as the page draws it: its number and caption, its chart, its table, its prose or its gate, its reason where the server answered it nothing, and its footnote. */
export function ReportItem({
  item,
  block,
  captions,
  figures,
  prose,
  controls,
}: {
  item: SectionItem
  block: HydratedBlock
  captions: Record<string, string>
  figures: CitedFigure[]
  prose?: ReactNode
  controls?: ReactNode
}) {
  return (
    <div data-block={item.id} className="flex flex-col gap-1.5">
      <Caption item={item} />
      {controls === undefined ? null : <div className="flex flex-wrap items-center gap-1">{controls}</div>}
      {block.form === 'gate' ? (
        <Gate gate={block} />
      ) : block.form === 'prose' ? (
        (prose ?? <Prose block={block} captions={captions} />)
      ) : item.chart === null && !item.table ? (
        <p className="text-xs text-muted-foreground">{block.reason}</p>
      ) : (
        <div className="flex flex-col gap-2">
          {item.chart === null ? null : item.chart === 'bars' ? <Bars table={block} /> : <Intervals table={block} />}
          {item.table ? <Table table={block} figures={figures} /> : null}
          {block.missing.length === 0 ? null : <p className="text-xs text-warning">{block.missing.join('; ')}</p>}
        </div>
      )}
      {item.footnote === null ? null : <p className="text-[11px] text-muted-foreground">{item.footnote}</p>}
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
    const drawn = <h2 className="border-b pb-1 text-sm font-semibold">{section.number + ' ' + section.title}</h2>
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
                      <ReportItem item={item} block={block} captions={captions} figures={report.figures} />
                    ) : (
                      edit.item(
                        section,
                        item,
                        <ReportItem
                          item={item}
                          block={block}
                          captions={captions}
                          figures={report.figures}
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
