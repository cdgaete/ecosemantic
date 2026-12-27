import type { MouseEvent, ReactNode } from 'react'
import type { Exchange } from '@/api/types'
import type { FlowSide } from '@/api/useFlowSides'
import { formatAmount } from '@/lib/format'
import { AppLink } from '@/lib/router'
import { NUMERIC, type Column } from '@/window/DataTable'
import { Icon, type IconName } from '@/window/Icon'

export function flowColumn<T>(name: (row: T) => string, icon: (row: T) => IconName, to?: (row: T) => string | null, word?: (row: T) => ReactNode): Column<T> {
  return {
    key: 'flow',
    header: 'Flow',
    render: (row) => {
      const label = (
        <span className="flex min-w-0 items-start gap-1 break-words">
          <Icon name={icon(row)} />
          <span className="min-w-0 break-words">
            {name(row)}
            {word === undefined ? null : <> {word(row)}</>}
          </span>
        </span>
      )
      const href = to?.(row) ?? null
      return href === null ? label : (
        <AppLink to={href} className="text-accent">
          {label}
        </AppLink>
      )
    },
  }
}

export interface ExchangeWords {
  full: string
  compact: string
}

export function exchangeWord(exchange: Pick<Exchange, 'type'> & { avoided?: boolean }): ExchangeWords | null {
  if (exchange.type === 'product' && exchange.avoided === true) return { full: 'Avoided product', compact: 'avoided' }
  if (exchange.type === 'waste') {
    return exchange.avoided === true ? { full: 'Avoided waste', compact: 'avoided waste' } : { full: 'Waste', compact: 'waste' }
  }
  return null
}

export function amountColumn<T>(amount: (row: T) => number, title?: (row: T) => string | undefined): Column<T> {
  return { key: 'amount', header: 'Amount', align: 'right', render: (row) => <span className={NUMERIC} title={title?.(row)}>{formatAmount(amount(row))}</span> }
}

export function unitColumn<T>(unit: (row: T) => string): Column<T> {
  return { key: 'unit', header: 'Unit', width: 'content', render: (row) => unit(row) }
}

export function providerColumn<T>(provider: (row: T) => ReactNode): Column<T> {
  return { key: 'provider', header: 'Provider', render: provider }
}

export interface ProviderLink {
  to: string
  icon: IconName
  label: string
  follow?: (from: Element) => void
}

function throughRouter(follow: (from: Element) => void) {
  return (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    follow(event.currentTarget)
  }
}

export function providerLink({ to, icon, label, follow }: ProviderLink): ReactNode {
  return (
    <AppLink to={to} className="flex items-center gap-1 text-accent" onClick={follow === undefined ? undefined : throughRouter(follow)}>
      <Icon name={icon} />
      {label}
    </AppLink>
  )
}

export function namedWithLocation(name: string, location: string | null): string {
  return location ? `${name} · ${location}` : name
}

export function elementaryProvider(flow: FlowSide | undefined): string {
  return flow ? `${flow.flow_type} · ${flow.compartment}` : ''
}
