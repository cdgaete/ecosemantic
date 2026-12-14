import { useState, type ReactNode } from 'react'
import { api } from '@/api/client'
import { useReportWrite, useSystem, useSystems } from '@/api/queries'
import type {
  HydratedReport,
  HydratedSource,
  Json,
  ProductSystem,
  ReportDocument,
  ReportWritten,
  SourceRef,
  SourceState,
} from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDraft } from '@/editors/reports/drafts'
import { Choice, type ChoiceOption } from '@/editors/reports/pickers'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { useUndo } from '@/editors/reports/undo'
import { said } from '@/lib/format'
import { useIdentity } from '@/window/identity'

const ROW = 'grid grid-cols-[80px_minmax(0,1fr)] items-start gap-2 text-sm'
const FIELD = 'h-7'
const BUTTONS = 'flex flex-wrap items-center gap-2'

type Tone = 'success' | 'warning' | 'destructive'

const STATE_TONE: Record<SourceState, Tone> = {
  ok: 'success',
  system_missing: 'destructive',
  version_missing: 'destructive',
  variant_missing: 'warning',
  variant_stale: 'warning',
  link_missing: 'warning',
  link_invalid: 'destructive',
  database_missing: 'destructive',
  other_build: 'warning',
  no_reference_process: 'warning',
}

interface MetadataRow {
  key: string
  value: Json
  text: string
  edited: boolean
}

interface SourceFields {
  quantity: number
  variant: string
  role: string
  metadata: MetadataRow[]
}

/** A value of the source's metadata as the report's answer holds it, a list or a mapping read key by key. */
function printed(value: Json): string {
  if (Array.isArray(value)) return '[' + value.map(printed).join(', ') + ']'
  if (value !== null && typeof value === 'object') {
    return '{' + Object.entries(value).map(([key, one]) => key + ': ' + printed(one)).join(', ') + '}'
  }
  return String(value)
}

function fieldsOf(source: HydratedSource): SourceFields {
  return {
    quantity: source.quantity,
    variant: source.variant ?? '',
    role: source.role ?? '',
    metadata: Object.entries(source.metadata).map(([key, value]) => ({ key, value, text: printed(value), edited: false })),
  }
}

/** The metadata a source writes: a value the person did not type is the one the answer holds, whatever its kind. */
function metadataOf(rows: MetadataRow[]): Record<string, Json> {
  const held: Record<string, Json> = {}
  for (const row of rows) held[row.key] = row.edited ? row.text : row.value
  return held
}

function whole(fields: SourceFields): boolean {
  const keys = fields.metadata.map((row) => row.key.trim())
  return Number.isFinite(fields.quantity) && keys.every((key) => key !== '') && new Set(keys).size === keys.length
}

/** The case and the scenarios a system names, after the base case a source stands at whatever its system holds. */
function casesOf(system: ProductSystem | undefined): ChoiceOption<string>[] {
  const options: ChoiceOption<string>[] = [{ value: '', label: 'base' }]
  if (system === undefined) return options
  for (const one of system.cases) options.push({ value: one.name, label: one.name })
  for (const one of system.scenarios) options.push({ value: one.name, label: one.name })
  return options
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className={ROW}>
      <span className="pt-1 text-muted-foreground">{label}</span>
      <div className="flex min-w-0 flex-wrap items-center gap-1">{children}</div>
    </div>
  )
}

function SourceHead({ source }: { source: HydratedSource }) {
  return (
    <div className="flex flex-col gap-0.5">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="font-medium">{source.label}</span>
        <span className="truncate text-xs text-muted-foreground">{source.alias}</span>
        <Badge variant={STATE_TONE[source.state]}>{source.state}</Badge>
      </div>
      <p className="flex flex-wrap gap-x-2 text-xs text-muted-foreground">
        <span>{source.current ? 'at the hash its system holds now' : 'pinned at an earlier hash'}</span>
        <span className="[overflow-wrap:anywhere]" title={source.content_hash}>
          {source.short_hash}
        </span>
      </p>
      {source.reason === null ? null : <p className="text-xs text-warning">{source.reason}</p>}
    </div>
  )
}

