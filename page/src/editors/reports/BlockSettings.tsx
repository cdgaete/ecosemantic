import { useContext, useEffect, useRef, type ReactNode } from 'react'
import type {
  AttributionBlock,
  AttributionAxis,
  BlockWidth,
  CaseBand,
  ComparisonBlock,
  ContributionBlock,
  GateBlock,
  GateCheck,
  HydratedReport,
  KeyResultBlock,
  ModelGraphBlock,
  NarrativeBlock,
  NoticeWhen,
  ParameterTableBlock,
  ProductImageBlock,
  RankOrder,
  ReportBlock,
  ResultFact,
  RollupBlock,
  SensitivityBlock,
  Sign,
  StageMatrixBlock,
} from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import type { BlockDraft } from '@/editors/reports/drafts'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { ProseEditingContext, type ProseTarget } from '@/editors/reports/selection'
import {
  Choice,
  FigurePicker,
  FiguresPicker,
  IndicatorPicker,
  IndicatorsPicker,
  MetadataKeyPicker,
  ParametersPicker,
  RunPicker,
  SourcePicker,
  SourcesPicker,
  StagePicker,
  StagesPicker,
  UploadImage,
  type ChoiceOption,
} from '@/editors/reports/pickers'
import { ATTRIBUTION_BY, COMPARISON_ORDER, DRAWS, FACT_LIMIT, GROUPING, KIND_NAMES, PARAMETER_ONLY, SHOW_AS, SPLIT_BY, SPLIT_WORDS, STAGE_ORDER, STUDIES, STUDY_WORDS, ready } from '@/editors/reports/settings'
import { captionsOf } from '@/editors/reports/sections'

const ROW = 'grid grid-cols-[104px_minmax(0,1fr)] items-start gap-2 text-sm'
const FIELD = 'h-7'
const CHECKS = 'flex flex-wrap gap-x-3 gap-y-1'

const WIDTH: ChoiceOption<BlockWidth>[] = [
  { value: 'full', label: 'full' },
  { value: 'half', label: 'half' },
]

const WIDTH_FULL: ChoiceOption<BlockWidth>[] = [{ value: 'full', label: 'full' }]

function widthOptions(kind: ReportBlock['kind']): ChoiceOption<BlockWidth>[] {
  return kind === 'parameter_table' || kind === 'stage_matrix' ? WIDTH_FULL : WIDTH
}

const FIGURES: ChoiceOption<number>[] = [1, 2, 3, 4, 5, 6].map((digits) => ({
  value: digits,
  label: String(digits),
}))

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
  if (block.kind === 'stage_matrix') return <StageMatrixFields report={report} block={block} set={set} />
  if (block.kind === 'parameter_table') return <ParameterTableFields report={report} block={block} set={set} />
  if (block.kind === 'sensitivity') return <SensitivityFields report={report} block={block} set={set} />
  if (block.kind === 'compliance_gate') return <GateFields block={block} set={set} />
  if (block.kind === 'narrative') return <NarrativeFields report={report} block={block} set={set} />
  if (block.kind === 'key_result') return <KeyResultFields report={report} block={block} set={set} />
  if (block.kind === 'model_graph') return <GraphFields report={report} block={block} set={set} />
  if (block.kind === 'product_image') return <ImageFields report={report} block={block} set={set} />
  return null
}

type Setter = (patch: Partial<ReportBlock>) => void

