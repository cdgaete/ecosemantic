import type { ReactNode } from 'react'
import type {
  AttributionBlock,
  BlockWidth,
  ComparisonBlock,
  ContributionBlock,
  GateBlock,
  GateCheck,
  HydratedReport,
  NarrativeBlock,
  NoticeWhen,
  RankOrder,
  ReportBlock,
  RollupBlock,
  RollupGrouping,
  SensitivityBlock,
  SensitivityMode,
  ShowAs,
  Sign,
} from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { BlockDraft } from '@/editors/reports/drafts'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import {
  Choice,
  FigurePicker,
  FiguresPicker,
  IndicatorPicker,
  IndicatorsPicker,
  RunPicker,
  SourcePicker,
  SourcesPicker,
  type ChoiceOption,
} from '@/editors/reports/pickers'
import { KIND_NAMES, ready } from '@/editors/reports/settings'

const ROW = 'grid grid-cols-[104px_minmax(0,1fr)] items-start gap-2 text-sm'
const FIELD = 'h-7'
const CHECKS = 'flex flex-wrap gap-x-3 gap-y-1'

const SHOW_AS: ChoiceOption<ShowAs>[] = [
  { value: 'chart', label: 'chart' },
  { value: 'table', label: 'table' },
  { value: 'both', label: 'both' },
]

const WIDTH: ChoiceOption<BlockWidth>[] = [
  { value: 'full', label: 'full' },
  { value: 'half', label: 'half' },
]

const SPLIT_BY: ChoiceOption<ContributionBlock['by']>[] = [
  { value: 'stage', label: 'stage' },
  { value: 'process', label: 'process' },
  { value: 'flow', label: 'flow' },
  { value: 'path', label: 'path' },
]

const SPLIT_WORDS: Record<string, string> = { sankey: 'Sankey diagram' }

const GROUPING: ChoiceOption<RollupGrouping>[] = [
  { value: 'source', label: 'source' },
  { value: 'role', label: 'role' },
  { value: 'stage', label: 'stage' },
  { value: 'direct_vs_upstream', label: 'direct vs upstream' },
]

const STUDIES: ChoiceOption<SensitivityMode>[] = [{ value: 'monte_carlo', label: 'monte_carlo' }]

const STUDY_WORDS: Record<string, string> = {
  tornado: 'A tornado chart',
  curve: 'A curve',
  breakeven: 'A breakeven point',
}

const CHECKS_EACH: GateCheck[] = [
  'hash_currency',
  'method_consistency',
  'database_consistency',
  'source_states',
  'prose_bindings',
  'narrative_staleness',
  'required_metadata',
]

const ORDERS: ChoiceOption<RankOrder>[] = [
  { value: 'ascending', label: 'ascending' },
  { value: 'descending', label: 'descending' },
]

const SIGNS: ChoiceOption<Sign>[] = [
  { value: 'positive', label: 'positive' },
  { value: 'negative', label: 'negative' },
  { value: 'zero', label: 'zero' },
]

const WHENS: ChoiceOption<NoticeWhen>[] = [
  { value: 'always', label: 'always' },
  { value: 'failing', label: 'failing' },
]

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className={ROW}>
      <span className="pt-1 text-muted-foreground">{label}</span>
      <div className="flex min-w-0 flex-wrap items-center gap-1">{children}</div>
    </div>
  )
}

function NumberField({ label, value, onChange, step }: { label: string; value: number; onChange: (value: number) => void; step?: number }) {
  return (
    <Input
      type="number"
      aria-label={label}
      className={FIELD + ' w-24'}
      step={step}
      value={value}
      onChange={(event) => onChange(Number(event.target.value))}
    />
  )
}