function MetadataRows({ rows, onChange }: { rows: MetadataRow[]; onChange: (rows: MetadataRow[]) => void }) {
  const setRow = (at: number, patch: Partial<MetadataRow>) =>
    onChange(rows.map((row, index) => (index === at ? { ...row, ...patch } : row)))
  return (
    <div className="flex min-w-0 flex-col gap-1">
      {rows.map((row, at) => (
        <div key={at} className="flex min-w-0 items-center gap-1">
          <Input aria-label="Metadata key" className={FIELD} value={row.key} onChange={(event) => setRow(at, { key: event.target.value })} />
          <Input
            aria-label="Metadata value"
            className={FIELD}
            value={row.text}
            onChange={(event) => setRow(at, { text: event.target.value, edited: true })}
          />
          <Button
            type="button"
            size="sm"
            variant="ghost"
            aria-label="Remove the metadata row"
            onClick={() => onChange(rows.filter((_, index) => index !== at))}
          >
            Remove
          </Button>
        </div>
      ))}
      <Button
        type="button"
        size="sm"
        variant="outline"
        className={FIELD}
        onClick={() => onChange([...rows, { key: '', value: '', text: '', edited: true }])}
      >
        Add a metadata row
      </Button>
    </div>
  )
}

function SourceRow({ report, source }: { report: HydratedReport; source: HydratedSource }) {
  const { actor, unnamed } = useIdentity()
  const draft = useDraft(fieldsOf(source), report.seq)
  const fields = draft.draft
  const apply = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const rebase = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const remove = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const undo = useUndo()
  const system = useSystem(source.product_system_id)
  const save = () =>
    apply.mutate(() =>
      api.changeReportSource(report.document.id, source.alias, {
        actor,
        base: report.seq,
        quantity: fields.quantity,
        variant: fields.variant === '' ? null : fields.variant,
        role: fields.role.trim() === '' ? null : fields.role.trim(),
        metadata: metadataOf(fields.metadata),
      }),
    )
  const again = () =>
    rebase.mutate(() => api.rebaseReportSources(report.document.id, { actor, base: report.seq, alias: source.alias }))
  const drop = () =>
    remove
      .mutateAsync(() => api.removeReportSource(report.document.id, source.alias, { actor, base: report.seq }))
      .then(
        (written) =>
          undo(report.document.id, { base: written.logged.seq, seq: written.logged.seq - 1 }, 'Removed the source ' + source.alias),
        () => undefined,
      )
  return (
    <li className="flex flex-col gap-1 border-b py-2">
      <SourceHead source={source} />
      {draft.moved === null ? null : <MovedNotice what="source" onKeep={draft.keepMine} onTake={draft.takeCurrent} />}
      <Row label="Quantity">
        <Input
          type="number"
          aria-label={'Quantity of ' + source.alias}
          className={FIELD + ' w-24'}
          value={fields.quantity}
          onChange={(event) => draft.set({ quantity: event.target.valueAsNumber })}
        />
      </Row>
      <Row label="Case">
        <Choice
          label={'Case of ' + source.alias}
          value={fields.variant}
          options={casesOf(system.data?.value)}
          onChange={(variant) => draft.set({ variant })}
        />
      </Row>
      <Row label="Role">
        <Input
          aria-label={'Role of ' + source.alias}
          className={FIELD}
          value={fields.role}
          onChange={(event) => draft.set({ role: event.target.value })}
        />
      </Row>
      <Row label="Metadata">
        <MetadataRows rows={fields.metadata} onChange={(metadata) => draft.set({ metadata })} />
      </Row>
      <div className={BUTTONS}>
        <Button type="button" size="sm" onClick={save} disabled={apply.isPending || unnamed || draft.moved !== null || !whole(fields)}>
          Apply
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={draft.reset}>
          Reset
        </Button>
        {source.current && source.state === 'ok' ? null : (
          <Button type="button" size="sm" variant="outline" onClick={again} disabled={rebase.isPending || unnamed}>
            Rebase
          </Button>
        )}
        <Button type="button" size="sm" variant="outline" onClick={drop} disabled={remove.isPending || unnamed}>
          Remove
        </Button>
        {remove.error === null ? null : <span className="text-xs text-destructive">{remove.error.message}</span>}
      </div>
      {apply.error === null ? null : <p className="text-xs text-destructive">{apply.error.message}</p>}
      {rebase.error === null ? null : <p className="text-xs text-destructive">{rebase.error.message}</p>}
      {system.error === null ? null : <p className="text-xs text-destructive">{system.error.message}</p>}
    </li>
  )
}

