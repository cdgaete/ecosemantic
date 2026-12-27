import { useQueries } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { api } from '@/api/client'
import { forever, keys, useLayout } from '@/api/queries'
import type { Exchange, Process, ProductSystem } from '@/api/types'
import { useFlowSides, type FlowSide } from '@/api/useFlowSides'
import { breakable } from '@/lib/breakable'
import { paths } from '@/lib/paths'
import { sidesOf } from '@/lib/placement'
import { exchangeUncertainty } from '@/lib/uncertainty'
import { RequestAction } from '@/requests/RequestAction'
import { DataTable, type Column } from '@/window/DataTable'
import { Section } from '@/window/Section'
import { useFollowedExchange, useFollowSupplier, type FollowSupplier } from '@/window/supplier'
import type { CanvasVariant } from '@/window/useCanvasState'
import { ExchangeWord } from '../ExchangeWord'
import { amountColumn, elementaryProvider, flowColumn, namedWithLocation, providerColumn, providerLink, unitColumn } from '../exchangeColumns'

interface ProviderInfo {
  name: string
  location: string | null
}

function provider(
  exchange: Exchange,
  systemId: string,
  system: ProductSystem,
  flows: Record<string, FlowSide>,
  providers: Record<string, ProviderInfo>,
  follow: FollowSupplier,
): ReactNode {
  const input = exchange.input
  if (!input) return ''
  if (input.kind === 'foreground') {
    const target = system.processes.find((p) => p.code === input.code)
    const to = paths.process(systemId, input.code)
    return providerLink({ to, icon: 'process', label: `${target?.name ?? input.code} · foreground`, follow: (from) => follow(to, exchange.id, from) })
  }
  if (input.kind === 'system') {
    return providerLink({ to: paths.system(input.product_system_id), icon: 'system', label: `${exchange.name} · linked system` })
  }
  if (input.kind === 'background') {
    const found = providers[`${input.database}:${input.id}`]
    const label = found ? namedWithLocation(found.name, found.location) : exchange.name
    const to = paths.dataset(systemId, input.database, input.id)
    return providerLink({ to, icon: 'product', label, follow: (from) => follow(to, exchange.id, from) })
  }
  return elementaryProvider(flows[input.id])
}

export function InputsOutputsPage({
  systemId,
  system,
  process,
  state,
  uncertainReads = {},
}: {
  systemId: string
  system: ProductSystem
  process: Process
  state: CanvasVariant | null
  uncertainReads?: Record<string, string[]>
}) {
  const { flows, errors: flowErrors } = useFlowSides(process.exchanges)
  const follow = useFollowSupplier(process.name)
  const followed = useFollowedExchange()
  const layout = useLayout(systemId, state?.name ?? null, [])
  const background = process.exchanges.filter((e) => e.input?.kind === 'background')
  const backgrounds = useQueries({
    queries: background.map((e) => {
      const ref = e.input as { database: string; id: string }
      return { queryKey: keys.background(ref.database, ref.id), queryFn: () => api.backgroundProcess(ref.database, ref.id), ...forever }
    }),
  })
  const providers: Record<string, ProviderInfo> = {}
  const providerErrors: string[] = []
  backgrounds.forEach((q, i) => {
    const ref = background[i].input as { database: string; id: string }
    if (q.data) providers[`${ref.database}:${ref.id}`] = { name: q.data.value.name, location: q.data.value.location }
    if (q.error) providerErrors.push(`${background[i].name}: ${q.error.message}`)
  })
  const errors = [...flowErrors, ...providerErrors]
  const columns: Column<Exchange>[] = [
    flowColumn(
      (e) => e.name,
      (e) => (e.type === 'elementary' ? 'elementary' : e.input?.kind === 'foreground' ? 'process' : 'product'),
      undefined,
      (e) => <ExchangeWord exchange={e} />,
    ),
    amountColumn((e) => e.amount),
    unitColumn((e) => e.unit),
    { key: 'formula', header: 'Formula', render: (e) => (e.formula ? <code>{breakable(e.formula)}</code> : '') },
    { key: 'uncertainty', header: 'Uncertainty', render: (e) => exchangeUncertainty(e, system.parameters, uncertainReads) },
    providerColumn((e) => provider(e, systemId, system, flows, providers, follow)),
    { key: 'description', header: 'Description', render: (e) => e.comment ?? '' },
    { key: 'request', header: '', render: (e) => <RequestAction systemId={systemId} entity="exchange" entityId={e.id} /> },
  ]
  const key = (s: string) => `process:${systemId}:${process.code}:${s}`
  const action = <RequestAction systemId={systemId} entity="process" entityId={process.code} />
  const rowClass = (e: Exchange) => (e.type === 'production' ? 'font-semibold' : '')
  if (layout.error) return <p className="px-4 text-destructive">{layout.error.message}</p>
  if (layout.isPending) return <p role="status" className="px-4 text-muted-foreground">Reading where the arrangement places the rows of {process.name}…</p>
  const placement = layout.data?.value.cards.find((card) => card.code === process.code)
  if (placement === undefined) return <p className="px-4 text-muted-foreground">The arrangement places no card for {process.name}, so it has no rows to list.</p>
  const rows = sidesOf(process, placement)
  return (
    <>
      {errors.length > 0 ? <p className="px-4 text-destructive">{errors.join('; ')}</p> : null}
      <Section title="Inputs" sectionKey={key('inputs')} actions={action}>
        <DataTable columns={columns} rows={rows.inputs} rowKey={(e) => e.id} rowClassName={rowClass} empty="No input." current={followed?.exchange} />
      </Section>
      <Section title="Outputs" sectionKey={key('outputs')} actions={action}>
        <DataTable columns={columns} rows={rows.outputs} rowKey={(e) => e.id} rowClassName={rowClass} current={followed?.exchange} />
      </Section>
    </>
  )
}