function Fields({
  report,
  block,
  set,
}: {
  report: HydratedReport
  block: ReportBlock
  set: (patch: Partial<ReportBlock>) => void
}) {
  if (block.kind === 'comparison_matrix') return <ComparisonFields report={report} block={block} set={set} />
  if (block.kind === 'portfolio_rollup') return <RollupFields report={report} block={block} set={set} />
  if (block.kind === 'contribution') return <ContributionFields report={report} block={block} set={set} />
  if (block.kind === 'difference_attribution') return <AttributionFields report={report} block={block} set={set} />
  if (block.kind === 'sensitivity') return <SensitivityFields report={report} block={block} set={set} />
  if (block.kind === 'compliance_gate') return <GateFields block={block} set={set} />
  if (block.kind === 'narrative') return <NarrativeFields report={report} block={block} set={set} />
  return null
}

type Setter = (patch: Partial<ReportBlock>) => void

function ComparisonFields({ report, block, set }: { report: HydratedReport; block: ComparisonBlock; set: Setter }) {
  return (
    <>
      <Row label="Sources">
        <SourcesPicker report={report} value={block.aliases} onChange={(aliases) => set({ aliases })} />
      </Row>
      <Row label="Indicators">
        <IndicatorsPicker report={report} sources={block.aliases} value={block.method_ids} onChange={(method_ids) => set({ method_ids })} />
      </Row>
    </>
  )
}

function RollupFields({ report, block, set }: { report: HydratedReport; block: RollupBlock; set: Setter }) {
  return (
    <>
      <Row label="Sources">
        <SourcesPicker report={report} value={block.aliases} onChange={(aliases) => set({ aliases })} />
      </Row>
      <Row label="Indicator">
        <IndicatorPicker report={report} sources={block.aliases} value={block.method_id} onChange={(method) => set({ method_id: method.id })} />
      </Row>
      <Row label="Grouped by">
        <Choice label="Grouped by" value={block.by} options={GROUPING} onChange={(by) => set({ by })} />
      </Row>
    </>
  )
}

function ContributionFields({ report, block, set }: { report: HydratedReport; block: ContributionBlock; set: Setter }) {
  return (
    <>
      <Row label="Source">
        <SourcePicker report={report} value={block.alias} onChange={(alias) => set({ alias })} />
      </Row>
      <Row label="Indicator">
        <IndicatorPicker report={report} sources={[block.alias]} value={block.method_id} onChange={(method) => set({ method_id: method.id })} />
      </Row>
      <Row label="Split by">
        <Choice label="Split by" value={block.by} options={SPLIT_BY} words={SPLIT_WORDS} onChange={(by) => set({ by })} />
      </Row>
      <Row label="Top rows">
        <NumberField label="Top rows" value={block.top_n} onChange={(top_n) => set({ top_n })} />
      </Row>
      <Row label="Cut-off">
        <NumberField label="Cut-off" value={block.cutoff} step={0.001} onChange={(cutoff) => set({ cutoff })} />
      </Row>
      {block.by === 'path' ? (
        <>
          <Row label="Depth">
            <NumberField label="Depth" value={block.max_level} onChange={(max_level) => set({ max_level })} />
          </Row>
          <Row label="Nodes">
            <NumberField label="Nodes" value={block.max_nodes} onChange={(max_nodes) => set({ max_nodes })} />
          </Row>
        </>
      ) : null}
    </>
  )
}

function AttributionFields({ report, block, set }: { report: HydratedReport; block: AttributionBlock; set: Setter }) {
  return (
    <>
      <Row label="Base">
        <SourcePicker report={report} value={block.base_alias} onChange={(base_alias) => set({ base_alias })} />
      </Row>
      <Row label="Other">
        <SourcePicker report={report} value={block.other_alias} onChange={(other_alias) => set({ other_alias })} />
      </Row>
      <Row label="Indicator">
        <IndicatorPicker
          report={report}
          sources={[block.base_alias, block.other_alias]}
          value={block.method_id}
          onChange={(method) => set({ method_id: method.id })}
        />
      </Row>
    </>
  )
}

