import type { BlockKind } from '@/api/types'
import { newBlock } from '@/editors/reports/settings'

const REPORT_SLOTS = { alias: 'widget', aliases: ['widget'], other_alias: '', method_id: '', method_ids: [] }

const REPORT: Record<BlockKind, Record<string, unknown>> = {
  comparison_matrix: { kind: 'comparison_matrix', title: '', show_as: 'table', width: 'full', digits: 3, aliases: ['widget'], method_ids: [], base: null, bands: [], order: 'given' },
  portfolio_rollup: { kind: 'portfolio_rollup', title: '', show_as: 'chart', width: 'full', digits: 3, aliases: ['widget'], method_id: '', by: 'stage', order: 'chain' },
  contribution: { kind: 'contribution', title: '', show_as: 'chart', width: 'full', digits: 3, alias: 'widget', method_id: '', by: 'process', stage: null, order: 'chain', top_n: 10, cutoff: 0.001, max_level: 3, max_nodes: 50 },
  difference_attribution: { kind: 'difference_attribution', title: '', show_as: 'chart', width: 'full', digits: 3, base_alias: 'widget', other_alias: '', method_id: '', by: 'stage' },
  sensitivity: { kind: 'sensitivity', title: '', show_as: 'chart', width: 'full', digits: 3, alias: 'widget', mode: 'monte_carlo', run_id: null, draw: 'interval' },
  compliance_gate: { kind: 'compliance_gate', title: '', width: 'full', checks: [], required_metadata: {}, notices: [] },
  source_table: { kind: 'source_table', title: '', width: 'full' },
  stage_matrix: { kind: 'stage_matrix', title: '', width: 'full', digits: 3, alias: 'widget', method_ids: [], stages: null, labels: {}, total: true },
  parameter_table: { kind: 'parameter_table', title: '', width: 'full', digits: 3, alias: 'widget', names: null, only: null, labels: {} },
  narrative: { kind: 'narrative', title: '', width: 'full', body: '', prompt: '', declared_ranks: [], declared_signs: [], pinned: {}, pinned_hashes: {}, pinned_sources: {} },
  key_result: { kind: 'key_result', title: '', width: 'full', alias: 'widget', method_id: '', digits: 4, per: null, facts: [] },
  model_graph: { kind: 'model_graph', title: '', width: 'full', alias: 'widget', method_id: '' },
  product_image: { kind: 'product_image', title: '', width: 'full', alt: '', credit: '' },
}

function withId(entry: { id: string }): Record<string, unknown> {
  expect(entry.id).toMatch(/^b_/)
  return { ...entry, id: 'b' }
}

describe('the new block of each kind', () => {
  for (const [kind, expected] of Object.entries(REPORT) as [BlockKind, Record<string, unknown>][]) {
    it('writes a report block of ' + kind + ' over its source and no method', () => {
      expect(withId(newBlock(kind, REPORT_SLOTS))).toEqual({ ...expected, id: 'b' })
    })
  }

})
