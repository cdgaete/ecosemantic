import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { PINNED_HEAD, TABLE, TABLE_BOX } from '@/window/pinned'

export const NUMERIC = 'whitespace-nowrap tabular-nums'

export const MACHINE = 'whitespace-nowrap'

export type FoldWidth = 'lg' | '2xl' | '3xl'

const FOLD: Record<FoldWidth, { cell: string; line: string; joined: string }> = {
  lg: { cell: 'hidden @lg:table-cell', line: '@lg:hidden', joined: '@max-lg:border-b-0' },
  '2xl': { cell: 'hidden @2xl:table-cell', line: '@2xl:hidden', joined: '@max-2xl:border-b-0' },
  '3xl': { cell: 'hidden @3xl:table-cell', line: '@3xl:hidden', joined: '@max-3xl:border-b-0' },
}

export interface Column<T> {
  key: string
  header: string
  unit?: string
  align?: 'left' | 'right'
  width?: 'rest' | 'content'
  folds?: boolean | 'line' | 'block'
  clamp?: boolean
  toggles?: boolean
  render: (row: T, open: boolean) => ReactNode
}

export interface SummaryRow {
  key: string
  className?: string
  cells: Record<string, ReactNode>
}

const CELL = 'border-r border-b px-2 py-0.5'
const STACKED_CELL =
  'flex min-w-0 gap-2 border-0 text-left before:w-24 before:shrink-0 before:text-muted-foreground before:content-[attr(data-label)]'

function cellClass<T>(
  column: Column<T>,
  stacked: boolean,
  fold: { cell: string; joined: string },
  lineFollows: boolean,
  clampClosed: boolean,
): string {
  return cn(
    CELL,
    lineFollows && fold.joined,
    column.align === 'right' ? cn(NUMERIC, 'text-right') : 'break-words',
    !stacked && column.width === 'rest' && 'w-full',
    !stacked && column.width === 'content' && 'whitespace-nowrap',
    !stacked && column.folds && fold.cell,
    clampClosed && 'w-full max-w-0',
    stacked && STACKED_CELL,
  )
}

function headerClass<T>(column: Column<T>, fold: { cell: string }): string {
  return cn(
    'border-r border-b bg-chrome px-2 py-1 text-left font-normal break-words',
    PINNED_HEAD,
    column.align === 'right' && 'text-right',
    column.width === 'rest' && 'w-full',
    column.width === 'content' && 'whitespace-nowrap',
    column.folds && fold.cell,
  )
}

function isEmptyValue(value: ReactNode): boolean {
  if (value === null || value === undefined || value === false || value === true) return true
  if (typeof value === 'string') return value.trim() === ''
  if (Array.isArray(value)) return value.every(isEmptyValue)
  return false
}

function Toggle({
  open,
  rowKey,
  onToggle,
}: {
  open: boolean
  rowKey: string
  onToggle: (key: string) => void
}) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-label={open ? 'Close the row' : 'Open the row'}
      onClick={() => onToggle(rowKey)}
      className="ml-1 shrink-0 text-accent"
    >
      {open ? '▾' : '▸'}
    </button>
  )
}

function renderDataValue<T>({
  column,
  row,
  open,
  stacked,
  rowKey,
  onToggle,
}: {
  column: Column<T>
  row: T
  open: boolean
  stacked: boolean
  rowKey: string
  onToggle?: (key: string) => void
}): ReactNode {
  const content = column.render(row, open)
  const toggle =
    onToggle && column.toggles ? <Toggle open={open} rowKey={rowKey} onToggle={onToggle} /> : null
  if (!column.clamp || stacked) {
    return (
      <>
        {content}
        {toggle}
      </>
    )
  }
  return (
    <div className="flex items-start gap-1">
      <span className={cn('block', open ? 'whitespace-normal break-words' : 'truncate')}>{content}</span>
      {toggle}
    </div>
  )
}

function Cells<T>({
  columns,
  stacked,
  fold,
  value,
  lineFollows = false,
  clampClosed = () => false,
}: {
  columns: Column<T>[]
  stacked: boolean
  fold: { cell: string; line: string; joined: string }
  value: (column: Column<T>) => ReactNode
  lineFollows?: boolean
  clampClosed?: (column: Column<T>) => boolean
}) {
  const folded = columns.filter((c) => c.folds === true)
  return (
    <>
      {columns.map((c, i) => (
        <td
          key={c.key}
          data-label={c.header}
          className={cellClass(c, stacked, fold, lineFollows, clampClosed(c))}
        >
          {value(c)}
          {i === 0 && !stacked
            ? folded.map((f) => (
                <span key={f.key} className={cn('block whitespace-normal text-xs', fold.line)}>
                  <span className="text-muted-foreground">{f.header}:</span>{' '}
                  <span className={cn(f.align === 'right' && NUMERIC)}>{value(f)}</span>
                </span>
              ))
            : null}
        </td>
      ))}
    </>
  )
}

function useStacked() {
  const box = useRef<HTMLDivElement>(null)
  const [stacked, setStacked] = useState(false)
  useLayoutEffect(() => {
    const room = box.current
    const table = room?.firstElementChild
    if (!room || !table) return
    if (stacked) {
      let seen = room.clientWidth
      const observer = new ResizeObserver(() => {
        if (room.clientWidth === seen) return
        seen = room.clientWidth
        setStacked(false)
      })
      observer.observe(room)
      return () => observer.disconnect()
    }
    const measure = () => setStacked(table.scrollWidth > room.clientWidth)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(room)
    observer.observe(table)
    return () => observer.disconnect()
  }, [stacked])
  return { box, stacked }
}