function SensitivityFields({ report, block, set }: { report: HydratedReport; block: SensitivityBlock; set: Setter }) {
  const base = report.sources.filter((source) => source.variant === null).map((source) => source.alias)
  return (
    <>
      <Row label="Source">
        <SourcePicker report={report} value={block.alias} onChange={(alias) => set({ alias })} only={base} />
      </Row>
      <Row label="Study">
        <Choice label="Study" value={block.mode} options={STUDIES} words={STUDY_WORDS} onChange={(mode) => set({ mode })} />
      </Row>
      {block.mode === 'monte_carlo' ? (
        <Row label="Run">
          <RunPicker report={report} alias={block.alias} value={block.run_id} onChange={(run_id) => set({ run_id })} />
        </Row>
      ) : null}
    </>
  )
}

function GateFields({ block, set }: { block: GateBlock; set: Setter }) {
  const roles = Object.entries(block.required_metadata)
  const withKeys = (role: string, keys: string[]): Record<string, string[]> => ({ ...block.required_metadata, [role]: keys })
  const renamed = (role: string, next: string): Record<string, string[]> => {
    const held: Record<string, string[]> = {}
    for (const [name, keys] of roles) held[name === role ? next : name] = keys
    return held
  }
  const without = (role: string): Record<string, string[]> => {
    const held: Record<string, string[]> = {}
    for (const [name, keys] of roles) if (name !== role) held[name] = keys
    return held
  }
  return (
    <>
      <Row label="Checks">
        <fieldset id="block-checks" className={CHECKS}>
          {CHECKS_EACH.map((check) => (
            <label key={check} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={block.checks.includes(check)}
                onChange={(event) => set({ checks: event.target.checked ? [...block.checks, check] : block.checks.filter((one) => one !== check) })}
              />
              {check}
            </label>
          ))}
        </fieldset>
      </Row>
      <Row label="Required metadata">
        <div className="flex min-w-0 flex-col gap-1">
          {roles.map(([role, keys]) => (
            <div key={role} className="flex min-w-0 items-center gap-1">
              <Input aria-label="Role" className={FIELD} value={role} onChange={(event) => set({ required_metadata: renamed(role, event.target.value) })} />
              <Input
                aria-label="Metadata keys"
                className={FIELD}
                placeholder="owner, reviewer"
                value={keys.join(', ')}
                onChange={(event) =>
                  set({ required_metadata: withKeys(role, event.target.value.split(',').map((key) => key.trim()).filter((key) => key !== '')) })
                }
              />
              <Button type="button" size="sm" variant="ghost" aria-label="Remove the role" onClick={() => set({ required_metadata: without(role) })}>
                Remove
              </Button>
            </div>
          ))}
          <Button type="button" size="sm" variant="outline" className={FIELD} onClick={() => set({ required_metadata: withKeys('', []) })}>
            Add a role
          </Button>
        </div>
      </Row>
      <Row label="Notices">
        <div className="flex min-w-0 flex-col gap-1">
          {block.notices.map((notice, at) => (
            <div key={at} className="flex min-w-0 items-center gap-1">
              <Input
                aria-label="Notice"
                className={FIELD}
                value={notice.text}
                onChange={(event) =>
                  set({ notices: block.notices.map((one, index) => (index === at ? { ...one, text: event.target.value } : one)) })
                }
              />
              <Choice
                label="Notice when"
                value={notice.when}
                options={WHENS}
                onChange={(when) => set({ notices: block.notices.map((one, index) => (index === at ? { ...one, when } : one)) })}
              />
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label="Remove the notice"
                onClick={() => set({ notices: block.notices.filter((_, index) => index !== at) })}
              >
                Remove
              </Button>
            </div>
          ))}
          <Button type="button" size="sm" variant="outline" className={FIELD} onClick={() => set({ notices: [...block.notices, { text: '', when: 'always' }] })}>
            Add a notice
          </Button>
        </div>
      </Row>
    </>
  )
}

