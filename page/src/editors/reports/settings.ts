import type { AttributionAxis, BlockKind, CaseOrder, Decomposition, HydratedReport, HydratedSource, KeyResultBlock, Language, ModelGraphBlock, NamedGroup, ParameterOnly, ProductImageBlock, ReportBlock, RollupGrouping, SensitivityDraw, SensitivityMode, ShowAs, StageOrder, TemplateEntry } from '@/api/types'
import { freshId } from '@/editors/reports/drafts'

/** The languages a template or a report prints its words in, by their own names. */
export const LANGUAGES: { value: Language; label: string }[] = [
  { value: 'en', label: 'English' },
  { value: 'es', label: 'Español' },
]

/** The language of one select's value, refused where the page offers it not. */
export function languageOf(value: string): Language {
  const chosen = LANGUAGES.find((language) => language.value === value)
  if (chosen === undefined) throw new Error('unknown language ' + value)
  return chosen.value
}

/** The name one of the two languages answers to, refused where the page offers it not. */
export function languageLabel(language: Language): string {
  const chosen = LANGUAGES.find((one) => one.value === language)
  if (chosen === undefined) throw new Error('unknown language ' + language)
  return chosen.label
}

/** Whether a refusal names one entry by its id, with a word, a colon or a full stop beside it. */
export function mentionsId(message: string, id: string): boolean {
  return (
    message.startsWith(id + ':') ||
    message.startsWith(id + ' ') ||
    message.includes(' ' + id + ':') ||
    message.includes(' ' + id + ' ')
  )
}

/** The limits a new contribution starts at, the four the calculation port holds; the page names no number of its own. */
export const CONTRIBUTION_LIMITS = { top_n: 10, cutoff: 0.001, max_level: 3, max_nodes: 50 }

/** The significant figures a new table block starts at, the default the report port holds. */
export const DEFAULT_DIGITS = 3

/** The significant figures a new headline starts at, the default the key result block holds. */
export const HEADLINE_DIGITS = 4

/** The source and method slots one new block names. */
export interface BlockSlots {
  alias: string
  aliases: string[]
  other_alias: string
  method_id: string
  method_ids: string[]
}

/** A new block of the kind over the source and method slots it is given, with its kind's defaults. */
export function newBlock(kind: BlockKind, slots: BlockSlots): ReportBlock {
  const id = freshId('b')
  const { alias, aliases, other_alias, method_id, method_ids } = slots
  if (kind === 'comparison_matrix') return { kind, id, title: '', show_as: 'table', width: 'full', digits: DEFAULT_DIGITS, aliases, method_ids, base: null, bands: [], order: 'given' }
  if (kind === 'contribution') {
    return { kind, id, title: '', show_as: 'chart', width: 'full', digits: DEFAULT_DIGITS, alias, method_id, by: 'process', stage: null, order: 'chain', ...CONTRIBUTION_LIMITS }
  }
  if (kind === 'portfolio_rollup') return { kind, id, title: '', show_as: 'chart', width: 'full', digits: DEFAULT_DIGITS, aliases, method_id, by: 'stage', order: 'chain' }
  if (kind === 'difference_attribution') return { kind, id, title: '', show_as: 'chart', width: 'full', digits: DEFAULT_DIGITS, base_alias: alias, other_alias, method_id, by: 'stage' }
  if (kind === 'sensitivity') return { kind, id, title: '', show_as: 'chart', width: 'full', digits: DEFAULT_DIGITS, alias, mode: 'monte_carlo', run_id: null, draw: 'interval' }
  if (kind === 'narrative') return { kind, id, title: '', width: 'full', body: '', prompt: '', declared_ranks: [], declared_signs: [], pinned: {}, pinned_hashes: {}, pinned_sources: {} }
  if (kind === 'compliance_gate') return { kind, id, title: '', width: 'full', checks: [], required_metadata: {}, notices: [] }
  if (kind === 'key_result') return { kind, id, title: '', width: 'full', alias, method_id, digits: HEADLINE_DIGITS, per: null, facts: [] }
  if (kind === 'model_graph') return { kind, id, title: '', width: 'full', alias, method_id }
  if (kind === 'stage_matrix') return { kind, id, title: '', width: 'full', digits: DEFAULT_DIGITS, alias, method_ids, stages: null, labels: {}, total: true }
  if (kind === 'parameter_table') return { kind, id, title: '', width: 'full', digits: DEFAULT_DIGITS, alias, names: null, only: null, labels: {} }
  if (kind === 'product_image') return { kind, id, title: '', width: 'full', alt: '', credit: '' }
  return { kind: 'source_table', id, title: '', width: 'full' }
}