function Row<T>({
  columns,
  stacked,
  fold,
  row,
  rowKey,
  className,
  marked,
  open,
  onToggle,
  lineFollows,
}: {
  columns: Column<T>[]
  stacked: boolean
  fold: { cell: string; line: string; joined: string }
  row: T
  rowKey: string
  className?: string
  marked: boolean
  open: boolean
  onToggle?: (key: string) => void
  lineFollows: boolean
}) {
  const ref = useRef<HTMLTableRowElement>(null)
  useEffect(() => {
    if (marked) ref.current?.scrollIntoView({ block: 'nearest' })
  }, [marked])
  const lineColumns = columns.filter((c) => c.folds === 'line')
  const blockColumns = columns.filter((c) => c.folds === 'block')
  const value = (column: Column<T>) =>
    renderDataValue({ column, row, open, stacked, rowKey, onToggle })
  const toggleFor = (column: Column<T>) =>
    column.toggles && onToggle ? <Toggle open={open} rowKey={rowKey} onToggle={onToggle} /> : null
  const shownLine = lineColumns.filter((c) => !isEmptyValue(c.render(row, open)))
  const togglingLine = lineColumns.find((c) => c.toggles)
  const toggleShown = shownLine.some((c) => c.toggles)
  const hasLine = !stacked && (lineColumns.length > 0 || blockColumns.length > 0)
  const lineRow = hasLine ? (
    <tr className={cn('text-xs text-muted-foreground', fold.line)}>
      <td colSpan={columns.length} className="border-r border-b px-2 py-0.5 text-xs text-muted-foreground">
        <div className="w-0 min-w-full">
          {blockColumns.map((c) => (
            <div key={c.key}>
              {c.render(row, open)}
              {toggleFor(c)}
            </div>
          ))}
          {lineColumns.length > 0 ? (
            <div className={open ? 'block' : 'flex'}>
              {shownLine.map((c, i) => {
                const last = i === shownLine.length - 1
                return (
                  <Fragment key={c.key}>
                    <span
                      className={cn(
                        !open && (last ? 'min-w-0 flex-1' : 'shrink-0 whitespace-nowrap'),
                        c.clamp === true && !open && 'truncate',
                        c.clamp === true && open && 'whitespace-normal break-words',
                      )}
                    >
                      {c.render(row, open)}
                      {last ? null : <span className="whitespace-pre"> · </span>}
                    </span>
                    {toggleFor(c)}
                  </Fragment>
                )
              })}
              {togglingLine && !toggleShown ? toggleFor(togglingLine) : null}
            </div>
          ) : null}
        </div>
      </td>
    </tr>
  ) : null
  return (
    <>
      <tr
        ref={ref}
        aria-current={marked ? 'true' : undefined}
        className={cn(stacked && 'block border-b py-1', className, marked && 'bg-selected')}
      >
        <Cells
          columns={columns}
          stacked={stacked}
          fold={fold}
          value={value}
          lineFollows={lineFollows}
          clampClosed={(c) => !stacked && c.clamp === true && !open}
        />
      </tr>
      {lineRow}
    </>
  )
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  rowClassName,
  empty,
  summary,
  current,
  unfoldAt = 'lg',
  open,
  onToggle,
}: {
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string
  rowClassName?: (row: T) => string
  empty?: ReactNode
  summary?: SummaryRow[]
  current?: string
  unfoldAt?: FoldWidth
  open?: ReadonlySet<string>
  onToggle?: (key: string) => void
}) {
  const { box, stacked } = useStacked()
  const fold = FOLD[unfoldAt]
  const canToggle = open !== undefined && onToggle !== undefined
  const hasLineRow = !stacked && columns.some((c) => c.folds === 'line' || c.folds === 'block')
  return (
    <div ref={box} className={TABLE_BOX}>
      <table data-stacked={stacked || undefined} className={cn(TABLE, stacked && 'block')}>
        <thead className={cn(stacked && 'hidden')}>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={headerClass(c, fold)}>
                {c.unit === undefined ? (
                  c.header
                ) : (
                  <>
                    <span className="block whitespace-nowrap">{c.header}</span>
                    <span className="block whitespace-nowrap text-muted-foreground">{c.unit}</span>
                  </>
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className={cn(stacked && 'block')}>
          {rows.length === 0 && empty ? (
            <tr>
              <td className="px-2 py-2 text-muted-foreground" colSpan={columns.length}>
                {empty}
              </td>
            </tr>
          ) : null}
          {rows.map((row) => {
            const key = rowKey(row)
            const rowOpen = canToggle && (open?.has(key) ?? false)
            return (
              <Row
                key={key}
                columns={columns}
                stacked={stacked}
                fold={fold}
                row={row}
                rowKey={key}
                className={rowClassName?.(row)}
                marked={key === current}
                open={rowOpen}
                onToggle={canToggle ? onToggle : undefined}
                lineFollows={hasLineRow}
              />
            )
          })}
          {summary?.map((row) => (
            <tr key={`summary:${row.key}`} className={cn(stacked && 'block border-b py-1', row.className)}>
              <Cells columns={columns} stacked={stacked} fold={fold} value={(c) => row.cells[c.key]} />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
