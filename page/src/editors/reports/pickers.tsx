import { useState } from 'react'
import { useRuns, useSearchMethods } from '@/api/queries'
import type { CitedFigure, HydratedReport, HydratedSource, LabelledMethod, RunState } from '@/api/types'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { formatAgo } from '@/lib/format'

const TRIGGER = 'flex h-7 min-w-0 max-w-full items-center gap-1 rounded-sm border bg-background px-1.5 text-left text-sm'
const LIST = 'max-h-72 overflow-y-auto'
const HIT = 'flex w-full min-w-0 items-baseline justify-between gap-2 rounded-sm px-1.5 py-1 text-left text-sm hover:bg-accent'
const MUTED = 'shrink-0 text-xs text-muted-foreground'

/** One value of a closed vocabulary, picked from the values a block may hold. */
export interface ChoiceOption<T extends string> {
  value: T
  label: string
}

/**
 * A controlled picker of one value among a vocabulary the caller names, showing the chosen value
 * on its trigger and, for one the picker does not offer, that the server draws it not yet.
 */
export function Choice<T extends string>({
  label,
  value,
  options,
  words,
  onChange,
}: {
  label: string
  value: T
  options: ChoiceOption<T>[]
  words?: Record<string, string>
  onChange: (value: T) => void
}) {
  const chosen = options.find((option) => option.value === value)
  const shown = chosen === undefined ? (words?.[value] ?? value) + ' — not drawn yet' : chosen.label
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          <span className="truncate">{shown}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className={LIST}>
        {options.map((option) => (
          <DropdownMenuItem key={option.value} onSelect={() => onChange(option.value)}>
            {option.label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function SourceName({ source }: { source: HydratedSource }) {
  return (
    <>
      <span className="truncate">{source.label}</span>
      <span className={MUTED}>{source.alias}</span>
    </>
  )
}

function offered(report: HydratedReport, only?: string[]): HydratedSource[] {
  return report.sources.filter((source) => only === undefined || only.includes(source.alias))
}

/** One source of the report, by its label with its alias beside it. */
export function SourcePicker({
  report,
  label = 'Source',
  value,
  onChange,
  only,
}: {
  report: HydratedReport
  label?: string
  value: string
  onChange: (alias: string) => void
  only?: string[]
}) {
  const sources = offered(report, only)
  const chosen = sources.find((source) => source.alias === value)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          {chosen === undefined ? <span className="truncate">Choose a source</span> : <SourceName source={chosen} />}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className={LIST}>
        {sources.map((source) => (
          <DropdownMenuItem key={source.alias} onSelect={() => onChange(source.alias)}>
            <SourceName source={source} />
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** Every source of the report a block reads, each by its label with its alias beside it. */
export function SourcesPicker({
  report,
  label = 'Sources',
  value,
  onChange,
}: {
  report: HydratedReport
  label?: string
  value: string[]
  onChange: (aliases: string[]) => void
}) {
  const sources = report.sources
  const chosen = sources.filter((source) => value.includes(source.alias))
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          <span className="truncate">{chosen.length === 0 ? 'Choose the sources' : chosen.map((source) => source.label).join(', ')}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className={LIST}>
        {sources.map((source) => (
          <DropdownMenuCheckboxItem
            key={source.alias}
            checked={value.includes(source.alias)}
            onCheckedChange={(on) => onChange(on ? [...value, source.alias] : value.filter((alias) => alias !== source.alias))}
          >
            <SourceName source={source} />
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function databaseOf(report: HydratedReport, alias: string | undefined): string | null {
  if (alias === undefined) return null
  return report.sources.find((source) => source.alias === alias)?.database?.name ?? null
}

function IndicatorHit({ method, onPick }: { method: LabelledMethod; onPick: () => void }) {
  return (
    <button type="button" onClick={onPick} className={HIT}>
      <span className="truncate">{method.short_label}</span>
      <span className={MUTED}>{method.impact_method}</span>
    </button>
  )
}

/**
 * One impact method of the report by its short label, searched on the database the block's first
 * source is read from, each hit listed by its short label and its impact method and handed back
 * with the short label it answers.
 */
export function IndicatorPicker({
  report,
  sources,
  label = 'Indicator',
  value,
  onChange,
}: {
  report: HydratedReport
  sources: string[]
  label?: string
  value: string
  onChange: (method: LabelledMethod) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const database = databaseOf(report, sources[0])
  const searched = useSearchMethods(database ?? '', { query, limit: 25 })
  const chosen = report.methods.find((method) => method.id === value)
  const hits = database === null ? [] : (searched.data?.items ?? [])
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          <span className="truncate">{chosen === undefined ? (value === '' ? 'Choose an indicator' : value) : chosen.short_label}</span>
        </button>
      </DialogTrigger>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Choose an indicator</DialogTitle>
          <DialogDescription>
            {database === null
              ? 'The block names no source that is read from a database.'
              : 'Each hit is named by its short label, with the impact method it belongs to beside it.'}
          </DialogDescription>
        </DialogHeader>
        <Input
          aria-label="Search the indicators"
          placeholder="Search the impact methods"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          disabled={database === null}
        />
        <ul className={LIST}>
          {hits.map((method) => (
            <li key={method.id}>
              <IndicatorHit
                method={method}
                onPick={() => {
                  onChange(method)
                  setOpen(false)
                }}
              />
            </li>
          ))}
        </ul>
        {searched.error === null ? null : <p className="text-sm text-destructive">{searched.error.message}</p>}
      </DialogContent>
    </Dialog>
  )
}

/**
 * The impact methods a block scores, each by the short label the report answers or, for a hit
 * picked since the version was read, the short label that hit answered.
 */
export function IndicatorsPicker({
  report,
  sources,
  label = 'Indicator',
  value,
  onChange,
}: {
  report: HydratedReport
  sources: string[]
  label?: string
  value: string[]
  onChange: (methodIds: string[]) => void
}) {
  const [picked, setPicked] = useState<Record<string, string>>({})
  const shortLabelOf = (id: string): string => report.methods.find((method) => method.id === id)?.short_label ?? picked[id] ?? id
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-1">
      {value.map((id) => {
        const named = shortLabelOf(id)
        return (
          <span key={id} className="flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-xs">
            {named}
            <button
              type="button"
              aria-label={'Remove ' + named}
              className="text-muted-foreground"
              onClick={() => onChange(value.filter((methodId) => methodId !== id))}
            >
              ×
            </button>
          </span>
        )
      })}
      <IndicatorPicker
        report={report}
        sources={sources}
        label={label}
        value=""
        onChange={(method) => {
          setPicked((labels) => ({ ...labels, [method.id]: method.short_label }))
          if (!value.includes(method.id)) onChange([...value, method.id])
        }}
      />
    </div>
  )
}

/**
 * One Monte Carlo run of a block's source, the runs at the source's own hash first and the runs of
 * another version apart, each by how long ago it was posted.
 */
export function RunPicker({
  report,
  alias,
  label = 'Run',
  value,
  onChange,
}: {
  report: HydratedReport
  alias: string
  label?: string
  value: string | null
  onChange: (runId: string) => void
}) {
  const source = report.sources.find((one) => one.alias === alias)
  const runs = useRuns(source?.product_system_id ?? '', source !== undefined)
  const done = (runs.data?.value ?? []).filter((run: RunState) => run.status === 'done')
  const atHash = done.filter((run) => run.at_hash === source?.content_hash)
  const elsewhere = done.filter((run) => run.at_hash !== source?.content_hash)
  const chosen = done.find((run) => run.id === value)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          <span className="truncate">{chosen === undefined ? 'Choose a run' : formatAgo(chosen.posted_at)}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className={LIST}>
        {atHash.map((run) => (
          <DropdownMenuItem key={run.id} onSelect={() => onChange(run.id)}>
            {formatAgo(run.posted_at)}
          </DropdownMenuItem>
        ))}
        {elsewhere.length === 0 ? null : (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuLabel>at another version</DropdownMenuLabel>
            {elsewhere.map((run) => (
              <DropdownMenuItem key={run.id} onSelect={() => onChange(run.id)}>
                {formatAgo(run.posted_at)}
              </DropdownMenuItem>
            ))}
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function matches(figure: CitedFigure, query: string): boolean {
  const term = query.trim().toLocaleLowerCase()
  if (term === '') return true
  return figure.label.toLocaleLowerCase().includes(term) || figure.printed.toLocaleLowerCase().includes(term)
}

function FigureHit({ figure, onPick }: { figure: CitedFigure; onPick: () => void }) {
  return (
    <button type="button" onClick={onPick} className={HIT}>
      <span className="truncate">{figure.label}</span>
      <span className={MUTED}>{figure.printed}</span>
    </button>
  )
}

/** One of the figures the report holds, by its label and the value it prints, filtered by a text field. */
export function FigurePicker({
  report,
  label = 'Figure',
  choose = 'Choose a figure',
  onOpenChange,
  value,
  onChange,
}: {
  report: HydratedReport
  label?: string
  choose?: string
  onOpenChange?: (open: boolean) => void
  value: string | null
  onChange: (key: string | null) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const chosen = report.figures.find((figure) => figure.key === value)
  const figures = report.figures.filter((figure) => matches(figure, query))
  const held = (next: boolean): void => {
    setOpen(next)
    onOpenChange?.(next)
  }
  return (
    <Dialog open={open} onOpenChange={held}>
      <DialogTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          <span className="truncate">{chosen === undefined ? choose : chosen.label}</span>
        </button>
      </DialogTrigger>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Insert a figure…</DialogTitle>
          <DialogDescription>Each figure the report holds, by its label and the value it prints.</DialogDescription>
        </DialogHeader>
        <Input aria-label="Filter the figures" placeholder="Filter the figures" value={query} onChange={(event) => setQuery(event.target.value)} />
        <ul className={LIST}>
          {figures.map((figure) => (
            <li key={figure.key}>
              <FigureHit
                figure={figure}
                onPick={() => {
                  onChange(figure.key)
                  held(false)
                }}
              />
            </li>
          ))}
        </ul>
      </DialogContent>
    </Dialog>
  )
}

/** Two or more of the figures the report holds, each by its label and the value it prints. */
export function FiguresPicker({
  report,
  label = 'Figures',
  value,
  onChange,
}: {
  report: HydratedReport
  label?: string
  value: string[]
  onChange: (keys: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const chosen = report.figures.filter((figure) => value.includes(figure.key))
  const figures = report.figures.filter((figure) => matches(figure, query))
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          <span className="truncate">{chosen.length === 0 ? 'Choose the figures' : chosen.map((figure) => figure.label).join(', ')}</span>
        </button>
      </DialogTrigger>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Choose the figures</DialogTitle>
          <DialogDescription>Each figure the report holds, by its label and the value it prints.</DialogDescription>
        </DialogHeader>
        <Input aria-label="Filter the figures" placeholder="Filter the figures" value={query} onChange={(event) => setQuery(event.target.value)} />
        <ul className={LIST}>
          {figures.map((figure) => (
            <li key={figure.key}>
              <label className="flex items-baseline gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={value.includes(figure.key)}
                  onChange={(event) => onChange(event.target.checked ? [...value, figure.key] : value.filter((key) => key !== figure.key))}
                />
                <span className="truncate">{figure.label}</span>
                <span className={MUTED}>{figure.printed}</span>
              </label>
            </li>
          ))}
        </ul>
      </DialogContent>
    </Dialog>
  )
}

