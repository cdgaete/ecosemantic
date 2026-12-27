import type { Exchange, Placement, Process } from '@/api/types'

export function rowsOf(process: Process, placement: Placement): { inputs: Exchange[]; outputs: Exchange[] } {
  const byId = new Map(process.exchanges.map((e) => [e.id, e]))
  return {
    inputs: placement.inputs.flatMap((port) => byId.get(port.exchange_id) ?? []),
    outputs: placement.outputs.flatMap((id) => byId.get(id) ?? []),
  }
}

function leaves(process: Process, exchange: Exchange): boolean {
  if (exchange.type === 'elementary') throw new Error('an elementary exchange takes its side from its flow')
  if (exchange.type === 'production') return !process.treats_waste
  if (exchange.type === 'product') return exchange.avoided
  return !exchange.avoided
}

function elementaryOnInputs(exchange: Exchange, placement: Placement): boolean {
  const inInputs = placement.inputs.some((port) => port.exchange_id === exchange.id)
  const inOutputs = placement.outputs.includes(exchange.id)
  if (inInputs === inOutputs) throw new Error(`the placement gives the elementary exchange ${exchange.id} no side`)
  return inInputs
}

function productionFirst(rows: Exchange[]): Exchange[] {
  const production = rows.findIndex((e) => e.type === 'production')
  if (production <= 0) return rows
  return [rows[production], ...rows.slice(0, production), ...rows.slice(production + 1)]
}

export function sidesOf(process: Process, placement: Placement): { inputs: Exchange[]; outputs: Exchange[] } {
  const onInputs = (exchange: Exchange) =>
    exchange.type === 'elementary' ? elementaryOnInputs(exchange, placement) : !leaves(process, exchange)
  return {
    inputs: productionFirst(process.exchanges.filter(onInputs)),
    outputs: productionFirst(process.exchanges.filter((exchange) => !onInputs(exchange))),
  }
}
