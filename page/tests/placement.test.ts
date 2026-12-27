import type { ProductSystem } from '@/api/types'
import { sidesOf } from '@/lib/placement'
import { layoutAnswer } from './placements'
import directions from './fixtures/directions.json'
import words from './fixtures/words.json'

const doc = words.value as ProductSystem
const widget = doc.processes.find((p) => p.code === 'widget')!
const sink = doc.processes.find((p) => p.code === 'sink')!

function placementOf(code: string) {
  return layoutAnswer(doc).value.cards.find((card) => card.code === code)!
}

describe('sidesOf', () => {
  it('puts every recorded word on the side the core outgoing rule gives it', () => {
    for (const row of directions as { type: 'production' | 'product' | 'waste'; avoided: boolean; treats_waste: boolean; leaves: boolean }[]) {
      const exchange = {
        id: 'e',
        type: row.type,
        name: 'flow',
        amount: 1,
        unit: 'kilogram',
        input: null,
        formula: null,
        comment: null,
        uncertainty: null,
        avoided: row.avoided,
      }
      const process = { ...widget, treats_waste: row.treats_waste, exchanges: [exchange] }
      const sides = sidesOf(process, placementOf('widget'))
      expect(sides.outputs.map((e) => e.id)).toEqual(row.leaves ? ['e'] : [])
      expect(sides.inputs.map((e) => e.id)).toEqual(row.leaves ? [] : ['e'])
    }
  })

  it('keeps an elementary row on the side the placement gives it', () => {
    const placement = placementOf('widget')
    const emission = widget.exchanges.find((e) => e.type === 'elementary')!
    const moved = {
      ...placement,
      inputs: [...placement.inputs, { exchange_id: emission.id, y: 0 }],
      outputs: placement.outputs.filter((id) => id !== emission.id),
    }
    expect(sidesOf(widget, moved).inputs.map((e) => e.id)).toContain(emission.id)
    expect(sidesOf(widget, moved).outputs.map((e) => e.id)).not.toContain(emission.id)
  })

  it('puts the production first among outputs and a treatment’s reference first among its inputs', () => {
    const sides = sidesOf(widget, placementOf('widget'))
    expect(sides.outputs[0].id).toBe(widget.exchanges.find((e) => e.type === 'production')!.id)
    const treatment = sidesOf(sink, placementOf('sink'))
    expect(treatment.inputs[0].id).toBe(sink.exchanges.find((e) => e.type === 'production')!.id)
  })

  it('puts a production listed last first on its side and keeps the other rows in order', () => {
    const production = widget.exchanges.find((e) => e.type === 'production')!
    const makerExchanges = [...widget.exchanges.filter((e) => e.id !== production.id), production]
    const maker = { ...widget, exchanges: makerExchanges }
    const made = sidesOf(maker, placementOf('widget'))
    expect(made.outputs.map((e) => e.id)).toEqual([
      production.id,
      ...widget.exchanges
        .filter((e) => (e.type === 'waste' && !e.avoided) || e.type === 'elementary' || (e.type === 'product' && e.avoided))
        .map((e) => e.id),
    ])
    expect(made.inputs.map((e) => e.id)).toEqual(
      widget.exchanges
        .filter((e) => (e.type === 'product' && !e.avoided) || (e.type === 'waste' && e.avoided))
        .map((e) => e.id),
    )
    const treatmentProduction = sink.exchanges.find((e) => e.type === 'production')!
    const emission = sink.exchanges.find((e) => e.type === 'elementary')!
    const steel = { ...widget.exchanges.find((e) => e.name === 'steel')!, id: 'treatment-steel' }
    const avoided = { ...widget.exchanges.find((e) => e.name === 'scrap, avoided')!, id: 'treatment-avoided' }
    const treatment = {
      ...sink,
      exchanges: [steel, avoided, treatmentProduction, emission],
    }
    const treated = sidesOf(treatment, placementOf('sink'))
    expect(treated.inputs.map((e) => e.id)).toEqual([treatmentProduction.id, steel.id, avoided.id])
    expect(treated.outputs.map((e) => e.id)).toEqual([emission.id])
  })
})
