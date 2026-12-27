import { Copy } from 'lucide-react'
import { useState } from 'react'
import { useParameters, useValidation } from '@/api/queries'
import type { CaseRow, Override, Parameter, ProductSystem } from '@/api/types'
import { useAddress } from '@/lib/address'
import { breakable } from '@/lib/breakable'
import { formatAmount, shortHash } from '@/lib/format'
import { entityName } from '@/lib/names'
import { describeUncertainty } from '@/lib/uncertainty'
import { RequestAction } from '@/requests/RequestAction'
import { DataTable, type Column } from '@/window/DataTable'
import { EditorHeader } from '@/window/EditorHeader'
import { FilterField } from '@/window/FilterField'
import { IconButton } from '@/window/IconButton'
import { PinnedPage } from '@/window/PinnedPage'
import { Section } from '@/window/Section'
import { matchesParameter } from './parameterSearch'
import type { SystemView } from './SystemEditor'

const inputColumns: Column<Parameter>[] = [
  {
    key: 'name',
    header: 'Name',
    render: (p) => <span className="@lg:[&_wbr]:hidden">{breakable(p.name)}</span>,
  },
  { key: 'value', header: 'Value', align: 'right', render: (p) => (p.value === null ? '' : formatAmount(p.value)) },
  { key: 'unit', header: 'Unit', width: 'content', render: (p) => p.unit },
  {
    key: 'uncertainty',
    header: 'Uncertainty',
    width: 'content',
    folds: 'line',
    render: (p) => describeUncertainty(p.uncertainty, p.unit),
  },
  {
    key: 'description',
    header: 'Description',
    folds: 'line',
    clamp: true,
    toggles: true,
    render: (p) => p.description,
  },
]

function dependentColumns(values: Record<string, number>): Column<Parameter>[] {
  return [
    {
      key: 'name',
      header: 'Name',
      render: (p) => <span className="@lg:[&_wbr]:hidden">{breakable(p.name)}</span>,
    },
    {
      key: 'formula',
      header: 'Formula',
      folds: 'block',
      render: (p) => (
        <span className="flex min-w-0 items-start gap-1">
          <code className="bg-chrome rounded-sm px-1">{breakable(p.formula ?? '')}</code>
          <IconButton
            label="Copy the formula"
            onClick={() => void navigator.clipboard.writeText(p.formula ?? '')}
          >
            <Copy className="size-3.5" />
          </IconButton>
        </span>
      ),
    },
    { key: 'value', header: 'Value', align: 'right', render: (p) => (values[p.name] === undefined ? '' : formatAmount(values[p.name])) },
    { key: 'unit', header: 'Unit', width: 'content', render: (p) => p.unit },
    {
      key: 'description',
      header: 'Description',
      folds: 'line',
      clamp: true,
      toggles: true,
      render: (p) => p.description,
    },
  ]
}

function describeOverride(system: ProductSystem, o: Override): string {
  if (o.kind === 'parameter') return `parameter ${o.name} = ${formatAmount(o.value)}`
  const label = entityName(system, 'exchange', o.exchange_id)
  if (o.amount !== null) return `${label}: amount ${formatAmount(o.amount)}`
  if (o.multiplier !== null) return `${label}: × ${formatAmount(o.multiplier)}`
  const supplier = o.name ?? (o.input?.kind === 'background' ? o.input.id : (o.input?.code ?? ''))
  return `${label}: input ${supplier}`
}