function ComparisonFields({ report, block, set }: { report: HydratedReport; block: ComparisonBlock; set: Setter }) {
  const withAliases = (aliases: string[]): void => {
    const base = block.base !== null && aliases.includes(block.base) ? block.base : null
    const bands =
      base === null
        ? []
        : block.bands
            .map((band) => ({ ...band, aliases: band.aliases.filter((alias) => aliases.includes(alias)) }))
            .filter((band) => band.aliases.length > 0)
    set({ aliases, base, bands })
  }
  const withBase = (alias: string): void => {
    const base = alias === '' ? null : alias
    set(base === null ? { base: null, bands: [] } : { base })
  }
  const rewrite = (at: number, patch: Partial<CaseBand>): void =>
    set({ bands: block.bands.map((band, index) => (index === at ? { ...band, ...patch } : band)) })
  return (
    <>
      <Row label="Sources">
        <SourcesPicker report={report} value={block.aliases} onChange={withAliases} />
      </Row>
      <Row label="Indicators">
        <IndicatorsPicker report={report} sources={block.aliases} value={block.method_ids} onChange={(method_ids) => set({ method_ids })} />
      </Row>
      <Row label="Measured against">
        <SourcePicker report={report} label="Measured against" value={block.base ?? ''} onChange={withBase} only={block.aliases} none="No base" />
      </Row>
      <Row label="Order">
        <Choice label="Order" value={block.order} options={COMPARISON_ORDER} onChange={(order) => set({ order })} />
      </Row>
      <Row label="Bands">
        {block.base === null ? (
          <p className="text-xs text-muted-foreground">Choose a base first.</p>
        ) : (
          <div className="flex min-w-0 flex-col gap-1">
            {block.bands.map((band, at) => (
              <div key={at} className="flex min-w-0 flex-col gap-1 rounded-sm border p-1">
                <div className="flex min-w-0 flex-col gap-1">
                  <label className="flex min-w-0 flex-col gap-0.5 text-xs text-muted-foreground">
                    <span>Title</span>
                    <Input aria-label="Band title" className={FIELD + ' w-full'} value={band.title} onChange={(event) => rewrite(at, { title: event.target.value })} />
                  </label>
                  <label className="flex min-w-0 flex-col gap-0.5 text-xs text-muted-foreground">
                    <span>Note</span>
                    <Input aria-label="Band note" className={FIELD + ' w-full'} value={band.note} onChange={(event) => rewrite(at, { note: event.target.value })} />
                  </label>
                  <Button type="button" size="sm" variant="ghost" aria-label="Remove the band" onClick={() => set({ bands: block.bands.filter((_, index) => index !== at) })}>
                    Remove
                  </Button>
                </div>
                <div className={CHECKS}>
                  {block.aliases.map((alias) => {
                    const source = report.sources.find((one) => one.alias === alias)
                    const named = source === undefined ? alias : source.label
                    const holder = block.bands.find((other, index) => index !== at && other.aliases.includes(alias))
                    const ticked = band.aliases.includes(alias)
                    return (
                      <label key={alias} className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          aria-label={holder === undefined ? named : named + ' in ' + holder.title}
                          checked={ticked}
                          disabled={holder !== undefined}
                          onChange={(event) =>
                            rewrite(at, {
                              aliases: event.target.checked ? [...band.aliases, alias] : band.aliases.filter((one) => one !== alias),
                            })
                          }
                        />
                        {named}
                        {holder === undefined ? null : <span className="text-muted-foreground">{' in ' + holder.title}</span>}
                      </label>
                    )
                  })}
                </div>
              </div>
            ))}
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={FIELD}
              onClick={() => set({ bands: [...block.bands, { title: '', note: '', aliases: [] }] })}
            >
              Add a band
            </Button>
          </div>
        )}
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
        <IndicatorPicker report={report} sources={block.aliases} search="" value={block.method_id} onChange={(method) => set({ method_id: method.id })} />
      </Row>
      <Row label="Grouped by">
        <Choice
          label="Grouped by"
          value={block.by}
          options={GROUPING}
          onChange={(by) => set(by === 'stage' ? { by } : { by, order: 'chain' })}
        />
      </Row>
      {block.by === 'stage' ? (
        <Row label="Order">
          <Choice label="Order" value={block.order} options={STAGE_ORDER} onChange={(order) => set({ order })} />
        </Row>
      ) : null}
    </>
  )
}

