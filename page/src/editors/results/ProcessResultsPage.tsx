import { useState } from 'react'
import { useContributions } from '@/api/queries'
import { useCategory } from '@/lib/address'
import type { Hotspot } from '@/api/types'
import { categoryLabel, cutNotice, formatAmount, formatShare, methodById } from '@/lib/format'
import { DIRECT_LINE, DIRECT_SHARE } from '@/lib/shares'
import { RequestAction } from '@/requests/RequestAction'
import { DataTable, type Column, type SummaryRow } from '@/window/DataTable'
import { EditorHeader } from '@/window/EditorHeader'
import { Hint } from '@/window/Hint'
import { Section } from '@/window/Section'
import { demandOf } from './params'
import type { Result } from './ResultsEditor'

export function ProcessResultsPage({ result }: { result: Result }) {
  const { id, params, system, impact, state, variant } = result
  const scores = impact.data?.value.scores ?? []
  const methods = impact.data?.value.methods ?? []
  const { chosen, choose } = useCategory(scores, id, (category) => category.value)
  const [cutoff, setCutoff] = useState(1)
  const [topText, setTopText] = useState('50')
  const [topN, setTopN] = useState(50)
  const parts = useContributions(id, result.hash, { by: 'process', method_id: chosen?.method_id, top_n: topN, cutoff: cutoff / 100, demand: demandOf(params!, result.root), ...(variant !== null ? { variant } : {}) }, chosen !== undefined && !result.stale)
  const answer = parts.data?.value
  const total = answer?.total
  const cut = answer?.cut
  const unit = total?.unit ?? chosen?.unit ?? ''
  const columns: Column<Hotspot>[] = [
    { key: 'share', header: DIRECT_SHARE, align: 'right', render: (h) => formatShare(h.fraction) },
    { key: 'process', header: 'Process', render: (h) => h.name },
    { key: 'location', header: 'Location', width: 'content', folds: true, render: (h) => h.location ?? '' },
    { key: 'product', header: 'Reference product', folds: true, render: (h) => h.reference_product },
    { key: 'score', header: 'Result', unit: unit || undefined, align: 'right', render: (h) => formatAmount(h.score) },
  ]
  const summary: SummaryRow[] = []
  if (total !== undefined) {
    if (cut !== undefined) {
      const rest = cut.below_burdens + cut.below_credits + cut.unlisted_burdens + cut.unlisted_credits
      summary.push({ key: 'rest', cells: { share: formatShare(total.value === 0 ? null : rest / total.value), process: 'Rest', score: formatAmount(rest) } })
    }
    summary.push({ key: 'total', className: 'font-medium', cells: { share: formatShare(total.value === 0 ? null : 1), process: 'Total', score: formatAmount(total.value) } })
  }
  const cutNoticeText = total === undefined ? null : cutNotice(cut, total.value, 'process', topN)
  return (
    <>
      <EditorHeader icon="result" page="Process results" entity={system?.name ?? ''} state={state} />
      <Section
        title="Process contributions"
        sectionKey={`results:${id}:processes`}
        actions={<RequestAction systemId={id} entity="product_system" entityId={id} />}
        controls={
          <div className="flex flex-wrap items-center gap-3 pb-2 text-xs">
            <label className="flex min-w-0 max-w-full items-center gap-1">
              Impact category
              <select id="processes-category" className="min-w-0 max-w-full rounded-sm border bg-background px-1" value={chosen?.method_id ?? ''} onChange={(e) => choose(e.target.value)}>
                {scores.map((s) => (
                  <option key={s.method_id} value={s.method_id}>
                    {categoryLabel(methodById(methods, s.method_id))}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-1">
              Don't show &lt; <input id="processes-cutoff" type="number" min="0" max="100" step="0.5" className="w-14 rounded-sm border bg-background px-1 text-right" value={cutoff} onChange={(e) => setCutoff(Number(e.target.value))} /> %
            </label>
            <label className="flex items-center gap-1">
              Max. number of processes
              <input
                id="processes-top"
                type="number"
                min="1"
                step="1"
                className="w-14 rounded-sm border bg-background px-1 text-right"
                value={topText}
                onChange={(e) => {
                  const text = e.target.value
                  setTopText(text)
                  const n = Number(text)
                  if (Number.isInteger(n) && n >= 1) setTopN(n)
                }}
              />
            </label>
          </div>
        }
      >
        <DataTable columns={columns} rows={parts.data?.value.processes ?? []} rowKey={(h) => `${h.rank}`} summary={summary} empty={parts.data ? 'No process above the cut-off.' : (parts.error?.message ?? result.waiting)} />
        <p className="pt-1 text-xs text-muted-foreground">{DIRECT_LINE}</p>
        {cutNoticeText ? <p className="pt-1 text-xs text-muted-foreground">{cutNoticeText}</p> : null}
        <Hint of={parts.data} />
      </Section>
    </>
  )
}
