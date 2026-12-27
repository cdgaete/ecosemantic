import { useState } from 'react'
import { useContributions } from '@/api/queries'
import { useCategory } from '@/lib/address'
import type { BackgroundRef, ContributionResult, ForegroundRef, LinkedProcessRef, StageInput } from '@/api/types'
import { categoryLabel, formatAmount, formatShare, methodById } from '@/lib/format'
import { paths } from '@/lib/paths'
import { AVOIDED_LINE, OWN_LINE, OWN_SHARE } from '@/lib/shares'
import { stageColour, stageNames } from '@/lib/stageColours'
import { RequestAction } from '@/requests/RequestAction'
import { DataTable, type Column, type SummaryRow } from '@/window/DataTable'
import { DetailLink } from '@/window/DetailLink'
import { EditorHeader } from '@/window/EditorHeader'
import { Hint } from '@/window/Hint'
import { Section } from '@/window/Section'
import { demandOf } from './params'
import type { Result } from './ResultsEditor'

interface Row {
  key: string
  depth: number
  swatch: string | null
  name: string
  location: string | null
  share: number | null
  score: number
  href?: string | null
  takenBy?: { name: string; href: string | null } | null
}

type Ref = BackgroundRef | ForegroundRef | LinkedProcessRef

function refKey(ref: Ref): string {
  if (ref.kind === 'linked') return `linked:${ref.product_system_id}:${ref.at_hash}:${ref.code}`
  if (ref.kind === 'background') return `background:${ref.database}:${ref.id}`
  return `foreground:${ref.code}`
}

function refHref(ref: Ref, systemId: string): string | null {
  if (ref.kind === 'foreground') return paths.process(systemId, ref.code)
  if (ref.kind === 'background') return paths.dataset(systemId, ref.database, ref.id)
  return null
}

function inputRow(input: StageInput, key: string, systemId: string): Row {
  return {
    key,
    depth: 2,
    swatch: null,
    name: input.name,
    location: input.location,
    href: input.ref === null ? null : refHref(input.ref, systemId),
    share: input.fraction,
    score: input.score,
  }
}

function rowsOf(answer: ContributionResult, names: string[], systemId: string): Row[] {
  const rows: Row[] = []
  const stages = answer.stages ?? []
  for (const part of stages) {
    const stage = part.stage
    rows.push({
      key: `stage:${stage ?? ''}`,
      depth: 0,
      swatch: stageColour(names, stage),
      name: stage ?? 'no stage',
      location: null,
      share: part.fraction,
      score: part.score,
    })
    for (const process of part.processes) {
      const base = refKey(process.ref)
      rows.push({
        key: `process:${base}`,
        depth: 1,
        swatch: null,
        name: process.name,
        location: process.location,
        href: refHref(process.ref, systemId),
        share: process.fraction,
        score: process.score,
      })
      rows.push({
        key: `direct:${base}`,
        depth: 2,
        swatch: null,
        name: 'direct',
        location: null,
        share: null,
        score: process.direct,
      })
      process.inputs.forEach((input, at) => rows.push(inputRow(input, `input:${base}:${at}`, systemId)))
    }
  }
  const avoided = answer.avoided_products ?? []
  if (avoided.length > 0) {
    const neutral = stageColour([], null)
    if (answer.without_avoided !== undefined && answer.without_avoided !== null) {
      rows.push({
        key: 'without-avoided',
        depth: 0,
        swatch: null,
        name: 'Without avoided products',
        location: null,
        share: 1,
        score: answer.without_avoided.value,
      })
    }
    if (answer.avoided_total !== undefined) {
      rows.push({
        key: 'avoided-products',
        depth: 0,
        swatch: neutral,
        name: 'Avoided products',
        location: null,
        share: null,
        score: answer.avoided_total.value,
      })
    }
    avoided.forEach((one, at) =>
      rows.push({
        key: `avoided:${at}:${one.exchange_id}`,
        depth: 1,
        swatch: neutral,
        name: one.name,
        location: one.location,
        href: refHref(one.ref, systemId),
        share: null,
        score: one.score,
        takenBy: { name: one.taken_by_name, href: refHref(one.taken_by, systemId) },
      }),
    )
  }
  return rows
}