export function ParametersPage({ view }: { view: SystemView }) {
  const { id, system } = view
  const read = useParameters(id, view.version, view.state?.name ?? null)
  const validation = useValidation(id, view.version === null)
  const address = useAddress()
  const query = address.read('q')
  const [open, setOpen] = useState<Set<string>>(new Set())
  const scenarioCase = validation.data?.value.cases.find((c) => c.id === 'scenarios_current')
  const behind = new Set(scenarioCase && !scenarioCase.passed && scenarioCase.detail ? scenarioCase.detail.split(', ') : [])
  const key = (s: string) => `system:${id}:${s}`
  const action = (entity: 'parameter' | 'case' | 'scenario', entityId?: string) => (view.version ? undefined : <RequestAction systemId={id} entity={entity} entityId={entityId} />)
  const space = read.data?.value
  const matrix = space?.matrix ?? { cases: [], rows: [] }
  const loading = read.isPending && !read.error
  const searching = query !== ''
  const parameters = space?.parameters ?? []
  const inputs = parameters.filter((p) => p.formula === null)
  const dependents = parameters.filter((p) => p.formula !== null)
  const shownInputs = searching ? inputs.filter((p) => matchesParameter(query, p)) : inputs
  const shownDependents = searching ? dependents.filter((p) => matchesParameter(query, p)) : dependents
  const named = new Map(parameters.map((p) => [p.name, p]))
  const shownCases = searching
    ? matrix.rows.filter((row) => {
        const parameter = named.get(row.parameter)
        return parameter !== undefined && matchesParameter(query, parameter)
      })
    : matrix.rows
  const shownNames = [...shownInputs, ...shownDependents].map((p) => p.name)
  const allOpen = shownNames.length > 0 && shownNames.every((name) => open.has(name))
  const count = searching
    ? `${shownInputs.length} of ${inputs.length} inputs · ${shownDependents.length} of ${dependents.length} dependent · ${shownCases.length} of ${matrix.rows.length} in cases`
    : `${inputs.length} inputs · ${dependents.length} dependent · ${matrix.rows.length} in cases`
  const toggleRow = (name: string) =>
    setOpen((seen) => {
      const next = new Set(seen)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })
  const toggleAll = () =>
    setOpen((seen) => {
      const next = new Set(seen)
      for (const name of shownNames) {
        if (allOpen) next.delete(name)
        else next.add(name)
      }
      return next
    })
  return (
    <>
      <EditorHeader icon="parameter" page="Parameters" entity={system.name} state={view.state} />
      <PinnedPage
        bar={
          <div className="flex flex-wrap items-center gap-2 px-4 pb-2">
            <FilterField
              id="parameters-search"
              label="Search the parameters"
              placeholder="Search names, formulas and descriptions…"
              value={query}
              onChange={(value) => address.write({ q: value })}
              className="min-w-0 flex-1 basis-60"
            />
            <span className="text-xs text-muted-foreground">{count}</span>
            <button type="button" className="text-xs text-accent" onClick={toggleAll}>
              {allOpen ? 'Close all' : 'Open all'}
            </button>
          </div>
        }
      >
        {read.error ? <p className="px-4 text-destructive">{read.error.message}</p> : null}
        <Section title="Input parameters" sectionKey={key('input-parameters')} actions={action('parameter', 'Input parameters')}>
          {loading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : (
            <DataTable
              columns={inputColumns}
              rows={shownInputs}
              rowKey={(p) => p.name}
              empty={searching ? 'No input parameter matches.' : 'No literal parameter.'}
              unfoldAt="lg"
              open={open}
              onToggle={toggleRow}
            />
          )}
        </Section>
        <Section title="Dependent parameters" sectionKey={key('dependent-parameters')} actions={action('parameter', 'Dependent parameters')}>
          {loading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : (
            <DataTable
              columns={dependentColumns(space?.values ?? {})}
              rows={shownDependents}
              rowKey={(p) => p.name}
              empty={searching ? 'No dependent parameter matches.' : 'No formula parameter.'}
              unfoldAt="lg"
              open={open}
              onToggle={toggleRow}
            />
          )}
        </Section>
        <Section title="Cases" sectionKey={key('cases')} actions={action('case', 'Cases')}>
          {loading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : (
            <DataTable
              columns={[
                { key: 'parameter', header: 'Parameter', render: (r: CaseRow) => r.parameter },
                ...matrix.cases.map((name, i) => ({ key: name, header: name, align: 'right' as const, render: (r: CaseRow) => (r.values[i] === null || r.values[i] === undefined ? '' : formatAmount(r.values[i]!)) })),
              ]}
              rows={shownCases}
              rowKey={(r) => r.parameter}
              empty={searching ? 'No case row matches.' : 'No case.'}
            />
          )}
        </Section>
        <Section title="Scenarios" sectionKey={key('scenarios')} actions={action('scenario', 'Scenarios')}>
          {system.scenarios.length === 0 ? <p className="text-muted-foreground">No scenario.</p> : null}
          {system.scenarios.map((s) => (
            <div key={s.name} className="mb-2">
              <div className="font-semibold">
                {s.name} <span className="font-normal text-muted-foreground">{s.description}</span> <span className="font-normal text-muted-foreground">base {shortHash(s.base_hash)}</span>
                {behind.has(s.name) ? <span className="ml-2 font-normal text-destructive">behind the base: rebase_scenario</span> : null}
              </div>
              <ul className="list-disc pl-5">
                {s.overrides.map((o, i) => (
                  <li key={i}>{describeOverride(system, o)}</li>
                ))}
              </ul>
            </div>
          ))}
        </Section>
      </PinnedPage>
    </>
  )
}