/** The facts one headline holds at most, the limit the report port holds. */
export const FACT_LIMIT = 3

/** Each kind of block or template entry by the plain name the page offers it under. */
export const KIND_NAMES: Record<TemplateEntry['kind'], string> = {
  comparison_matrix: 'Comparison table — sources × indicators',
  portfolio_rollup: 'Roll-up — sum sources by role or stage',
  contribution: 'Contribution — split one score',
  difference_attribution: 'Difference — what separates two cases',
  sensitivity: 'Uncertainty — Monte Carlo spread',
  narrative: 'Text — prose with live figures',
  source_table: 'Sources table',
  stage_matrix: 'Results by stage — indicators × stages',
  parameter_table: 'Parameters — what the model assumes',
  compliance_gate: 'Consistency check',
  key_result: 'Headline result',
  model_graph: 'Model by stage',
  product_image: 'Product image',
  monte_carlo_entry: 'Monte Carlo run',
  stage_inputs_entry: 'Stage inputs',
}

/** One choice of a block setting by the plain words the page offers it under. */
export interface BlockChoice<T extends string | number> {
  value: T
  label: string
}

export const SHOW_AS: BlockChoice<ShowAs>[] = [
  { value: 'chart', label: 'chart' },
  { value: 'table', label: 'table' },
  { value: 'both', label: 'both' },
]

export const PARAMETER_ONLY: BlockChoice<ParameterOnly | ''>[] = [
  { value: '', label: 'All' },
  { value: 'uncertain', label: 'With a distribution' },
  { value: 'changed', label: 'Changed by a case' },
]

export const SPLIT_BY: BlockChoice<Decomposition | 'sankey'>[] = [
  { value: 'stage', label: 'stage' },
  { value: 'process', label: 'process' },
  { value: 'flow', label: 'flow' },
  { value: 'path', label: 'path' },
]

export const SPLIT_WORDS: Record<string, string> = { sankey: 'Sankey diagram' }

export const ATTRIBUTION_BY: BlockChoice<AttributionAxis | ''>[] = [
  { value: 'stage', label: 'Stage' },
  { value: '', label: 'Nothing yet' },
]

export const COMPARISON_ORDER: BlockChoice<CaseOrder>[] = [
  { value: 'given', label: 'given' },
  { value: 'ranked', label: 'ranked' },
]

export const GROUPING: BlockChoice<RollupGrouping>[] = [
  { value: 'source', label: 'source' },
  { value: 'role', label: 'role' },
  { value: 'stage', label: 'stage' },
  { value: 'direct_vs_upstream', label: 'direct vs upstream' },
]

export const STAGE_ORDER: BlockChoice<StageOrder>[] = [
  { value: 'chain', label: 'chain' },
  { value: 'ranked', label: 'ranked' },
]

export const STUDIES: BlockChoice<SensitivityMode>[] = [{ value: 'monte_carlo', label: 'Monte Carlo' }]

export const STUDY_WORDS: Record<string, string> = {
  tornado: 'A tornado chart',
  curve: 'A curve',
  breakeven: 'A breakeven point',
}

export const DRAWS: BlockChoice<SensitivityDraw>[] = [
  { value: 'interval', label: 'Interval' },
  { value: 'distribution', label: 'Distribution' },
]

/** The words a list of choices gives one of its values, refused where it holds none. */
export function choiceLabel<T extends string | number>(options: BlockChoice<T>[], value: T, words?: Record<string, string>): string {
  if (words !== undefined) {
    const word = words[String(value)]
    if (word !== undefined) return word
  }
  const found = options.find((option) => option.value === value)
  if (found === undefined) throw new Error('unknown value ' + String(value))
  return found.label
}

/** The kinds a new report block is one of, in the order the screen names them. */
export const KINDS: BlockKind[] = [
  'comparison_matrix',
  'contribution',
  'portfolio_rollup',
  'difference_attribution',
  'stage_matrix',
  'parameter_table',
  'sensitivity',
  'narrative',
  'source_table',
  'compliance_gate',
  'key_result',
  'model_graph',
  'product_image',
]

