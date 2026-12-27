export type Scheme = 'ecoinvent' | 'olca'
export interface Database {
  name: string
  elementary_flows: string
  scheme: Scheme
  version: string
  system_model: string
  fingerprint: string | null
  revision: number | null
}
export interface ListedDatabase extends Database { processes: number }
export interface BackgroundRef { kind: 'background'; database: string; id: string }
export interface ForegroundRef { kind: 'foreground'; code: string }
export interface SystemRef { kind: 'system'; product_system_id: string; at_hash: string | null; case: string | null }
export interface LinkedProcessRef { kind: 'linked'; product_system_id: string; at_hash: string; code: string }
export interface LinkedLoop { product_system_id: string; at_hash: string; codes: string[] }
export interface ElementaryFlowRef { kind: 'elementary_flow'; database: string; id: string }
export type ExchangeInput = BackgroundRef | ForegroundRef | SystemRef | ElementaryFlowRef
export type ExchangeType = 'production' | 'product' | 'waste' | 'elementary'
export type UncertaintyType = 'lognormal' | 'normal' | 'uniform' | 'triangular'
export interface Uncertainty { type: UncertaintyType; params: Record<string, number | boolean> }
export interface Exchange {
  id: string
  type: ExchangeType
  name: string
  amount: number
  unit: string
  input: ExchangeInput | null
  formula: string | null
  comment: string | null
  uncertainty: Uncertainty | null
  avoided: boolean
}
export type Json = string | number | boolean | null | Json[] | { [key: string]: Json }
export interface Process {
  id: string
  code: string
  name: string
  unit: string
  location: string
  reference_product: string
  treats_waste: boolean
  comment: string | null
  metadata: Record<string, Json>
  exchanges: Exchange[]
}
export interface Parameter {
  name: string
  value: number | null
  formula: string | null
  unit: string
  description: string
  uncertainty: Uncertainty | null
}
export interface Case { name: string; description: string; values: Record<string, number> }
export interface CaseRow { parameter: string; values: (number | null)[] }
export interface CaseMatrix { cases: string[]; rows: CaseRow[] }
export interface ParameterSpace { parameters: Parameter[]; values: Record<string, number>; cases: Case[]; matrix: CaseMatrix }
export interface ExchangeOverride {
  kind: 'exchange'
  exchange_id: string
  amount: number | null
  multiplier: number | null
  input: BackgroundRef | ForegroundRef | null
  name: string | null
}
export interface ParameterOverride { kind: 'parameter'; name: string; value: number }
export type Override = ExchangeOverride | ParameterOverride
export interface Scenario {
  name: string
  description: string
  overrides: Override[]
  base_hash: string | null
}
export type CopiedFromPlace = 'engine' | 'cloud'
export interface CopiedFrom { place: CopiedFromPlace; source: string; id: string; hash: string }
export interface PendingCopy {
  id: string
  product_system_id: string
  system_name: string
  organisation: string
  organisation_name: string
  hash: string
  created: string
}
export interface WaitingCopy extends PendingCopy {
  reach: Reach
  confirms: boolean
  why: string | null
  steps: string | null
}
export interface CloudCopy { id: string; hash: string }
export interface ProductSystem {
  id: string
  name: string
  description: string
  notes: string
  database: Database
  processes: Process[]
  parameters: Parameter[]
  cases: Case[]
  scenarios: Scenario[]
  reference_process: string | null
  protected: boolean
  copied_from: CopiedFrom | null
  hash: string | null
}
export type ActorKind = 'agent' | 'person' | 'service'
export interface Person { id: string; name: string | null }
export interface Actor { kind: ActorKind; id: string | null; name: string | null; on_behalf_of?: Person }
export type Source = 'mcp' | 'openlca' | 'import' | 'handover' | 'tables' | 'copy'
export type Entity = 'product_system' | 'process' | 'exchange' | 'parameter' | 'case' | 'scenario'
export type ChangeOp = 'add' | 'update' | 'delete'
export interface Change {
  op: ChangeOp
  entity: Entity
  id: string
  field: string | null
  before: Json | null
  after: Json | null
}
export interface LogEntry {
  seq: number
  timestamp: string
  actor: Actor
  source: Source
  base_hash: string | null
  result_hash: string
  changes: Change[]
  message: string
}
export interface Unchanged { message: string }
export type Effect = 'read' | 'write' | 'delete' | 'compute'
export type Origin = 'agent' | 'view'
export type SummaryKind = 'background' | 'elementary_flow'
export interface SummaryItem { label: string; detail: string | null; kind: SummaryKind | null; database: string | null; ref: string | null }
export interface SummaryScore { method: string; value: number; unit: string }
export interface Summary { count: number | null; more: boolean; noun: string; items: SummaryItem[]; scores: SummaryScore[]; demand: DemandItem[] | null }
export type CallOutcome = 'ok' | 'error'
export interface Call {
  id: string
  agent: string
  client: string
  person?: Person
  origin: Origin
  tool: string
  effect: Effect
  arguments: { [key: string]: Json }
  product_system_id: string | null
  at_hash: string | null
  entry_seq: number | null
  started_at: string
  duration_ms: number
  outcome: CallOutcome
  summary: Summary | null
  error: ErrorEnvelope | null
}
export interface AgentSummary { agent: string; client: string; origin: Origin; first_call_at: string; last_call_at: string; calls: number; product_system_id: string | null }
export interface Rerun { result: Json; at_hash: string | null; hash_now: string | null }
export interface Value<T> { value: T }
export type RequestKind = 'approve' | 'return' | 'edit'
export type Resolution = 'accepted' | 'overridden'
export interface Outcome { timestamp: string; actor: Actor; resolution: Resolution; message: string }
export interface Request {
  id: string
  seq: number
  timestamp: string
  actor: Actor
  kind: RequestKind
  at_hash: string
  message: string
  entity: Entity | null
  entity_id: string | null
  outcome: Outcome | null
  open: boolean
}
export interface RequestDraft {
  actor?: string
  kind: RequestKind
  at_hash: string
  message: string
  entity?: Entity
  entity_id?: string
}
export interface SystemCard { id: string; name: string; description: string; database: string; hash: string; treats_waste: boolean; protected: boolean; copied_from: CopiedFrom | null; view_url: string | null }
export interface SystemRow { system: SystemCard; processes: number; last: LogEntry; validation: ValidationReport | null; unvalidated: ErrorEnvelope | null; open_requests: number }
export interface Answer<T> { value: T; hint: string | null; view_url: string | null }
export interface Listing<T> { items: T[]; has_more: boolean; next_cursor: string | null; hint: string | null; view_url: string | null }
export interface LabelledMethod extends Method { short_label: string }
export interface MethodListing extends Listing<LabelledMethod> { weighting_sets: Record<string, (string | null)[]> }
export interface InventoryListing extends Listing<InventoryRow> { database: Database; credit_loops: string[][]; linked_credit_loops: LinkedLoop[]; floor: number; dropped: number; variant: string | null }
export interface Port { exchange_id: string; y: number }
export interface CardGeometry { width: number; header_height: number; section_padding: number; section_label: number; row_height: number }
export interface Placement {
  code: string
  x: number
  y: number
  width: number
  height: number
  depth: number
  shown_inputs: number
  shown_outputs: number
  folded_inputs: number
  folded_outputs: number
  held: boolean
  placed_by: ActorKind | null
  inputs: Port[]
  outputs: string[]
  output: number
  activity: number | null
  scaled: Record<string, number> | null
}
export interface Region { x: number; y: number; width: number; height: number }
export interface StageRegions { stage: string; codes: string[]; regions: Region[] }
export interface SharedSupplier { code: string; processes: number; stages: number }
export interface Label { x: number; y: number; width: number; height: number; per_unit: string; scaled: string | null; formula: string | null }
export interface Route { provider: string; consumer: string; exchange_id: string; points: [number, number][]; label: Label }
export type TroubleKind = 'cards_overlap' | 'edge_through_card' | 'edges_overlap' | 'edge_backwards' | 'edges_cross' | 'label_overlap'
export interface Trouble { kind: TroubleKind; message: string; codes: string[]; exchange_ids: string[] }
export interface Arrangement { kind: 'arrangement'; map: string | null; cards: Placement[]; edges: Route[]; troubles: Trouble[]; score: number; bounds: Record<string, number>; scaling: string | null; stages: StageRegions[]; shared_suppliers: SharedSupplier[]; card: CardGeometry }
export interface SystemRead extends Answer<ProductSystem> { kind: 'full'; open_requests: number; uncertain_reads: Record<string, string[]> }
export interface Method {
  id: string
  tuple: string[]
  spec: string
  unit: string
  impact_method: string
  impact_category: string
  indicator: string
  direction: Side | null
  caveat: string | null
}
export interface Score { value: number; unit: string; method_id: string }
export interface WeightingFactor { method_id: string; normalisation: number | null; weighting: number | null }
export interface WeightingSet { impact_method: string; name: string | null; unit: string | null; factors: WeightingFactor[] }
export interface Total {
  impact_method: string
  weighting_set: string | null
  position: number
  unit: string | null
  value: number | null
  categories: string[]
  normalised_by_zero: string[]
  reason: string | null
  value_choices: string
}
export interface PairedDelta { delta_abs: number; delta_pct: number | null; delta_ci95: [number, number] | null }
export interface VariantScores { name: string; scores: Score[]; deltas: number[]; totals: Total[]; total_deltas: (number | null)[]; credit_loops: string[][]; linked_credit_loops: LinkedLoop[]; uncertainty: MonteCarloResult | null; paired_deltas: PairedDelta[] | null }
export type Scope = 'full' | 'biosphere_only'
export interface MonteCarloDefaults { n_min: number; n_max: number; rel_se_target: number; seed: number }
export interface MonteCarloConfig extends MonteCarloDefaults { scope: Scope; n: number | null }
export interface MonteCarloSummary {
  n: number
  mean: number
  median: number
  median_ci95: [number, number] | null
  percentiles: [number, number]
  rel_se: number | null
}
export interface Histogram { low: number; high: number; counts: number[] }
export interface MonteCarloCategory { method_id: string; summary: MonteCarloSummary; samples: number[] | null; histogram: Histogram | null }
export interface MonteCarloTotal {
  impact_method: string
  weighting_set: string | null
  position: number
  unit: string | null
  categories: string[]
  normalised_by_zero: string[]
  summary: MonteCarloSummary | null
  samples: number[] | null
  histogram: Histogram | null
  reason: string | null
  value_choices: string
}
export type Stopped = 'target' | 'ceiling' | 'fixed' | 'cancelled'
export interface DrawnCount { there: number; carried: number; drawn: number; held: number }
export interface Drawn { parameters: DrawnCount; foreground: DrawnCount; background: DrawnCount }
export interface MonteCarloResult { database: Database; n: number; stopped: Stopped; gating_method: string | null; constant: string[]; indistinguishable_from_zero: string[]; scope: Scope; drawn: Drawn; credit_loops: string[][]; dropped_draws: number[]; dropped_loops: string[][]; dropped_background: string[]; linked_credit_loops: LinkedLoop[]; dropped_linked_loops: LinkedLoop[]; categories: MonteCarloCategory[]; totals: MonteCarloTotal[] }
export interface PinBehind { product_system_id: string; name: string; at_hash: string }
export interface ImpactResult { product_system: string; database: Database; methods: Method[]; scores: Score[]; demand: DemandItem[]; totals: Total[]; credit_loops: string[][]; linked_credit_loops: LinkedLoop[]; links_behind: PinBehind[]; credit_inside: string[]; variants: VariantScores[]; uncertainty: MonteCarloResult | null; product_system_id: string | null; at_hash: string | null }
export type RunStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
export interface RunProgress { iterations: number; worst_rel_se: number | null }
export interface Run {
  id: string
  product_system_id: string
  at_hash: string
  demand: DemandItem[]
  methods: Method[]
  weighting_sets: WeightingSet[]
  config: MonteCarloConfig
  separate: Separate
  status: RunStatus
  progress: RunProgress
  result: MonteCarloResult | null
  error: ErrorEnvelope | null
  posted_at: string
  started_at: string | null
  finished_at: string | null
  cancel_requested: boolean
  pid: number | null
  open: boolean
}
export type RunState = Omit<Run, 'result'>
export interface DemandItem { ref: BackgroundRef | ForegroundRef; amount: number }
export type SourceName = 'openlca' | 'uslci' | 'bafu' | 'ecoinvent'
export type CredentialKind = 'ecoinvent' | 'nexus'
export type InstallStatus = 'queued' | 'running' | 'terms' | 'done' | 'failed' | 'cancelled'
export interface AccountName { name: string; phrase: string }
export interface DatabaseSource {
  name: SourceName
  versions: string[]
  system_models: string[]
  credential: CredentialKind | null
  terms: boolean
  held: boolean
  account: AccountName | null
}
export interface Credential { username: string; password: string; token?: string }
export type Reach = 'here' | 'bridge' | 'network'
export type LogoKind = 'png' | 'jpeg'
export interface BrandLogo { kind: LogoKind; sha256: string }
export interface Brand { name: string; primary: string; accent: string; logo: BrandLogo | null }
export interface AccountEntry {
  reach: Reach
  here: boolean
  why: string | null
  steps: string | null
  page: string | null
}
export interface InstallProgress { step: string; count: number | null }
export interface InstallTerms { licence: string; citation: string }
export interface InstallDraft {
  source: SourceName
  actor: Actor
  version: string | null
  system_model: string | null
  replace: boolean
  accept_terms: boolean
  package: string | null
  name: string | null
  drop_unlinked: boolean
}
export interface Install {
  id: string
  draft: InstallDraft
  status: InstallStatus
  progress: InstallProgress | null
  summary: Record<string, Json> | null
  terms: InstallTerms | null
  error: ErrorEnvelope | null
  posted_at: string
  started_at: string | null
  finished_at: string | null
  cancel_requested: boolean
  pid: number | null
  open: boolean
}
export interface ServerInfo {
  client: { name: string; version: string } | null
  person: Person | null
  account: string | null
  version: string
  place: string
  update: string | null
  data_dir: string | null
  systems_dir: string | null
}
export interface Hotspot { rank: number; ref: BackgroundRef | ForegroundRef | LinkedProcessRef; name: string; location: string | null; reference_product: string; score: number; fraction: number | null }
export interface FlowHotspot { rank: number; flow: ElementaryFlowRef; name: string; compartment: CompartmentName; sub_compartment: string | null; amount: number; unit: string; score: number; fraction: number | null }
export type TreeKind = 'process' | 'elementary_flow' | 'remainder'
export interface TreeNode {
  kind: TreeKind
  ref: BackgroundRef | ForegroundRef | LinkedProcessRef | ElementaryFlowRef | null
  name: string
  location: string | null
  score: number
  fraction: number | null
  level: number
  children: TreeNode[]
}
export type Decomposition = 'process' | 'path' | 'flow' | 'stage'
export type AvoidedType = 'product' | 'waste'
export interface AvoidedPart {
  taken_by: ForegroundRef | LinkedProcessRef
  taken_by_name: string
  stage: string | null
  exchange_id: string
  type: AvoidedType
  ref: BackgroundRef | ForegroundRef | LinkedProcessRef
  name: string
  location: string | null
  score: number
  counted: boolean
}
export type StageInputKind = 'process' | 'remainder'
export interface StageInput {
  kind: StageInputKind
  ref: BackgroundRef | ForegroundRef | LinkedProcessRef | null
  name: string
  location: string | null
  score: number
  fraction: number | null
}
export interface StageProcess {
  ref: ForegroundRef | LinkedProcessRef
  name: string
  location: string | null
  score: number
  fraction: number | null
  direct: number
  inputs: StageInput[]
}
export interface StagePart {
  stage: string | null
  score: number
  fraction: number | null
  processes: StageProcess[]
}
export interface Cut {
  cutoff: number
  below: number
  below_burdens: number
  below_credits: number
  unlisted: number
  unlisted_burdens: number
  unlisted_credits: number
}
export interface ContributionResult {
  database: Database
  by: Decomposition
  method: Method
  total: Score
  credit_loops: string[][]
  linked_credit_loops: LinkedLoop[]
  credit_inside: string[]
  processes?: Hotspot[]
  root?: TreeNode
  truncated?: boolean
  flows?: FlowHotspot[]
  stages?: StagePart[]
  avoided_products?: AvoidedPart[]
  without_avoided?: Score | null
  avoided_total?: Score
  cut?: Cut
  variant: string | null
  product_system_id: string | null
  at_hash: string | null
}
export type FlowType = 'emission' | 'natural resource' | 'inventory indicator' | 'economic'
export type CompartmentName = 'air' | 'water' | 'soil' | 'immaterial' | 'natural resource' | 'economic' | 'inventory indicator'
export type Side = 'input' | 'output'
export type InventoryOrder = 'compartment' | 'amount'
export interface InventoryRow {
  flow: ElementaryFlowRef
  name: string
  compartment: CompartmentName
  sub_compartment: string | null
  flow_type: FlowType
  side: Side
  unit: string
  amount: number
  source: ForegroundRef | LinkedProcessRef | null
}
export interface ElementaryFlow {
  ref: ElementaryFlowRef
  name: string
  compartment: CompartmentName
  sub_compartment: string | null
  unit: string
  flow_type: FlowType
  side: Side
  cas_number: string | null
  cas_as_published: string | null
  synonyms: string[]
}
export interface ValidationCase { id: string; passed: boolean; detail: string | null }
export interface ValidationIssue { case: string; code: string; message: string; process_codes: string[]; suggestion: string }
export interface ValidationReport { is_valid: boolean; target: string | null; roots: string[]; cases: ValidationCase[]; errors: ValidationIssue[] }
export interface ProcessHit { ref: BackgroundRef; name: string; reference_product: string; treats_waste: boolean; location: string | null; unit: string; category: string | null; relevance: number }
export interface ElementaryFlowHit {
  ref: ElementaryFlowRef
  name: string
  compartment: CompartmentName
  sub_compartment: string | null
  unit: string
  flow_type: FlowType
  cas_number: string | null
  cas_as_published: string | null
}
export interface BackgroundExchange {
  input: BackgroundRef | ElementaryFlowRef | null
  type: ExchangeType
  side: Side
  reference: boolean
  flow: string
  supplier: string | null
  supplier_location: string | null
  amount: number
  unit: string
  cut_off: string | null
}
export interface BackgroundProcess {
  ref: BackgroundRef
  name: string
  reference_product: string
  treats_waste: boolean
  location: string | null
  unit: string
  classifications: string[]
  comment: string | null
  url: string | null
  exchanges: BackgroundExchange[] | null
}
export interface Page<T> {
  items: T[]
  has_more: boolean
  next_cursor: string | null
  total: number | null
  previous_cursor: string | null
}
export interface DatabaseSummary {
  processes: number
  elementary_flows: number
  indicators: number
  units: number
  locations: number
}
export interface ClassificationScheme { scheme: string; processes: number; values: number }
export interface ClassificationNode {
  id: string
  label: string
  code: string | null
  name: string | null
  value: string | null
  own: number
  processes: number
  children: ClassificationNode[]
}
export interface SubCompartment { name: string; flow_count: number }
export interface Compartment { name: CompartmentName; flow_count: number; sub_compartments: SubCompartment[] }
export interface MethodCategory { name: string; indicators: Method[] }
export interface MethodFamily { name: string; categories: MethodCategory[] }
export interface Factor {
  flow: ElementaryFlowRef
  name: string
  compartment: CompartmentName
  sub_compartment: string | null
  unit: string
  factor: number
  published: number
}
export type VocabularyKind = 'units' | 'locations' | 'compartments' | 'impact_methods' | 'impact_categories'
export interface Term { value: string; detail: string | null }
export interface ErrorEnvelope { error: string; message: string; details: Record<string, Json> }
export type EventKind = 'entry' | 'request' | 'resolution' | 'deleted' | 'run' | 'call' | 'layout' | 'install' | 'report'
export interface StreamEvent { kind: EventKind; product_system_id: string | null; entry: LogEntry | null; request: Request | null; run: Run | null; call: Call | null; install: Install | null; report_id: string | null }
export interface ImpactArguments {
  method_id?: string
  impact_method?: string
  demand?: DemandItem[]
  variants?: string[]
}
export interface ContributionArguments {
  by: Decomposition
  method_id?: string
  impact_method?: string
  variant?: string
  demand?: DemandItem[]
  top_n?: number
  max_level?: number
  max_nodes?: number
  cutoff?: number
}
export interface InventoryArguments { demand?: DemandItem[]; side?: Side; order?: InventoryOrder; compartment?: string; query?: string; limit?: number; cursor?: string; variant?: string }
export interface StartRunArguments { method_id?: string; impact_method?: string; demand?: DemandItem[]; monte_carlo?: Partial<MonteCarloConfig> }

