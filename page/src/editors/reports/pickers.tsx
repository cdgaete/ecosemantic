import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { api } from '@/api/client'
import { useHolding, useParameters, useReportWrite, useRuns, useSearchMethods } from '@/api/queries'
import type { CitedFigure, HydratedReport, HydratedSource, LabelledMethod, ReportDocument, ReportWritten, RunState } from '@/api/types'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { matchesParameter } from '@/editors/system/parameterSearch'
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
import { useIdentity } from '@/window/identity'

const TRIGGER = 'flex h-7 min-w-0 max-w-full items-center gap-1 rounded-sm border bg-background px-1.5 text-left text-sm'
const LIST = 'max-h-72 overflow-y-auto'
const HIT = 'flex w-full min-w-0 items-baseline justify-between gap-2 rounded-sm px-1.5 py-1 text-left text-sm hover:bg-accent'
const MUTED = 'shrink-0 text-xs text-muted-foreground'

function triggerName(label: string, shown: string): string {
  return label + ': ' + shown
}

/** One value of a closed vocabulary, picked from the values a block may hold. */
export interface ChoiceOption<T extends string | number> {
  value: T
  label: string
}

/**
 * A controlled picker of one value among a vocabulary the caller names, showing the chosen value
 * on its trigger and, for one the picker does not offer, that the server draws it not yet.
 */
export function Choice<T extends string | number>({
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
  const shown = chosen === undefined ? (words?.[String(value)] ?? String(value)) + ' — not drawn yet' : chosen.label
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
  none,
}: {
  report: HydratedReport
  label?: string
  value: string
  onChange: (alias: string) => void
  only?: string[]
  none?: string
}) {
  const sources = offered(report, only)
  const chosen = sources.find((source) => source.alias === value)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          {chosen === undefined ? <span className="truncate">{value === '' && none !== undefined ? none : 'Choose a source'}</span> : <SourceName source={chosen} />}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className={LIST}>
        {none === undefined ? null : <DropdownMenuItem onSelect={() => onChange('')}>{none}</DropdownMenuItem>}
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
 * with the short label it answers. The field starts with the caller's search words selected.
 */
export function IndicatorPicker({
  report,
  sources,
  label = 'Indicator',
  search,
  value,
  onChange,
}: {
  report: HydratedReport
  sources: string[]
  label?: string
  search: string
  value: string
  onChange: (method: LabelledMethod) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState(search)
  const database = databaseOf(report, sources[0])
  const searched = useSearchMethods(database ?? '', { query, limit: 25 })
  const chosen = report.methods.find((method) => method.id === value)
  const hits = database === null ? [] : (searched.data?.items ?? [])
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next)
        if (next) setQuery(search)
      }}
    >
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
        search=""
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


function sourceOf(report: HydratedReport, alias: string): HydratedSource | undefined {
  return report.sources.find((source) => source.alias === alias)
}

/**
 * One key of the metadata a source holds, and, where the caller offers it, the choice of no key at
 * all under the words the caller names that choice by.
 */
