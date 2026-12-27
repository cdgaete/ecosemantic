import { useRuns } from '@/api/queries'
import type { RunState } from '@/api/types'
import { formatAmount, separateNames, shortHash } from '@/lib/format'
import { movedSince } from '@/lib/hashes'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { RequestAction } from '@/requests/RequestAction'
import { DataTable, type Column } from '@/window/DataTable'
import { EditorHeader } from '@/window/EditorHeader'
import { Section } from '@/window/Section'
import { When } from '@/window/When'
import type { SystemView } from './SystemEditor'

export function SimulationsPage({ view }: { view: SystemView }) {
  const runs = useRuns(view.id)
  const columns: Column<RunState>[] = [
    {
      key: 'status',
      header: 'Status',
      render: (r) => (
        <AppLink to={paths.simulation(view.id, r.id)} className="underline">
          {r.status}
        </AppLink>
      ),
    },
    { key: 'iterations', header: 'Iterations', align: 'right', render: (r) => String(r.progress.iterations) },
    { key: 'worst', header: 'Worst median relative SE', align: 'right', render: (r) => (r.progress.worst_rel_se === null ? '–' : formatAmount(r.progress.worst_rel_se)) },
    {
      key: 'method',
      header: 'Impact method',
      render: (r) => {
        const leftOut = separateNames(r.separate)
        return [r.methods[0]?.impact_method ?? '', leftOut === null ? '' : `without ${leftOut}`].filter(Boolean).join(', ')
      },
    },
    { key: 'posted', header: 'Posted', render: (r) => <When instant={r.posted_at} /> },
    { key: 'finished', header: 'Finished', render: (r) => (r.finished_at === null ? '–' : <When instant={r.finished_at} />) },
    { key: 'hash', header: 'Computed on', render: (r) => (movedSince(r.at_hash, view.system.hash) ? `${shortHash(r.at_hash)} (an earlier state)` : shortHash(r.at_hash)) },
  ]
  return (
    <>
      <EditorHeader icon="simulation" page="Simulations" entity={view.system.name} />
      <Section title="Simulations" sectionKey={`system:${view.id}:simulations`} actions={<RequestAction systemId={view.id} entity="product_system" entityId={view.system.id} />}>
        {runs.error ? <p className="text-destructive">{runs.error.message}</p> : null}
        <DataTable
          columns={columns}
          rows={runs.data?.value ?? []}
          rowKey={(r) => r.id}
          empty={
            <>
              No simulation yet. Start one from Calculate ▸{' '}
              <AppLink to={paths.results(view.id, 'setup', '?kind=simulation')} className="text-primary hover:underline">
                Monte Carlo simulation…
              </AppLink>
            </>
          }
        />
      </Section>
    </>
  )
}