export type ShowAs = 'chart' | 'table' | 'both'
export type BlockWidth = 'full' | 'half'
export type ImageKind = 'png' | 'jpeg'
export type BlockKind = 'comparison_matrix' | 'portfolio_rollup' | 'contribution' | 'difference_attribution' | 'sensitivity' | 'compliance_gate' | 'source_table' | 'stage_matrix' | 'parameter_table' | 'narrative' | 'key_result' | 'model_graph' | 'product_image'
export type RollupGrouping = 'source' | 'role' | 'stage' | 'direct_vs_upstream'
export type StageOrder = 'chain' | 'ranked'
export type CaseOrder = 'given' | 'ranked'
export type BandMark = 'dot' | 'diamond' | 'triangle'
export type SensitivityMode = 'monte_carlo' | 'tornado' | 'curve' | 'breakeven'
export type SensitivityDraw = 'interval' | 'distribution'
export type GateCheck = 'hash_currency' | 'method_consistency' | 'database_consistency' | 'source_states' | 'prose_bindings' | 'narrative_staleness' | 'required_metadata'
export type NoticeWhen = 'always' | 'failing'
export type RankOrder = 'ascending' | 'descending'
export type Sign = 'positive' | 'negative' | 'zero'
export type ReportFormat = 'pdf' | 'xlsx' | 'json'
export type Language = 'en' | 'es'
export type ParameterOnly = 'uncertain' | 'changed'
export type SourceState = 'ok' | 'system_missing' | 'version_missing' | 'variant_missing' | 'variant_stale' | 'link_missing' | 'link_invalid' | 'database_missing' | 'other_build' | 'no_reference_process' | 'stage_missing' | 'nothing_counted' | 'shared_taking' | 'loop_without_credit'
export type BlockState = 'ok' | 'partial' | 'unavailable' | 'not_available'
export type BlockCause = 'outside_the_engine' | 'source_unread' | 'method_missing' | 'score_missing' | 'share_undefined' | 'no_rows' | 'run_missing' | 'run_moved' | 'run_unfinished' | 'run_other_demand' | 'run_other_boundary' | 'variant_without_run' | 'figure_missing' | 'figure_unstated' | 'metadata_missing' | 'no_stages' | 'stage_missing' | 'parameter_missing' | 'sources_differ' | 'does_not_close' | 'prompt_unanswered'
export type GateOutcome = 'pass' | 'warn' | 'fail'
export type StalenessGrade = 'none' | 'review' | 'rewrite' | 'broken'
export type FigureLabel = 'figure' | 'table'
export type ChartKind = 'bars' | 'interval' | 'distribution' | 'waterfall' | 'steps' | 'points'
export type AttributionAxis = 'stage'
export type LeadRunStyle = 'plain' | 'strong' | 'code'
export interface ReportedSeparately { avoided_products: boolean | null; stages: string[] | null; label: string }