/** Whether every setting a block of this kind requires holds a value, so a write will not be refused. */
export function ready(block: ReportBlock): boolean {
  if (block.kind === 'comparison_matrix') {
    const base = block.base === null || block.aliases.includes(block.base)
    const withBase = block.bands.length === 0 || block.base !== null
    const held = new Set<string>()
    const bands = block.bands.every((band) => {
      if (band.title.trim() === '' || band.aliases.length === 0) return false
      return band.aliases.every((alias) => {
        if (!block.aliases.includes(alias) || held.has(alias)) return false
        held.add(alias)
        return true
      })
    })
    return block.aliases.length > 0 && block.method_ids.length > 0 && base && withBase && bands
  }
  if (block.kind === 'portfolio_rollup') return block.aliases.length > 0 && block.method_id !== ''
  if (block.kind === 'contribution') {
    const whole = block.alias !== '' && block.method_id !== '' && block.top_n > 0 && block.cutoff >= 0
    return block.by === 'path' ? whole && block.max_level > 0 && block.max_nodes > 0 : whole
  }
  if (block.kind === 'difference_attribution') {
    return block.base_alias !== '' && block.other_alias !== '' && block.base_alias !== block.other_alias && block.method_id !== ''
  }
  if (block.kind === 'sensitivity') {
    const draw = block.mode === 'monte_carlo' || block.draw === 'interval'
    return block.alias !== '' && (block.mode !== 'monte_carlo' || block.run_id !== null) && draw
  }
  if (block.kind === 'compliance_gate') {
    const metadata = Object.entries(block.required_metadata).every(([role, keys]) => role !== '' && keys.length > 0)
    return block.checks.length > 0 && metadata && block.notices.every((notice) => notice.text.trim() !== '')
  }
  if (block.kind === 'narrative') {
    return block.declared_ranks.every((claim) => claim.terms.length >= 2) && block.declared_signs.every((claim) => claim.term !== '')
  }
  if (block.kind === 'key_result') {
    const whole = block.alias !== '' && block.method_id !== ''
    return whole && block.facts.every((fact) => fact.label.trim() !== '' && fact.key !== '')
  }
  if (block.kind === 'model_graph') return block.alias !== '' && block.method_id !== ''
  if (block.kind === 'stage_matrix') {
    if (block.alias === '' || block.method_ids.length === 0) return false
    const stages = block.stages
    if (stages === null) return true
    return stages.length > 0
  }
  if (block.kind === 'parameter_table') return block.alias !== '' && (block.names === null || block.names.length > 0)
  if (block.kind === 'product_image') return block.alt.trim() !== ''
  return true
}

/** The reason an opening cannot be added to this report, and none where it can. */
export function openingRefusal(report: HydratedReport): string | null {
  if (report.opening !== null) return 'The report holds an opening.'
  if (report.sources.length === 0) return 'The report pins no source.'
  if (report.methods.length === 0) return 'The report names no indicator.'
  return null
}

/** The source a new block reads: the one of role reference, or else the first the report pins. */
export function baseSource(report: HydratedReport): HydratedSource | undefined {
  return report.sources.find((source) => source.role === 'reference') ?? report.sources[0]
}

/**
 * The group *Add an opening* writes: a headline, a model by stage and a product image, on the
 * source of role `reference` or the first the report pins, under the first method it names.
 */
export function openingGroup(report: HydratedReport): NamedGroup {
  const refusal = openingRefusal(report)
  if (refusal !== null) throw new Error(refusal)
  const source = baseSource(report)
  if (source === undefined) throw new Error('The report pins no source.')
  const method = report.methods[0]
  const headline: KeyResultBlock = {
    kind: 'key_result',
    id: freshId('b'),
    title: '',
    width: 'full',
    alias: source.alias,
    method_id: method.id,
    digits: HEADLINE_DIGITS,
    per: null,
    facts: [],
  }
  const model: ModelGraphBlock = {
    kind: 'model_graph',
    id: freshId('b'),
    title: '',
    width: 'full',
    alias: source.alias,
    method_id: method.id,
  }
  const image: ProductImageBlock = {
    kind: 'product_image',
    id: freshId('b'),
    title: '',
    width: 'full',
    alt: source.label,
    credit: '',
  }
  return { id: freshId('g'), title: 'Opening', description: '', place: 'opening', blocks: [headline, model, image] }
}