function Part({ row }: { row: Row }) {
  const name =
    row.href === undefined || row.href === null ? (
      row.name
    ) : (
      <DetailLink to={row.href} className="hover:underline">
        {row.name}
      </DetailLink>
    )
  return (
    <span className="inline-flex min-w-0 items-baseline gap-1.5" style={{ paddingLeft: row.depth * 16 }}>
      {row.swatch === null ? null : <span aria-hidden="true" className="size-2.5 shrink-0 self-center rounded-full" style={{ backgroundColor: row.swatch }} />}
      <span className={row.depth === 0 ? 'min-w-0 break-words font-medium' : 'min-w-0 break-words'}>
        {name}
        {row.location === null ? null : <span className="text-xs text-muted-foreground">{' · '}{row.location}</span>}
        {row.takenBy === undefined || row.takenBy === null ? null : (
          <span className="text-xs text-muted-foreground">
            {' · taken by '}
            {row.takenBy.href === null ? (
              row.takenBy.name
            ) : (
              <DetailLink to={row.takenBy.href} className="hover:underline">
                {row.takenBy.name}
              </DetailLink>
            )}
          </span>
        )}
      </span>
    </span>
  )
}

export function StagesPage({ result }: { result: Result }) {
  const { id, params, system, impact, hash, root, stale, waiting, state, variant } = result
  const scores = impact.data?.value.scores ?? []
  const methods = impact.data?.value.methods ?? []
  const { chosen, choose } = useCategory(scores, id, (category) => category.value)
  const [cutoff, setCutoff] = useState(1)
  const split = useContributions(id, hash, { by: 'stage', method_id: chosen?.method_id, cutoff: cutoff / 100, demand: demandOf(params!, root), ...(variant !== null ? { variant } : {}) }, chosen !== undefined && !stale)
  const answer = split.data?.value
  const total = answer?.total
  const unit = total?.unit ?? chosen?.unit ?? ''
  const names = answer === undefined ? [] : stageNames(answer)
  const rows = answer === undefined ? [] : rowsOf(answer, names, id)
  const avoided = answer?.avoided_products ?? []
  const columns: Column<Row>[] = [
    { key: 'share', header: OWN_SHARE, align: 'right', render: (row) => formatShare(row.share) },
    { key: 'part', header: 'Part', width: 'rest', render: (row) => <Part row={row} /> },
    { key: 'score', header: 'Result', unit: unit || undefined, align: 'right', render: (row) => formatAmount(row.score) },
  ]
  const summary: SummaryRow[] =
    total === undefined
      ? []
      : [{ key: 'total', className: 'font-medium', cells: { share: formatShare(total.value === 0 || avoided.length > 0 ? null : 1), part: 'Total', score: formatAmount(total.value) } }]
  return (
    <>
      <EditorHeader icon="result" page="By stage" entity={system?.name ?? ''} state={state} />
      <Section
        title="Stage contributions"
        sectionKey={`results:${id}:stages`}
        actions={<RequestAction systemId={id} entity="product_system" entityId={id} />}
        controls={
          <div className="flex flex-wrap items-center gap-3 pb-2 text-xs">
            <label className="flex min-w-0 max-w-full items-center gap-1">
              Impact category
              <select id="stages-category" className="min-w-0 max-w-full rounded-sm border bg-background px-1" value={chosen?.method_id ?? ''} onChange={(e) => choose(e.target.value)}>
                {scores.map((s) => (
                  <option key={s.method_id} value={s.method_id}>
                    {categoryLabel(methodById(methods, s.method_id))}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-1">
              Don't show &lt; <input id="stages-cutoff" type="number" min="0" max="100" step="0.5" className="w-14 rounded-sm border bg-background px-1 text-right" value={cutoff} onChange={(e) => setCutoff(Number(e.target.value))} /> %
            </label>
          </div>
        }
      >
        {split.error ? <p className="text-destructive">{split.error.message}</p> : null}
        <DataTable
          columns={columns}
          rows={rows}
          rowKey={(row) => row.key}
          rowClassName={(row) => (row.depth === 0 ? 'bg-chrome/60 font-medium' : '')}
          summary={summary}
          empty={split.data ? 'No stage holds a part of this score.' : (split.error?.message ?? waiting)}
        />
        <p className="pt-1 text-xs text-muted-foreground">{avoided.length > 0 ? AVOIDED_LINE : OWN_LINE}</p>
        <Hint of={split.data} />
      </Section>
    </>
  )
}