export function MetadataKeyPicker({
  report,
  alias,
  label,
  none,
  value,
  onChange,
}: {
  report: HydratedReport
  alias: string
  label: string
  none?: string
  value: string | null
  onChange: (key: string | null) => void
}) {
  const source = sourceOf(report, alias)
  const keys = source === undefined ? [] : Object.keys(source.metadata)
  const shown = value === null ? (none ?? 'No key') : value
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={label} className={TRIGGER}>
          <span className="truncate">{shown}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className={LIST}>
        {none === undefined ? null : <DropdownMenuItem onSelect={() => onChange(null)}>{none}</DropdownMenuItem>}
        {keys.map((key) => (
          <DropdownMenuItem key={key} onSelect={() => onChange(key)}>
            {key}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** A product system at the hash and variant a source pins. */
export interface PinnedSource {
  product_system_id: string
  content_hash: string | null
  variant: string | null
}

function offeredChoices(offered: string[], chosen: string[]): string[] {
  const leading = chosen.filter((name) => !offered.includes(name))
  return [...new Set([...leading, ...offered])]
}

function readSource(report: HydratedReport, alias: string): { source: HydratedSource | null; reason: string | null } {
  const source = sourceOf(report, alias)
  if (source === undefined) return { source: null, reason: 'The block names no source.' }
  if (source.state !== 'ok' && source.state !== 'stage_missing') {
    return { source: null, reason: source.reason ?? 'The source was not read.' }
  }
  return { source, reason: null }
}

function withChoice(values: string[], name: string, on: boolean): string[] {
  if (!on) return values.filter((one) => one !== name)
  return values.includes(name) ? values : [...values, name]
}

function movedName(values: string[], from: number, to: number): string[] {
  const next = [...values]
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

function nameMark(name: string, known: string[]): string | null {
  return known.includes(name) ? null : 'not in the model'
}

function chosenLabel(value: string[], known: string[], empty: string): string {
  if (value.length === 0) return empty
  const first = value[0]
  const marked = nameMark(first, known)
  const named = marked === null ? first : `${first} (${marked})`
  if (value.length === 1) return named
  return `${named}… and ${value.length - 1} more`
}

function NamedOption({ name, mark }: { name: string; mark: string | null }) {
  return (
    <>
      <span className="truncate">{name}</span>
      {mark === null ? null : (
        <>
          {' '}
          <span className={MUTED}>{mark}</span>
        </>
      )}
    </>
  )
}

function LoadingTrigger({ label, text }: { label: string; text: string }) {
  return (
    <button type="button" aria-label={triggerName(label, text)} className={TRIGGER} disabled>
      <span className="truncate">{text}</span>
    </button>
  )
}

function VersionStages({
  pinned,
  report,
  aliases,
  at,
  found,
  label,
  children,
}: {
  pinned: PinnedSource
  report?: HydratedReport
  aliases: string[]
  at: number
  found: string[]
  label: string
  children: (stages: string[]) => ReactNode
}) {
  const holding = useHolding(pinned.product_system_id, pinned.content_hash ?? '', pinned.content_hash !== null)
  if (holding.error !== null) return <p role="alert" className="text-xs text-destructive">{holding.error.message}</p>
  if (holding.data === undefined) return <LoadingTrigger label={label} text="Loading the stages…" />
  const stages = [...found, ...holding.data.stages.filter((stage) => !found.includes(stage))]
  if (report === undefined) return <>{children(stages)}</>
  return (
    <StageSources report={report} aliases={aliases} at={at + 1} found={stages} label={label}>
      {children}
    </StageSources>
  )
}

function StageSources({
  report,
  aliases,
  at,
  found,
  label,
  children,
}: {
  report: HydratedReport
  aliases: string[]
  at: number
  found: string[]
  label: string
  children: (stages: string[]) => ReactNode
}) {
  if (at >= aliases.length) return <>{children(found)}</>
  const read = readSource(report, aliases[at])
  if (read.source === null) return <p className="text-xs text-muted-foreground">{read.reason}</p>
  return (
    <VersionStages
      pinned={{ product_system_id: read.source.product_system_id, content_hash: read.source.content_hash, variant: read.source.variant }}
      report={report}
      aliases={aliases}
      at={at}
      found={found}
      label={label}
    >
      {children}
    </VersionStages>
  )
}

function StageReading({
  report,
  alias,
  pinned,
  label,
  children,
}: {
  report?: HydratedReport
  alias?: string | string[]
  pinned?: PinnedSource
  label: string
  children: (stages: string[]) => ReactNode
}) {
  if (pinned !== undefined) {
    return (
      <VersionStages pinned={pinned} aliases={[]} at={1} found={[]} label={label}>
        {children}
      </VersionStages>
    )
  }
  if (report === undefined || alias === undefined) throw new Error('StagesPicker reads a source of the report or one pinned system')
  const aliases = [...new Set(Array.isArray(alias) ? alias : [alias])]
  return (
    <StageSources report={report} aliases={aliases} at={0} found={[]} label={label}>
      {children}
    </StageSources>
  )
}

function StageMenu({
  stages,
  value,
  onChange,
}: {
  stages: string[]
  value: string[]
  onChange: (stages: string[]) => void
}) {
  const options = offeredChoices(stages, value)
  return (
    <DropdownMenuContent align="start" className={LIST}>
      {options.length === 0 ? (
        <div className="px-1.5 py-1 text-xs text-muted-foreground">The model names no stage.</div>
      ) : (
        options.map((stage) => (
          <DropdownMenuCheckboxItem
            key={stage}
            checked={value.includes(stage)}
            onSelect={(event) => event.preventDefault()}
            onCheckedChange={(on) => onChange(withChoice(value, stage, on))}
          >
            <NamedOption name={stage} mark={nameMark(stage, stages)} />
          </DropdownMenuCheckboxItem>
        ))
      )}
    </DropdownMenuContent>
  )
}

function UnorderedStages({
  stages,
  label,
  value,
  onChange,
}: {
  stages: string[]
  label: string
  value: string[]
  onChange: (stages: string[]) => void
}) {
  const shown = chosenLabel(value, stages, 'Choose the stages')
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={triggerName(label, shown)} className={TRIGGER}>
          <span className="truncate">{shown}</span>
        </button>
      </DropdownMenuTrigger>
      <StageMenu stages={stages} value={value} onChange={onChange} />
    </DropdownMenu>
  )
}

function OrderedStages({
  stages,
  label,
  value,
  onChange,
}: {
  stages: string[]
  label: string
  value: string[]
  onChange: (stages: string[]) => void
}) {
  const shown = 'Choose the stages'
  const triggerRef = useRef<HTMLButtonElement>(null)
  const removes = useRef(new Map<string, HTMLButtonElement>())
  const pending = useRef<{ kind: 'trigger' } | { kind: 'stage'; stage: string } | null>(null)
  useEffect(() => {
    const target = pending.current
    if (target === null) return
    pending.current = null
    if (target.kind === 'trigger') triggerRef.current?.focus()
    else removes.current.get(target.stage)?.focus()
  }, [value])
  const removeAt = (at: number) => {
    const remaining = value.filter((_, index) => index !== at)
    pending.current =
      remaining.length === 0
        ? { kind: 'trigger' }
        : { kind: 'stage', stage: remaining[Math.min(at, remaining.length - 1)] }
    onChange(remaining)
  }
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            ref={triggerRef}
            type="button"
            aria-label={triggerName(label, shown)}
            className={TRIGGER}
          >
            <span className="truncate">{shown}</span>
          </button>
        </DropdownMenuTrigger>
        <StageMenu stages={stages} value={value} onChange={onChange} />
      </DropdownMenu>
      <ol className="flex min-w-0 flex-col gap-1">
        {value.map((stage, at) => (
          <StageOrderRow
            key={stage}
            stage={stage}
            at={at}
            last={at === value.length - 1}
            stages={stages}
            value={value}
            onChange={onChange}
            onRemove={() => removeAt(at)}
            registerRemove={(node) => {
              if (node === null) removes.current.delete(stage)
              else removes.current.set(stage, node)
            }}
          />
        ))}
      </ol>
    </div>
  )
}

function StageOrderRow({
  stage,
  at,
  last,
  stages,
  value,
  onChange,
  onRemove,
  registerRemove,
}: {
  stage: string
  at: number
  last: boolean
  stages: string[]
  value: string[]
  onChange: (stages: string[]) => void
  onRemove: () => void
  registerRemove: (node: HTMLButtonElement | null) => void
}) {
  const first = at === 0
  return (
          <li key={stage} className="flex min-w-0 items-center gap-1 rounded-sm border px-1.5 py-0.5 text-xs">
            <span className="flex min-w-0 flex-1 items-baseline gap-1">
              <NamedOption name={stage} mark={nameMark(stage, stages)} />
            </span>
            <span className="ml-auto flex shrink-0 items-center gap-1">
              <button
                type="button"
                className={'text-muted-foreground' + (first ? ' opacity-50' : '')}
                aria-label={`Move up ${stage}`}
                aria-disabled={first}
                onClick={() => {
                  if (!first) onChange(movedName(value, at, at - 1))
                }}
              >
                ↑
              </button>
              <button
                type="button"
                className={'text-muted-foreground' + (last ? ' opacity-50' : '')}
                aria-label={`Move down ${stage}`}
                aria-disabled={last}
                onClick={() => {
                  if (!last) onChange(movedName(value, at, at + 1))
                }}
              >
                ↓
              </button>
              <button
                ref={registerRemove}
                type="button"
                className="text-muted-foreground"
                aria-label={`Remove ${stage}`}
                onClick={onRemove}
              >
                ×
              </button>
            </span>
          </li>
  )
}

/** Several life-cycle stages of the models the named sources pin, chosen by check box in one menu. */
export function StagesPicker({
  report,
  alias,
  pinned,
  label,
  value,
  onChange,
  ordered,
  note,
}: {
  report?: HydratedReport
  alias?: string | string[]
  pinned?: PinnedSource
  label: string
  value: string[]
  onChange: (stages: string[]) => void
  ordered: boolean
  note?: (stages: string[]) => ReactNode
}) {
  return (
    <StageReading report={report} alias={alias} pinned={pinned} label={label}>
      {(stages) => {
        return (
          <div className="flex min-w-0 flex-col gap-0.5">
            {ordered ? (
              <OrderedStages stages={stages} label={label} value={value} onChange={onChange} />
            ) : (
              <UnorderedStages stages={stages} label={label} value={value} onChange={onChange} />
            )}
            {note === undefined ? null : note(stages)}
          </div>
        )
      }}
    </StageReading>
  )
}

/** One life-cycle stage of the model a source pins, or none, over the list StagesPicker reads. */
export function StagePicker({
  report,
  alias,
  label,
  none,
  value,
  onChange,
}: {
  report: HydratedReport
  alias: string
  label: string
  none?: string
  value: string | null
  onChange: (stage: string | null) => void
}) {
  return (
    <StageReading report={report} alias={alias} label={label}>
      {(stages) => {
        const options = offeredChoices(stages, value === null ? [] : [value])
        const unknown = options.filter((stage) => !stages.includes(stage))
        const known = options.filter((stage) => stages.includes(stage))
        const mark = value === null ? null : nameMark(value, stages)
        const shown = value === null ? (none ?? 'No stage') : mark === null ? value : `${value} ${mark}`
        return (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" aria-label={triggerName(label, shown)} className={TRIGGER}>
                {value === null ? (
                  <span className="truncate">{none ?? 'No stage'}</span>
                ) : (
                  <span className="flex min-w-0 items-baseline gap-1">
                    <NamedOption name={value} mark={mark} />
                  </span>
                )}
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className={LIST}>
              {unknown.map((stage) => (
                <DropdownMenuItem key={stage} onSelect={() => onChange(stage)}>
                  <NamedOption name={stage} mark={nameMark(stage, stages)} />
                </DropdownMenuItem>
              ))}
              <DropdownMenuItem onSelect={() => onChange(null)}>{none ?? 'No stage'}</DropdownMenuItem>
              {known.map((stage) => (
                <DropdownMenuItem key={stage} onSelect={() => onChange(stage)}>
                  <NamedOption name={stage} mark={null} />
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        )
      }}
    </StageReading>
  )
}

function ParameterNames({
  source,
  label,
  none,
  one,
  value,
  onChange,
}: {
  source: PinnedSource
  label: string
  none?: string
  one: boolean
  value: string[]
  onChange: (names: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const group = useId()
  const read = useParameters(source.product_system_id, source.content_hash, source.variant)
  if (read.error !== null) return <p role="alert" className="text-xs text-destructive">{read.error.message}</p>
  if (read.data === undefined) return <LoadingTrigger label={label} text="Loading the parameters…" />
  const parameters = read.data.value.parameters
  const names = parameters.map((parameter) => parameter.name)
  const unitOf = (name: string): string | null => parameters.find((parameter) => parameter.name === name)?.unit ?? null
  const unknown = value.filter((name) => !names.includes(name))
  const narrowing = parameters.filter((parameter) => matchesParameter(query, parameter)).map((parameter) => parameter.name)
  const shown = [...unknown, ...narrowing.filter((name) => !unknown.includes(name))]
  const chosen = value[0]
  const chosenUnit = chosen === undefined ? null : unitOf(chosen)
  const singleShown =
    chosen === undefined
      ? (none ?? 'Choose a parameter')
      : chosenUnit === null
        ? chosen + ' (not in the model)'
        : chosen + ' (' + chosenUnit + ')'
  if (one) {
    return (
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger asChild>
          <button type="button" aria-label={triggerName(label, singleShown)} className={TRIGGER}>
            <span className="truncate">{singleShown}</span>
          </button>
        </DialogTrigger>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Choose a parameter</DialogTitle>
            <DialogDescription>Each parameter of the source at the version it pins, with its unit.</DialogDescription>
          </DialogHeader>
          <Input
            aria-label="Filter the parameters"
            placeholder="Filter the parameters"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <ul className={LIST}>
            {none === undefined ? null : (
              <li>
                <label className="flex items-baseline gap-2 text-sm">
                  <input type="radio" name={group} checked={value.length === 0} onChange={() => onChange([])} />
                  <span>{none}</span>
                </label>
              </li>
            )}
            {shown.map((name, index) => {
              const unit = unitOf(name)
              const unitId = group + '-' + index
              return (
                <li key={name}>
                  <label className="flex items-baseline gap-2 text-sm">
                    <input
                      type="radio"
                      name={group}
                      aria-label={name}
                      aria-describedby={unit === null ? undefined : unitId}
                      checked={chosen === name}
                      onChange={() => onChange([name])}
                    />
                    <NamedOption name={name} mark={nameMark(name, names)} />
                    {unit === null ? null : <span id={unitId} className={MUTED}>{unit}</span>}
                  </label>
                </li>
              )
            })}
          </ul>
        </DialogContent>
      </Dialog>
    )
  }
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-1">
      {value.map((name) => (
        <span key={name} className="flex min-w-0 items-center gap-1 rounded-sm border px-1.5 py-0.5 text-xs">
          <NamedOption name={name} mark={nameMark(name, names)} />
          <button
            type="button"
            aria-label={'Remove ' + name}
            className="text-muted-foreground"
            onClick={() => onChange(value.filter((one) => one !== name))}
          >
            ×
          </button>
        </span>
      ))}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger asChild>
          <button type="button" aria-label={triggerName(label, 'Choose a parameter')} className={TRIGGER}>
            <span className="truncate">Choose a parameter</span>
          </button>
        </DialogTrigger>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Choose the parameters</DialogTitle>
            <DialogDescription>Each parameter of the source at the version it pins.</DialogDescription>
          </DialogHeader>
          <Input
            aria-label="Filter the parameters"
            placeholder="Filter the parameters"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <ul className={LIST}>
            {shown.map((name, index) => {
              const unit = unitOf(name)
              const unitId = group + '-' + index
              return (
                <li key={name}>
                  <label className="flex items-baseline gap-2 text-sm">
                    <input
                      type="checkbox"
                      aria-label={name}
                      aria-describedby={unit === null ? undefined : unitId}
                      checked={value.includes(name)}
                      onChange={(event) => onChange(withChoice(value, name, event.target.checked))}
                    />
                    <NamedOption name={name} mark={nameMark(name, names)} />
                    {unit === null ? null : <span id={unitId} className={MUTED}>{unit}</span>}
                  </label>
                </li>
              )
            })}
          </ul>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/** The parameter names of a source at the hash and variant it pins, narrowed by a text field. */
export function ParametersPicker({
  report,
  alias,
  pinned,
  label = 'Parameters',
  none,
  one = false,
  value,
  onChange,
}: {
  report?: HydratedReport
  alias?: string
  pinned?: PinnedSource
  label?: string
  none?: string
  one?: boolean
  value: string[]
  onChange: (names: string[]) => void
}) {
  if (pinned !== undefined) return <ParameterNames source={pinned} label={label} none={none} one={one} value={value} onChange={onChange} />
  if (report === undefined || alias === undefined) throw new Error('ParametersPicker reads a source of the report or one pinned system')
  const read = readSource(report, alias)
  if (read.source === null) return <p className="text-xs text-muted-foreground">{read.reason}</p>
  return <ParameterNames source={read.source} label={label} none={none} one={one} value={value} onChange={onChange} />
}

/**
 * The image of one block of a report, posted with the base the version on screen stands at: a PNG
 * or a JPEG of at most 10 MB, under the words the server answers a refusal with.
 */
export function UploadImage({ report, blockId }: { report: HydratedReport; blockId: string }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const upload = (file: File) =>
    write.mutate(() => api.uploadReportImage(report.document.id, blockId, file, { base: report.seq, actor }))
  return (
    <div className="flex min-w-0 flex-col gap-1 text-xs">
      <label className="flex min-w-0 flex-col gap-1">
        <span className="text-muted-foreground">Upload image</span>
        <input
          type="file"
          accept="image/png,image/jpeg"
          className="text-xs"
          disabled={unnamed || write.isPending}
          onChange={(event) => {
            const file = event.target.files?.[0]
            if (file !== undefined) upload(file)
          }}
        />
      </label>
      <p className="text-muted-foreground">A PNG or a JPEG of at most 10 MB.</p>
      {write.error === null ? null : (
        <p role="alert" className="text-destructive">
          {write.error.message}
        </p>
      )}
    </div>
  )
}