function AddSource({ report }: { report: HydratedReport }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const systems = useSystems()
  const [systemId, setSystemId] = useState('')
  const [alias, setAlias] = useState('')
  const [variant, setVariant] = useState('')
  const [quantity, setQuantity] = useState(1)
  const [role, setRole] = useState('')
  const listed = systems.data?.value ?? []
  const chosen = listed.find((one) => one.id === systemId)
  const read = useSystem(systemId, chosen !== undefined)
  const proposed = chosen === undefined ? '' : 's_' + chosen.id.replaceAll('-', '').slice(0, 8)
  const named = alias.trim() === '' ? proposed : alias.trim()
  const source = (): SourceRef => ({
    alias: named,
    product_system_id: chosen === undefined ? '' : chosen.id,
    content_hash: chosen === undefined ? null : chosen.hash,
    variant: variant === '' ? null : variant,
    quantity,
    role: role.trim() === '' ? null : role.trim(),
    metadata: {},
  })
  const add = () => {
    if (chosen === undefined) return
    write.mutate(() => api.addReportSource(report.document.id, { actor, base: report.seq, source: source() }))
  }
  const options: ChoiceOption<string>[] = [
    { value: '', label: 'one this store holds' },
    ...listed.map((one) => ({ value: one.id, label: one.name })),
  ]
  return (
    <section aria-label="Add a source" className="flex min-w-0 flex-col gap-2 pt-2">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Add a source</p>
      <Row label="Product system">
        <Choice label="Product system" value={systemId} options={options} onChange={setSystemId} />
      </Row>
      <Row label="Alias">
        <Input
          aria-label="Alias"
          className={FIELD}
          value={alias}
          placeholder={proposed}
          onChange={(event) => setAlias(event.target.value)}
        />
      </Row>
      <Row label="Case">
        <Choice label="Case" value={variant} options={casesOf(read.data?.value)} onChange={setVariant} />
      </Row>
      <Row label="Quantity">
        <Input
          type="number"
          aria-label="Quantity"
          className={FIELD + ' w-24'}
          value={quantity}
          onChange={(event) => setQuantity(event.target.valueAsNumber)}
        />
      </Row>
      <Row label="Role">
        <Input aria-label="Role" className={FIELD} value={role} onChange={(event) => setRole(event.target.value)} />
      </Row>
      <div className={BUTTONS}>
        <Button type="button" size="sm" onClick={add} disabled={write.isPending || unnamed || chosen === undefined}>
          Add the source
        </Button>
        <span className="text-xs text-muted-foreground">It is pinned at the hash its system holds now.</span>
      </div>
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
      {systems.error === null ? null : <p className="text-xs text-destructive">{systems.error.message}</p>}
      {read.error === null ? null : <p className="text-xs text-destructive">{read.error.message}</p>}
    </section>
  )
}

/**
 * The sources a report pins, drawn in the side panel of the edit view: each by its label, its state
 * and the hash it is pinned at, with the fields a person changes over the version on screen; the
 * rebase of one or of every stale source; the remove that offers Undo; and a source to add.
 */
export function SourcesPanel({ report }: { report: HydratedReport }) {
  const { actor, unnamed } = useIdentity()
  const rebase = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const stale = report.sources.filter((source) => !source.current || source.state !== 'ok')
  return (
    <section aria-label="Settings" className="flex min-w-0 flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{'Sources (' + report.sources.length + ')'}</p>
        {stale.length === 0 ? null : (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={rebase.isPending || unnamed}
            onClick={() => rebase.mutate(() => api.rebaseReportSources(report.document.id, { actor, base: report.seq }))}
          >
            Rebase all
          </Button>
        )}
      </div>
      {stale.length === 0 ? null : (
        <p className="text-xs text-muted-foreground">
          {said(stale.length, 'source is', 'sources are')} pinned at a hash its system has moved past, or in a state it cannot be read in.
        </p>
      )}
      {rebase.error === null ? null : <p className="text-xs text-destructive">{rebase.error.message}</p>}
      <ul className="flex flex-col">
        {report.sources.map((source) => (
          <SourceRow key={source.alias} report={report} source={source} />
        ))}
      </ul>
      <AddSource report={report} />
    </section>
  )
}

