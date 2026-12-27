import { useContributions } from '@/api/queries'
import type { Hotspot } from '@/api/types'
import { categoryLabel, cutNotice, formatAgo, formatAmount, formatShare, methodById } from '@/lib/format'
import { DIRECT_SHARE, DIRECT_TOP_LINE } from '@/lib/shares'
import { RequestAction } from '@/requests/RequestAction'
import { DataTable, type Column } from '@/window/DataTable'
import { EditorHeader } from '@/window/EditorHeader'
import { FieldGrid, PENDING } from '@/window/FieldGrid'
import { Hint } from '@/window/Hint'
import { Section } from '@/window/Section'
import { BarChart } from './figures/BarChart'
import { demandOf } from './params'
import { ranMonteCarlo, targetOf } from './recorded'
import type { Result } from './ResultsEditor'

export function GeneralPage({ result }: { result: Result }) {
  const { id, params, hash, system, impact, root, stale, waiting, state, variant } = result
  const scores = impact.data?.value.scores
  const first = scores?.[0]
  const methods = impact.data?.value.methods
  const firstMethod = first === undefined || methods === undefined ? undefined : methodById(methods, first.method_id)
  const top = useContributions(id, hash, { by: 'process', method_id: first?.method_id, top_n: 5, demand: demandOf(params!, root), ...(variant !== null ? { variant } : {}) }, first !== undefined && !stale)
  const cut = top.data === undefined ? null : cutNotice(top.data.value.cut, top.data.value.total.value, 'process', 5)
  const rootProcess = system?.processes.find((p) => p.code === root)
  const action = <RequestAction systemId={id} entity="product_system" entityId={id} />
  const columns: Column<Hotspot>[] = [
    { key: 'process', header: 'Process', render: (h) => (h.location ? `${h.name} · ${h.location}` : h.name) },
    { key: 'result', header: 'Result', align: 'right', render: (h) => formatAmount(h.score) },
    { key: 'unit', header: 'Unit', render: () => first?.unit ?? '' },
    { key: 'share', header: DIRECT_SHARE, align: 'right', render: (h) => formatShare(h.fraction) },
  ]
  return (
    <>
      <EditorHeader icon="result" page="General information" entity={system?.name ?? ''} state={state} />
      <Section title="General information" sectionKey={`results:${id}:general`} actions={action}>
        <FieldGrid
          rows={[
            { label: 'Product system', value: system === undefined ? PENDING : system.name },
            { label: 'Reference process', value: system === undefined ? PENDING : rootProcess?.name ?? root },
            { label: 'Target amount', value: impact.isPending ? PENDING : targetOf(impact.data?.value.demand, system) },
            { label: 'Impact assessment method', value: params?.impact_method ?? (impact.isPending ? PENDING : firstMethod?.spec) },
            {
              label: 'Scored on',
              value: state === null ? 'base values' : `${state.kind} ${state.name}`,
            },
            ...(params?.variants.length
              ? [
                  {
                    label: 'Compared with',
                    value: (
                      <span className="flex flex-wrap gap-2">
                        {params.variants.map((variant) => (
                          <span key={variant}>{variant}</span>
                        ))}
                      </span>
                    ),
                  },
                ]
              : []),
            ...(result.call ? [{ label: 'Calculated by', value: `${result.call.origin === 'view' ? 'you' : result.call.agent}, ${formatAgo(result.call.started_at)}` }] : []),
          ]}
        />
        {result.call && ranMonteCarlo(result.call) ? <p className="pt-2 text-xs text-muted-foreground">This call also ran a Monte Carlo simulation; this page shows its deterministic result.</p> : null}
      </Section>
      <Section title="Top 5 direct contributions to impact category results - overview" sectionKey={`results:${id}:top5`} actions={action}>
        {first && top.data ? (
          <>
            <BarChart rows={(top.data.value.processes ?? []).map((h) => ({ label: h.location ? `${h.name} · ${h.location}` : h.name, value: h.score, share: h.fraction }))} unit={first.unit} />
            <div className="pt-3">
              <DataTable columns={columns} rows={top.data.value.processes ?? []} rowKey={(h) => `${h.rank}`} />
              <p className="pt-1 text-xs text-muted-foreground">{DIRECT_TOP_LINE}</p>
              {cut ? <p className="pt-1 text-xs text-muted-foreground">{cut}</p> : null}
              <Hint of={top.data} />
            </div>
          </>
        ) : top.error ? (
          <p className="text-muted-foreground">{top.error.message}</p>
        ) : impact.error ? null : (
          <p className="text-muted-foreground">{waiting}</p>
        )}
        {firstMethod ? <p className="pt-1 text-xs text-muted-foreground">{categoryLabel(firstMethod)}</p> : null}
      </Section>
    </>
  )
}