function ContributionFields({ report, block, set }: { report: HydratedReport; block: ContributionBlock; set: Setter }) {
  const withBy = (by: ContributionBlock['by']): void => {
    const patch: Partial<ContributionBlock> = { by }
    if (by !== 'stage') {
      patch.order = 'chain'
    }
    if (by !== 'process') patch.stage = null
    set(patch)
  }
  return (
    <>
      <Row label="Source">
        <SourcePicker report={report} value={block.alias} onChange={(alias) => set({ alias })} />
      </Row>
      <Row label="Indicator">
        <IndicatorPicker report={report} sources={[block.alias]} search="" value={block.method_id} onChange={(method) => set({ method_id: method.id })} />
      </Row>
      <Row label="Split by">
        <Choice
          label="Split by"
          value={block.by}
          options={SPLIT_BY}
          words={SPLIT_WORDS}
          onChange={withBy}
        />
      </Row>
      {block.by === 'stage' ? (
        <Row label="Order">
          <Choice label="Order" value={block.order} options={STAGE_ORDER} onChange={(order) => set({ order })} />
        </Row>
      ) : null}
      {block.by === 'process' ? (
        <Row label="Inside the stage">
          <StagePicker
            report={report}
            alias={block.alias}
            label="Inside the stage"
            none="The whole model"
            value={block.stage}
            onChange={(stage) => set({ stage })}
          />
        </Row>
      ) : null}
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
  const withBy = (choice: AttributionAxis | ''): void => {
    const by = choice === '' ? null : choice
    set({ by })
  }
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
          search=""
          value={block.method_id}
          onChange={(method) => set({ method_id: method.id })}
        />
      </Row>
      <Row label="Split by">
        <Choice
          label="Split by"
          value={block.by ?? ''}
          options={ATTRIBUTION_BY}
          onChange={withBy}
        />
      </Row>
    </>
  )
}

function labelsFor(labels: Record<string, string>, names: string[]): Record<string, string> {
  const held: Record<string, string> = {}
  for (const [name, label] of Object.entries(labels)) if (names.includes(name)) held[name] = label
  return held
}

function LabelsFields({
  label,
  names,
  shownOf,
  labels,
  onChange,
}: {
  label: string
  names: string[]
  shownOf: (name: string) => string
  labels: Record<string, string>
  onChange: (labels: Record<string, string>) => void
}) {
  if (names.length === 0) return null
  const write = (name: string, value: string): void => {
    if (value.trim() === '') {
      onChange(labelsFor(labels, Object.keys(labels).filter((key) => key !== name)))
      return
    }
    onChange({ ...labels, [name]: value })
  }
  return (
    <Row label={label}>
      <div className="flex w-full min-w-0 flex-col gap-1">
        {names.map((name) => (
          <label key={name} className="flex min-w-0 flex-col gap-0.5 text-xs text-muted-foreground">
            <span className="break-words [overflow-wrap:anywhere]">{shownOf(name)}</span>
            <Input
              className={FIELD + ' w-full'}
              value={labels[name] ?? ''}
              placeholder={shownOf(name)}
              onChange={(event) => write(name, event.target.value)}
            />
          </label>
        ))}
      </div>
    </Row>
  )
}

function StageMatrixFields({ report, block, set }: { report: HydratedReport; block: StageMatrixBlock; set: Setter }) {
  const withIndicators = (method_ids: string[]): void => set({ method_ids, labels: labelsFor(block.labels, method_ids) })
  const totalId = 'stage-matrix-total-' + block.id
  return (
    <>
      <Row label="Source">
        <SourcePicker report={report} value={block.alias} onChange={(alias) => set({ alias })} />
      </Row>
      <Row label="Indicators">
        <IndicatorsPicker report={report} sources={[block.alias]} label="Indicators" value={block.method_ids} onChange={withIndicators} />
      </Row>
      <Row label="Stages">
        <div className="flex min-w-0 flex-col gap-1">
          <label className="flex items-center gap-1 text-sm">
            <input
              type="checkbox"
              checked={block.stages === null}
              onChange={(event) => set({ stages: event.target.checked ? null : [] })}
            />
            Every stage of the model
          </label>
          {block.stages === null ? null : (
            <StagesPicker
              report={report}
              alias={block.alias}
              label="Stages"
              value={block.stages}
              ordered
              onChange={(stages) => set({ stages })}
            />
          )}
        </div>
      </Row>
      <Row label="Total">
        <label htmlFor={totalId} className="sr-only">
          Total
        </label>
        <Switch id={totalId} checked={block.total} onCheckedChange={(total) => set({ total })} />
      </Row>
      <Row label="Figures">
        <Choice label="Figures" value={block.digits} options={FIGURES} onChange={(digits) => set({ digits })} />
      </Row>
      <LabelsFields
        label="Short names"
        names={block.method_ids}
        shownOf={(id) => report.methods.find((method) => method.id === id)?.short_label ?? id}
        labels={block.labels}
        onChange={(labels) => set({ labels })}
      />
    </>
  )
}

