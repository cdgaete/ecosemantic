import type { BackgroundExchange } from '@/api/types'

export function splitBackgroundExchanges(exchanges: BackgroundExchange[]): { inputs: BackgroundExchange[]; outputs: BackgroundExchange[] } {
  const inputs = exchanges.filter((e) => e.side === 'input')
  const outputs = exchanges.filter((e) => e.side === 'output')
  inputs.sort(referenceFirst)
  outputs.sort(referenceFirst)
  return { inputs, outputs }
}

function referenceFirst(a: BackgroundExchange, b: BackgroundExchange): number {
  return Number(b.reference) - Number(a.reference)
}

export function amountTitle(exchange: BackgroundExchange): string | undefined {
  return exchange.amount < 0 ? "This amount runs against its supplier: the publisher's credit or correction." : undefined
}
