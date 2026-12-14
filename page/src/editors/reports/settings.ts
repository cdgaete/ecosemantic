import type { BlockKind, ReportBlock } from '@/api/types'

/** The limits a new contribution starts at, the four the calculation port holds; the page names no number of its own. */
export const CONTRIBUTION_LIMITS = { top_n: 10, cutoff: 0.001, max_level: 3, max_nodes: 50 }

/** Each kind of block by the plain name the page offers it under. */
export const KIND_NAMES: Record<BlockKind, string> = {
  comparison_matrix: 'Comparison table — sources × indicators',
  portfolio_rollup: 'Roll-up — sum sources by role or stage',
  contribution: 'Contribution — split one score',
  difference_attribution: 'Difference — what separates two cases',
  sensitivity: 'Uncertainty — Monte Carlo spread',
  narrative: 'Text — prose with live figures',
  source_table: 'Sources table',
  compliance_gate: 'Consistency check',
}

/** Whether every setting a block of this kind requires holds a value, so a write will not be refused. */
export function ready(block: ReportBlock): boolean {
  if (block.kind === 'comparison_matrix') return block.aliases.length > 0 && block.method_ids.length > 0
  if (block.kind === 'portfolio_rollup') return block.aliases.length > 0 && block.method_id !== ''
  if (block.kind === 'contribution') {
    const whole = block.alias !== '' && block.method_id !== '' && block.top_n > 0 && block.cutoff >= 0
    return block.by === 'path' ? whole && block.max_level > 0 && block.max_nodes > 0 : whole
  }
  if (block.kind === 'difference_attribution') {
    return block.base_alias !== '' && block.other_alias !== '' && block.base_alias !== block.other_alias && block.method_id !== ''
  }
  if (block.kind === 'sensitivity') return block.alias !== '' && (block.mode !== 'monte_carlo' || block.run_id !== null)
  if (block.kind === 'compliance_gate') {
    const metadata = Object.entries(block.required_metadata).every(([role, keys]) => role !== '' && keys.length > 0)
    return block.checks.length > 0 && metadata && block.notices.every((notice) => notice.text.trim() !== '')
  }
  if (block.kind === 'narrative') {
    return block.declared_ranks.every((claim) => claim.terms.length >= 2) && block.declared_signs.every((claim) => claim.term !== '')
  }
  return true
}