function ParameterTableFields({ report, block, set }: { report: HydratedReport; block: ParameterTableBlock; set: Setter }) {
  const withNames = (names: string[]): void => set({ names, labels: labelsFor(block.labels, names) })
  return (
    <>
      <Row label="Source">
        <SourcePicker report={report} value={block.alias} onChange={(alias) => set({ alias })} />
      </Row>
      <Row label="Which">
        <Choice
          label="Which"
          value={block.only ?? ''}
          options={PARAMETER_ONLY}
          onChange={(only) => set({ only: only === '' ? null : only })}
        />
      </Row>
      <Row label="Names">
        <div className="flex min-w-0 flex-col gap-1">
          <label className="flex items-center gap-1 text-sm">
            <input
              type="checkbox"
              checked={block.names === null}
              onChange={(event) => set({ names: event.target.checked ? null : [] })}
            />
            Every parameter
          </label>
          {block.names === null ? null : (
            <ParametersPicker report={report} alias={block.alias} value={block.names} onChange={withNames} />
          )}
        </div>
      </Row>
      <Row label="Figures">
        <Choice label="Figures" value={block.digits} options={FIGURES} onChange={(digits) => set({ digits })} />
      </Row>
      <LabelsFields
        label="What each is"
        names={block.names ?? Object.keys(block.labels)}
        shownOf={(name) => name}
        labels={block.labels}
        onChange={(labels) => set({ labels })}
      />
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
        <Choice
          label="Study"
          value={block.mode}
          options={STUDIES}
          words={STUDY_WORDS}
          onChange={(mode) => set({ mode })}
        />
      </Row>
      {block.mode === 'monte_carlo' ? (
        <>
          <Row label="Run">
            <RunPicker report={report} alias={block.alias} value={block.run_id} onChange={(run_id) => set({ run_id })} />
          </Row>
          <Row label="Draw">
            <Choice label="Draw" value={block.draw} options={DRAWS} onChange={(draw) => set({ draw })} />
          </Row>
        </>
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

function KeyResultFields({ report, block, set }: { report: HydratedReport; block: KeyResultBlock; set: Setter }) {
  const rewrite = (at: number, patch: Partial<ResultFact>): void =>
    set({ facts: block.facts.map((fact, index) => (index === at ? { ...fact, ...patch } : fact)) })
  return (
    <>
      <Row label="Source">
        <SourcePicker report={report} value={block.alias} onChange={(alias) => set({ alias })} />
      </Row>
      <Row label="Indicator">
        <IndicatorPicker report={report} sources={[block.alias]} search="" value={block.method_id} onChange={(method) => set({ method_id: method.id })} />
      </Row>
      <Row label="Figures">
        <Choice label="Figures" value={block.digits} options={FIGURES} onChange={(digits) => set({ digits })} />
      </Row>
      <Row label="Per">
        <MetadataKeyPicker report={report} alias={block.alias} label="Per" none="From the demand" value={block.per} onChange={(per) => set({ per })} />
      </Row>
      <Row label="Facts">
        <div className="flex min-w-0 flex-col gap-1">
          {block.facts.map((fact, at) => (
            <div key={at} className="flex min-w-0 flex-wrap items-center gap-1">
              <Input aria-label="Fact label" className={FIELD} value={fact.label} onChange={(event) => rewrite(at, { label: event.target.value })} />
              <MetadataKeyPicker
                report={report}
                alias={block.alias}
                label="Fact key"
                value={fact.key === '' ? null : fact.key}
                onChange={(key) => rewrite(at, { key: key ?? '' })}
              />
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label="Remove the fact"
                onClick={() => set({ facts: block.facts.filter((_, index) => index !== at) })}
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
            disabled={block.facts.length >= FACT_LIMIT}
            onClick={() => set({ facts: [...block.facts, { label: '', key: '' }] })}
          >
            Add a fact
          </Button>
        </div>
      </Row>
    </>
  )
}

function GraphFields({ report, block, set }: { report: HydratedReport; block: ModelGraphBlock; set: Setter }) {
  return (
    <>
      <Row label="Source">
        <SourcePicker report={report} value={block.alias} onChange={(alias) => set({ alias })} />
      </Row>
      <Row label="Indicator">
        <IndicatorPicker report={report} sources={[block.alias]} search="" value={block.method_id} onChange={(method) => set({ method_id: method.id })} />
      </Row>
    </>
  )
}

function ImageFields({ report, block, set }: { report: HydratedReport; block: ProductImageBlock; set: Setter }) {
  return (
    <>
      <Row label="Alt">
        <Input aria-label="Alt" className={FIELD} value={block.alt} onChange={(event) => set({ alt: event.target.value })} />
      </Row>
      <Row label="Credit">
        <Input aria-label="Credit" className={FIELD} value={block.credit} onChange={(event) => set({ credit: event.target.value })} />
      </Row>
      <Row label="Image">
        <UploadImage report={report} blockId={block.id} />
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
export function BlockSettings({
  report,
  draft,
  onApply,
}: {
  report: HydratedReport
  draft: BlockDraft
  onApply: (block: ReportBlock) => void
}) {
  const block = draft.draft
  const standing = draft.standing
  const prose = useContext(ProseEditingContext)
  const caption = useRef<HTMLInputElement | null>(null)
  const titleRef = useRef(block.title)
  titleRef.current = block.title
  const selection = useRef<{ start: number; end: number } | null>(null)
  const pending = useRef<number | null>(null)
  const target = useRef<ProseTarget>({
    insert: (figure) => {
      const current = titleRef.current
      const held = selection.current
      const start = held === null ? current.length : Math.min(held.start, current.length)
      const end = held === null ? current.length : Math.min(held.end, current.length)
      draft.set({ title: current.slice(0, start) + figure.placeholder + current.slice(end) })
      const at = start + figure.placeholder.length
      selection.current = { start: at, end: at }
      pending.current = at
    },
  })
  const remember = (): void => {
    const element = caption.current
    if (element === null) return
    selection.current = {
      start: element.selectionStart ?? titleRef.current.length,
      end: element.selectionEnd ?? titleRef.current.length,
    }
  }
  useEffect(() => {
    const at = pending.current
    if (at === null) return
    const element = caption.current
    if (element === null) return
    element.focus()
    element.setSelectionRange(at, at)
    selection.current = { start: at, end: at }
    pending.current = null
  }, [block.title])
  const stored = report.document.groups.flatMap((group) => group.blocks).find((one) => one.id === block.id)?.title
  const answered = report.blocks[block.id]
  const printed = answered === undefined || stored === undefined || block.title !== stored || answered.title === stored ? null : answered.title
  const incomplete = report.check.incomplete.find((entry) => entry.block_id === block.id)
  const untitled = captionsOf(report)[block.id]
  return (
    <section aria-label="Settings" className="flex min-w-0 flex-col gap-2">
      {standing.kind === 'moved' ? <MovedNotice what="block" onKeep={draft.keepMine} onTake={draft.takeCurrent} /> : null}
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{KIND_NAMES[block.kind]}</p>
      <Row label="Caption">
        <Input
          ref={caption}
          aria-label="Caption"
          className={FIELD}
          value={block.title}
          onFocus={() => {
            remember()
            prose?.hold(target.current)
          }}
          onBlur={() => {
            if (prose?.target === target.current) prose.hold(null)
          }}
          onClick={remember}
          onKeyUp={remember}
          onSelect={remember}
          onChange={(event) => {
            draft.set({ title: event.target.value })
            selection.current = {
              start: event.target.selectionStart ?? event.target.value.length,
              end: event.target.selectionEnd ?? event.target.value.length,
            }
          }}
        />
      </Row>
      {printed === null ? null : (
        <div className={ROW} aria-label="Title preview">
          <span />
          {printed === '' ? (
            <p className="text-xs text-warning">
              {untitled === undefined || untitled === '' ? null : <span>{untitled}</span>}
              {untitled === undefined || untitled === '' ? null : ' · '}
              <span>{incomplete?.reason ?? ''}</span>
            </p>
          ) : (
            <p className="text-xs text-muted-foreground">{printed}</p>
          )}
        </div>
      )}
      <Fields report={report} block={block} set={draft.set} />
      {showsAs(block) ? (
        <>
          <Row label="Show as">
            <Choice label="Show as" value={block.show_as} options={SHOW_AS} onChange={(show_as) => draft.set({ show_as })} />
          </Row>
          <Row label="Figures">
            <Choice label="Figures" value={block.digits} options={FIGURES} onChange={(digits) => draft.set({ digits })} />
          </Row>
        </>
      ) : null}
      <Row label="Width">
        <Choice
          label="Width"
          value={block.width}
          options={widthOptions(block.kind)}
          onChange={(width) => draft.set({ width })}
        />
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