function NarrativeFields({ report, block, set }: { report: HydratedReport; block: NarrativeBlock; set: Setter }) {
  return (
    <>
      <Row label="Declared ranks">
        <div className="flex min-w-0 flex-col gap-1">
          {block.declared_ranks.map((claim, at) => (
            <div key={at} className="flex min-w-0 flex-wrap items-center gap-1">
              <Choice
                label="Order"
                value={claim.order}
                options={ORDERS}
                onChange={(order) =>
                  set({ declared_ranks: block.declared_ranks.map((one, index) => (index === at ? { ...one, order } : one)) })
                }
              />
              <FiguresPicker
                report={report}
                value={claim.terms}
                onChange={(terms) =>
                  set({ declared_ranks: block.declared_ranks.map((one, index) => (index === at ? { ...one, terms } : one)) })
                }
              />
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label="Remove the rank"
                onClick={() => set({ declared_ranks: block.declared_ranks.filter((_, index) => index !== at) })}
              >
                Remove
              </Button>
            </div>
          ))}
          <Button
            type="button"
            size="sm"
            variant="outline"
            className={FIELD}
            onClick={() => set({ declared_ranks: [...block.declared_ranks, { order: 'descending', terms: [] }] })}
          >
            Add a rank
          </Button>
        </div>
      </Row>
      <Row label="Declared signs">
        <div className="flex min-w-0 flex-col gap-1">
          {block.declared_signs.map((claim, at) => (
            <div key={at} className="flex min-w-0 flex-wrap items-center gap-1">
              <FigurePicker
                report={report}
                value={claim.term === '' ? null : claim.term}
                onChange={(term) =>
                  set({ declared_signs: block.declared_signs.map((one, index) => (index === at ? { ...one, term: term ?? '' } : one)) })
                }
              />
              <Choice
                label="Sign"
                value={claim.sign}
                options={SIGNS}
                onChange={(sign) => set({ declared_signs: block.declared_signs.map((one, index) => (index === at ? { ...one, sign } : one)) })}
              />
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label="Remove the sign"
                onClick={() => set({ declared_signs: block.declared_signs.filter((_, index) => index !== at) })}
              >
                Remove
              </Button>
            </div>
          ))}
          <Button
            type="button"
            size="sm"
            variant="outline"
            className={FIELD}
            onClick={() => set({ declared_signs: [...block.declared_signs, { term: '', sign: 'positive' }] })}
          >
            Add a sign
          </Button>
        </div>
      </Row>
    </>
  )
}

function showsAs(
  block: ReportBlock,
): block is ComparisonBlock | RollupBlock | ContributionBlock | AttributionBlock | SensitivityBlock {
  return (
    block.kind === 'comparison_matrix' ||
    block.kind === 'portfolio_rollup' ||
    block.kind === 'contribution' ||
    block.kind === 'difference_attribution' ||
    block.kind === 'sensitivity'
  )
}

/**
 * The settings of one block in the side panel: its caption, the fields its kind carries, the way it
 * is drawn and its width, applied as one write or put back to the version on screen.
 */
export function BlockSettings({ report, draft, onApply }: { report: HydratedReport; draft: BlockDraft; onApply: (block: ReportBlock) => void }) {
  const block = draft.draft
  const standing = draft.standing
  return (
    <section aria-label="Settings" className="flex min-w-0 flex-col gap-2">
      {standing.kind === 'moved' ? <MovedNotice what="block" onKeep={draft.keepMine} onTake={draft.takeCurrent} /> : null}
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{KIND_NAMES[block.kind]}</p>
      <Row label="Caption">
        <Input aria-label="Caption" className={FIELD} value={block.title} onChange={(event) => draft.set({ title: event.target.value })} />
      </Row>
      <Fields report={report} block={block} set={draft.set} />
      {showsAs(block) ? (
        <Row label="Show as">
          <Choice label="Show as" value={block.show_as} options={SHOW_AS} onChange={(show_as) => draft.set({ show_as })} />
        </Row>
      ) : null}
      <Row label="Width">
        <Choice label="Width" value={block.width} options={WIDTH} onChange={(width) => draft.set({ width })} />
      </Row>
      <div className="flex items-center gap-2 pt-1">
        <Button type="button" size="sm" onClick={() => onApply(block)} disabled={!ready(block) || standing.kind !== 'current'}>
          Apply
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={draft.reset}>
          Reset
        </Button>
      </div>
    </section>
  )
}