export interface Holding { avoided: string[]; stages: string[]; only_avoided: string[]; avoided_in: (string | null)[]; unstaged: boolean }
export interface Separate { avoided_products: boolean; stages: string[] }
export interface SourceRef {
  alias: string
  label: string
  product_system_id: string
  content_hash: string | null
  variant: string | null
  quantity: number
  role: string | null
  metadata: Record<string, Json>
  reported_separately: ReportedSeparately | null
}
export interface RankClaim { order: RankOrder; terms: string[] }
export interface SignClaim { term: string; sign: Sign }
export interface GateNotice { text: string; when: NoticeWhen }
export interface CaseBand { title: string; note: string; aliases: string[] }
export interface ComparisonBlock { kind: 'comparison_matrix'; id: string; title: string; show_as: ShowAs; width: BlockWidth; digits: number; aliases: string[]; method_ids: string[]; base: string | null; bands: CaseBand[]; order: CaseOrder }
export interface RollupBlock { kind: 'portfolio_rollup'; id: string; title: string; show_as: ShowAs; width: BlockWidth; digits: number; aliases: string[]; method_id: string; by: RollupGrouping; order: StageOrder }
export interface ContributionBlock {
  kind: 'contribution'
  id: string
  title: string
  show_as: ShowAs
  width: BlockWidth
  digits: number
  alias: string
  method_id: string
  by: Decomposition | 'sankey'
  stage: string | null
  order: StageOrder
  top_n: number
  cutoff: number
  max_level: number
  max_nodes: number
}
export interface AttributionBlock { kind: 'difference_attribution'; id: string; title: string; show_as: ShowAs; width: BlockWidth; digits: number; base_alias: string; other_alias: string; method_id: string; by: AttributionAxis | null }
export interface SensitivityBlock { kind: 'sensitivity'; id: string; title: string; show_as: ShowAs; width: BlockWidth; digits: number; alias: string; mode: SensitivityMode; run_id: string | null; draw: SensitivityDraw }
export interface GateBlock { kind: 'compliance_gate'; id: string; title: string; width: BlockWidth; checks: GateCheck[]; required_metadata: Record<string, string[]>; notices: GateNotice[] }
export interface SourceTableBlock { kind: 'source_table'; id: string; title: string; width: BlockWidth }
export interface StageMatrixBlock { kind: 'stage_matrix'; id: string; title: string; width: BlockWidth; digits: number; alias: string; method_ids: string[]; stages: string[] | null; labels: Record<string, string>; total: boolean }
export interface ParameterTableBlock { kind: 'parameter_table'; id: string; title: string; width: BlockWidth; digits: number; alias: string; names: string[] | null; only: ParameterOnly | null; labels: Record<string, string> }
export interface ResultFact { label: string; key: string }
export interface KeyResultBlock { kind: 'key_result'; id: string; title: string; width: BlockWidth; alias: string; method_id: string; digits: number; per: string | null; facts: ResultFact[] }
export interface ModelGraphBlock { kind: 'model_graph'; id: string; title: string; width: BlockWidth; alias: string; method_id: string }
export interface ProductImageBlock { kind: 'product_image'; id: string; title: string; width: BlockWidth; alt: string; credit: string }
export interface NarrativeBlock {
  kind: 'narrative'
  id: string
  title: string
  width: BlockWidth
  body: string
  prompt: string
  declared_ranks: RankClaim[]
  declared_signs: SignClaim[]
  pinned: Record<string, number | string>
  pinned_hashes: Record<string, string>
  pinned_sources: Record<string, PinnedSource>
}
export interface PinnedSource { avoided_products: boolean; stages: string[]; label: string }
export type ReportBlock = ComparisonBlock | RollupBlock | ContributionBlock | AttributionBlock | SensitivityBlock | GateBlock | SourceTableBlock | StageMatrixBlock | ParameterTableBlock | KeyResultBlock | ModelGraphBlock | ProductImageBlock | NarrativeBlock
export type GroupPlace = 'section' | 'opening'
export interface NamedGroup { id: string; title: string; description: string; place: GroupPlace; blocks: ReportBlock[] }
export interface ReportCover { client: string; author: string; version: string; date: string }
export interface ReportImage { kind: ImageKind; sha256: string; width: number; height: number }
export interface TitlePins { figures: Record<string, number | string>; hashes: Record<string, string>; sources: Record<string, PinnedSource> }
export type TextSize = 'small' | 'normal' | 'large'
export type Spacing = 'narrow' | 'normal' | 'wide'
export type Paper = 'a4' | 'letter'
export interface LookSettings {
  text_size: TextSize | null
  margins: Spacing | null
  spacing: Spacing | null
  paper: Paper | null
  primary: string | null
  accent: string | null
  contents: boolean | null
  section_page: boolean | null
  appendix: string | null
}
export interface TakenTemplate { id: string; revision: number; name: string; look: string; settings: LookSettings }
export interface ReportDocument {
  id: string
  title: string
  description: string
  language: Language
  look: string | null
  settings: LookSettings
  template: TakenTemplate | null
  cover: ReportCover
  sources: SourceRef[]
  groups: NamedGroup[]
  images: Record<string, ReportImage>
  title_pins: Record<string, TitlePins>
}
export interface GroupHeading { id: string; title: string; number: string | null }
export interface ReportSummary {
  id: string
  title: string
  seq: number
  updated_at: string
  updated_by: Actor
  sources: SourceRef[]
  groups: GroupHeading[]
  block_count: number
}
export interface ListedReport extends ReportSummary { moved: string[] }
export interface ReportLogEntry { seq: number; timestamp: string; actor: Actor; message: string }
export interface TemplateSummary {
  id: string
  name: string
  description: string
  language: Language
  look: string
  revision: number
  retired: boolean
  updated_at: string
  updated_by: Actor
  groups: string[]
}
export interface Outline {
  methods: string[]
  groups: TemplateGroup[]
}
export interface TemplateGroup {
  id: string
  title: string
  description: string
  place: GroupPlace
  entries: TemplateEntry[]
}
export interface MonteCarloEntry {
  kind: 'monte_carlo_entry'
  id: string
  title: string
  width: BlockWidth
  show_as: ShowAs
  digits: number
  alias: string
  draw: SensitivityDraw
}
export interface StageInputsEntry {
  kind: 'stage_inputs_entry'
  id: string
  title: string
  width: BlockWidth
  show_as: ShowAs
  digits: number
  alias: string
  method_id: string
  top_n: number
  cutoff: number
}
export type TemplateEntry = ReportBlock | MonteCarloEntry | StageInputsEntry
export interface ReportTemplate {
  id: string
  name: string
  description: string
  language: Language
  look: string
  settings: LookSettings
  outline: Outline
}
export interface StoredTemplate {
  document: ReportTemplate
  log: ReportLogEntry[]
  retired: boolean
}
export interface PlacedEntry {
  group_id: string
  block_id: string
}
export interface WaitingEntry {
  group_id: string
  block_id: string
  title: string
  waits_for: string[]
}
export interface TemplateSections {
  seq: number
  placed: PlacedEntry[]
  waiting: WaitingEntry[]
  logged: ReportLogEntry | null
}
export interface HydratedSource {
  alias: string
  label: string
  product_system_id: string
  content_hash: string
  short_hash: string
  variant: string | null
  quantity: number
  role: string | null
  metadata: Record<string, Json>
  name: string | null
  current_hash: string | null
  current: boolean
  unit: string | null
  reference_product: string | null
  database: Database | null
  state: SourceState
  reason: string | null
  reported_separately: ReportedSeparately | null
  avoided: string[]
  avoided_label: string | null
  stages_out: string[]
  counted: string[]
  counts_avoided: boolean
  separates_avoided: boolean
  decided: boolean
}
export interface TakenAway { label: string; score: number; credit: boolean }
export interface SourceBoundary {
  alias: string
  stages_out: string[]
  counted: string[]
  counts_avoided: boolean
  separates_avoided: boolean
  decided: boolean
  taken: Record<string, TakenAway[]>
  counted_avoided: string[]
  unmarked: string[]
}
export type ReportCell = number | string | null
export interface TableColumn { key: string; label: string; short_label: string; unit: string | null; separate: boolean }
export interface TableRow { key: string; label: string; cells: ReportCell[]; printed: string[]; terms: (string | null)[]; unit: string | null; method_id: string | null; family: string | null; separate: boolean }
export interface LeadRun { text: string; style: LeadRunStyle }
export interface ListedField { key: string; value: string }
export interface ListedSource { number: number; label: string; fields: ListedField[] }
export interface TableLayout { transposed: boolean; wide: boolean; parts: number[][] }
export interface Tick { at: number; printed: string }
export interface Scale { low: number; high: number; zero: number | null; ticks: Tick[] }
export interface Bar { key: string; label: string; start: number; end: number; credit: boolean; printed: string; share: string }
export interface BarPanel { heading: string; scale: Scale; bars: Bar[]; separate: Bar[] }
export interface RingSlice { key: string; number: number; start: number; end: number; strong: boolean }
export interface Ring { slices: RingSlice[]; printed: string; note: string }
export interface BarsChart { form: 'bars'; panels: BarPanel[]; total: string; ring: Ring | null }
export interface IntervalRow { key: string; label: string; low: number; mid: number; high: number; printed: string[] }
export interface IntervalChart { form: 'interval'; scale: Scale; rows: IntervalRow[]; heads: string[]; unit: string | null }
export interface DistributionPanel { heading: string; scale: Scale; bins: [number, number, number][]; counts: Tick[]; median: Tick; low: Tick; high: Tick; reported: Tick | null; note: string }
export interface DistributionChart { form: 'distribution'; panels: DistributionPanel[] }
export interface Step { key: string; label: string; start: number; end: number; rises: boolean; printed: string; running: string }
export interface WaterfallChart { form: 'waterfall'; scale: Scale; base: Tick; other: Tick; base_label: string; other_label: string; steps: Step[]; lines: Record<string, string[]> }
export interface StepsChart { form: 'steps'; scale: Scale; base: Tick; other: Tick; base_label: string; other_label: string; steps: Step[] }
export interface Point { key: string; label: string; at: number | null; base: boolean; printed: string; change: string }
export interface PointBand { title: string; note: string; mark: BandMark; points: Point[] }
export interface PointPanel { heading: string; unit: string; scale: Scale; base_at: number; bands: PointBand[] }
export interface PointsChart { form: 'points'; panels: PointPanel[] }
export type Chart = BarsChart | IntervalChart | DistributionChart | WaterfallChart | StepsChart | PointsChart
export interface HydratedTable {
  form: 'table'
  kind: BlockKind
  id: string
  title: string
  state: BlockState
  causes: BlockCause[]
  reason: string | null
  method_id: string | null
  total: number | null
  columns: TableColumn[]
  rows: TableRow[]
  missing: string[]
  notes: string[]
  lead: LeadRun[]
  listed: ListedSource[]
  drawn: Chart[]
  unprinted: string[]
  separate: string[]
}
export interface GateFinding { check: GateCheck; check_label: string; outcome: GateOutcome; outcome_label: string; detail: string }
export interface HydratedGate { form: 'gate'; kind: BlockKind; id: string; title: string; passed: boolean; findings: GateFinding[]; notices: string[] }
export interface CitedSide { source: string; stages_out: string[]; counted: string[]; counts_avoided: boolean; separates_avoided: boolean }
export interface PlaceholderValue { key: string; value: number; unit: string; method_id: string | null; family: string | null; counted_against: string | null; sides: CitedSide[] }
export interface CitedText { key: string; text: string; number: number | null }
export type Cited = PlaceholderValue | CitedText
export interface BareNumberFinding { text: string; start: number; value: number; matches: string[] }
export interface MovedFigure { key: string; pinned: number | string; current: number | string | null; unit: string | null; grade: StalenessGrade }
export interface MovedSource { alias: string; pinned_hash: string; current_hash: string | null; counts_other_stages: boolean }
export interface NarrativeCheck {
  rendered: string | null
  terms: Record<string, Cited>
  missing: string[]
  causes: BlockCause[]
  bare_numbers: BareNumberFinding[]
  claim_errors: string[]
  staleness: StalenessGrade
  moved: MovedFigure[]
  moved_sources: MovedSource[]
  open_points: string[]
}
export interface CitedFigure {
  key: string
  placeholder: string
  label: string
  printed: string
  block_id: string | null
  alias: string | null
  content_hash: string | null
  short_hash: string | null
}
export interface TextPart { kind: 'text'; text: string }
export interface PlaceholderPart { kind: 'placeholder'; source: string; term: string; printed: string | null }
export type BodyPart = TextPart | PlaceholderPart
export interface ReportMethod { id: string; short_label: string; label: string; unit: string | null; family: string | null }
export interface TextRun { kind: 'text'; text: string }
export interface FigureRun { kind: 'figure'; text: string; term: string; derivation: string; cites: CitedFigure[] }
export type ProseRun = TextRun | FigureRun
export interface HydratedNarrative {
  form: 'prose'
  kind: BlockKind
  id: string
  title: string
  prompt: string
  check: NarrativeCheck
  runs: ProseRun[] | null
  parts: BodyPart[]
  moved: string[]
}
export interface PrintedFact { label: string; value: string }
export interface HydratedHeadline {
  form: 'headline'
  kind: BlockKind
  id: string
  title: string
  state: BlockState
  causes: BlockCause[]
  reason: string | null
  method_id: string | null
  value: number | null
  unit: string | null
  printed: string
  per: string
  separate: string
  taken: string
  case: string
  method: string
  facts: PrintedFact[]
}
export interface StageNode { key: string; label: string; named: boolean; score: number; share: number | null; printed: string; listed: string; separate: boolean }
export interface StageArrow { provider: string; consumer: string }
export interface StageGraph {
  nodes: StageNode[]
  arrows: StageArrow[]
  product: string
  avoided: string | null
  processes: number
  linked: number
  shares: boolean
  total: number
  unit: string
}
export type ListedWhy = 'loop' | 'stages' | 'arrows' | 'rows' | 'columns' | 'shared_inputs' | 'label' | 'no_way' | 'loose_stage'
export type StageForm = 'drawn' | 'listed'
export interface PlacedStage { key: string; x: number; y: number; width: number; height: number; band: boolean; lines: string[] }
export interface PlacedArrow { provider: string; consumer: string; points: [number, number][] }
export interface StageDrawing { height: number; stages: PlacedStage[]; arrows: PlacedArrow[] }
export interface StageLayout { form: StageForm; why: ListedWhy | null; roomy: StageDrawing | null; close: StageDrawing | null }
export interface HydratedGraph {
  form: 'graph'
  kind: BlockKind
  id: string
  title: string
  state: BlockState
  causes: BlockCause[]
  reason: string | null
  method_id: string | null
  graph: StageGraph | null
  layout: StageLayout | null
  counts: string
  note: string
  supplies: Record<string, string>
}
export interface HydratedImage {
  form: 'image'
  kind: BlockKind
  id: string
  title: string
  alt: string
  credit: string
  image: ReportImage | null
  awaiting: boolean
}
export type HydratedBlock = HydratedTable | HydratedGate | HydratedHeadline | HydratedGraph | HydratedImage | HydratedNarrative
export interface SectionItem {
  id: string
  number: string | null
  label: FigureLabel | null
  caption: string
  footnote: string | null
  chart: ChartKind | null
  table: boolean
  width: BlockWidth
  layout: TableLayout | null
  gap: string | null
}
export interface HydratedSection {
  id: string
  number: string | null
  appendix: boolean
  title: string
  description: string
  items: SectionItem[]
}
export interface DraftLine {
  section_id: string
  block_id: string
  text: string
}
export type DraftNext = 'sources' | 'write' | 'review'
export interface DraftPart {
  section_id: string
  block_id: string
  name: string
  reason: string | null
}
export interface DraftGroup {
  text: string
  count: string
  parts: DraftPart[]
}
export interface Draft {
  heading: string
  lines: DraftLine[]
  groups: DraftGroup[]
  next: DraftNext
}
export interface ReportWords {
  table: string
  figure: string
  contents: string
  sources: string
  version: string
  draft_version: string
  continued: string
  appendix: string
  total: string
  stage: string
  amount: string
  share: string
  supplies: string
  base: string
  case: string
  change: string
  central: string
  median: string
  reported: string
  variation: string
  running: string
}
export interface HydratedReport {
  document: ReportDocument
  words: ReportWords
  look: LookState
  seq: number
  log: ReportLogEntry[]
  sources: HydratedSource[]
  blocks: Record<string, HydratedBlock>
  values: Record<string, Cited>
  figures: CitedFigure[]
  methods: ReportMethod[]
  opening: HydratedSection | null
  sections: HydratedSection[]
  about: string
  check: ReportCheck
  draft: Draft | null
}

export interface ReportAnswer extends Answer<HydratedReport> { history_url: string | null; pdf_url: string | null }
export interface LookState { name: string; held: boolean; looks: string[]; under: string; settings: LookSettings }
export interface IncompleteBlock {
  block_id: string
  kind: BlockKind
  state: BlockState
  causes: BlockCause[]
  reason: string
}
export interface OpenPoint {
  alias: string
  block_id: string | null
  text: string
}
export interface ReportCheck {
  id: string
  seq: number
  sources: HydratedSource[]
  sources_current: number
  boundaries: SourceBoundary[]
  narratives: NarrativeStatus[]
  gates: HydratedGate[]
  incomplete: IncompleteBlock[]
  open: OpenPoint[]
  passed: boolean
}
export interface NarrativeStatus {
  block_id: string
  staleness: StalenessGrade
  moved: MovedFigure[]
  moved_sources: MovedSource[]
  open_points: string[]
}
export interface ReportWritten<T> { value: T; logged: ReportLogEntry; view_url: string | null; hint: string | null }
export interface PlacedBlock { group_id: string; block: ReportBlock; check: NarrativeCheck | null }

