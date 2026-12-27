import type {
  Actor,
  Answer,
  Arrangement,
  AvoidedPart,
  BackgroundExchange,
  BackgroundProcess,
  BackgroundRef,
  BodyPart,
  CardGeometry,
  Case,
  Change,
  CitedFigure,
  ClassificationNode,
  ClassificationScheme,
  Compartment,
  ContributionResult,
  CopiedFrom,
  Cut,
  Database,
  DatabaseSummary,
  DemandItem,
  Draft,
  DraftGroup,
  DraftLine,
  DraftPart,
  Drawn,
  DrawnCount,
  ElementaryFlow,
  ElementaryFlowHit,
  ElementaryFlowRef,
  ErrorEnvelope,
  Exchange,
  ExchangeOverride,
  Factor,
  FigureRun,
  FlowHotspot,
  ForegroundRef,
  GateFinding,
  GroupHeading,
  Hotspot,
  HydratedGate,
  HydratedGraph,
  HydratedHeadline,
  HydratedImage,
  HydratedNarrative,
  HydratedReport,
  HydratedSection,
  HydratedSource,
  HydratedTable,
  ImpactResult,
  IncompleteBlock,
  InventoryListing,
  InventoryRow,
  LabelledMethod,
  LinkedProcessRef,
  ListedDatabase,
  ListedReport,
  Listing,
  LogEntry,
  LookState,
  Method,
  MethodCategory,
  MethodFamily,
  MethodListing,
  MonteCarloCategory,
  MonteCarloConfig,
  MonteCarloResult,
  MonteCarloSummary,
  MonteCarloTotal,
  MovedFigure,
  MovedSource,
  NamedGroup,
  NarrativeCheck,
  NarrativeBlock,
  NarrativeStatus,
  Outcome,
  Override,
  Page,
  PairedDelta,
  Parameter,
  ParameterOverride,
  PlaceholderPart,
  Placement,
  PlacedArrow,
  PlacedStage,
  PrintedFact,
  Process,
  ProcessHit,
  ProductSystem,
  ProseRun,
  ReportAnswer,
  ReportCheck,
  ReportCover,
  ReportDocument,
  ReportLogEntry,
  ReportMethod,
  ReportSummary,
  ReportWords,
  Request,
  Region,
  Run,
  RunState,
  RunProgress,
  Scenario,
  Score,
  SectionItem,
  SharedSupplier,
  SourceBoundary,
  SourceRef,
  StageInput,
  StageArrow,
  StageDrawing,
  StageGraph,
  StageLayout,
  StageNode,
  StagePart,
  StageProcess,
  StageRegions,
  SubCompartment,
  SystemCard,
  SystemRead,
  SystemRef,
  TakenAway,
  TableColumn,
  TableRow,
  Term,
  TextPart,
  TextRun,
  Total,
  TreeNode,
  Uncertainty,
  ValidationCase,
  ValidationIssue,
  ValidationReport,
  VariantScores,
  WeightingFactor,
  WeightingSet,
} from '@/api/types'
import databases from './fixtures/databases.json'
import vocabularyImpactMethods from './fixtures/vocabulary_impact_methods.json'
import vocabularyCompartments from './fixtures/vocabulary_compartments.json'
import searchProcesses from './fixtures/search_processes.json'
import searchMethods from './fixtures/search_methods.json'
import searchElementaryFlows from './fixtures/search_elementary_flows.json'
import elementaryFlowFixture from './fixtures/elementary_flow.json'
import systems from './fixtures/systems.json'
import systemFixture from './fixtures/system.json'
import log from './fixtures/log.json'
import validation from './fixtures/validation.json'
import validationErrors from './fixtures/validation_errors.json'
import layout from './fixtures/layout.json'
import requests from './fixtures/requests.json'
import impact from './fixtures/impact.json'
import impactMonteCarlo from './fixtures/impact_monte_carlo.json'
import byProcess from './fixtures/contributions_process.json'
import byFlow from './fixtures/contributions_flow.json'
import byPath from './fixtures/contributions_path.json'
import byStage from './fixtures/contributions_stage.json'
import byWords from './fixtures/contributions_words.json'
import inventory from './fixtures/inventory.json'
import backgroundProcess from './fixtures/background_process.json'
import notFound from './fixtures/error_not_found.json'
import monteCarlo from './fixtures/monte_carlo.json'
import run from './fixtures/run.json'
import runs from './fixtures/runs.json'
import explorerSummary from './fixtures/explorer_summary.json'
import explorerSchemes from './fixtures/explorer_schemes.json'
import explorerTree from './fixtures/explorer_tree.json'
import explorerProcesses from './fixtures/explorer_processes.json'
import explorerCompartments from './fixtures/explorer_compartments.json'
import explorerFlows from './fixtures/explorer_flows.json'
import explorerMethods from './fixtures/explorer_methods.json'
import explorerFactors from './fixtures/explorer_factors.json'
import reports from './fixtures/reports.json'
import reportsDeleted from './fixtures/reports_deleted.json'
import report from './fixtures/report.json'
import reportCheck from './fixtures/report_check.json'

function expectKeys<T extends object>(value: T, keys: Record<keyof T, true>): void {
  expect(Object.keys(value).sort()).toEqual(Object.keys(keys).sort())
}

const DATABASE_KEYS = {
  name: true,
  elementary_flows: true,
  scheme: true,
  version: true,
  system_model: true,
  fingerprint: true,
  revision: true,
} satisfies Record<keyof Database, true>

const LISTED_DATABASE_KEYS = { ...DATABASE_KEYS, processes: true } satisfies Record<keyof ListedDatabase, true>

const BACKGROUND_REF_KEYS = { kind: true, database: true, id: true } satisfies Record<keyof BackgroundRef, true>
const FOREGROUND_REF_KEYS = { kind: true, code: true } satisfies Record<keyof ForegroundRef, true>
const ELEMENTARY_FLOW_REF_KEYS = { kind: true, database: true, id: true } satisfies Record<keyof ElementaryFlowRef, true>
const SYSTEM_REF_KEYS = { kind: true, product_system_id: true, at_hash: true, case: true } satisfies Record<keyof SystemRef, true>
const LINKED_PROCESS_REF_KEYS = { kind: true, product_system_id: true, at_hash: true, code: true } satisfies Record<keyof LinkedProcessRef, true>

const UNCERTAINTY_KEYS = { type: true, params: true } satisfies Record<keyof Uncertainty, true>

const EXCHANGE_KEYS = {
  id: true,
  type: true,
  name: true,
  amount: true,
  unit: true,
  input: true,
  formula: true,
  comment: true,
  uncertainty: true,
  avoided: true,
} satisfies Record<keyof Exchange, true>

const PROCESS_KEYS = {
  id: true,
  code: true,
  name: true,
  unit: true,
  location: true,
  reference_product: true,
  treats_waste: true,
  comment: true,
  metadata: true,
  exchanges: true,
} satisfies Record<keyof Process, true>

const PRODUCT_SYSTEM_KEYS = {
  id: true,
  name: true,
  description: true,
  notes: true,
  database: true,
  processes: true,
  parameters: true,
  cases: true,
  scenarios: true,
  reference_process: true,
  protected: true,
  copied_from: true,
  hash: true,
} satisfies Record<keyof ProductSystem, true>

const PARAMETER_KEYS = { name: true, value: true, formula: true, unit: true, description: true, uncertainty: true } satisfies Record<keyof Parameter, true>
const CASE_KEYS = { name: true, description: true, values: true } satisfies Record<keyof Case, true>
const EXCHANGE_OVERRIDE_KEYS = { kind: true, exchange_id: true, amount: true, multiplier: true, input: true, name: true } satisfies Record<keyof ExchangeOverride, true>
const PARAMETER_OVERRIDE_KEYS = { kind: true, name: true, value: true } satisfies Record<keyof ParameterOverride, true>
const SCENARIO_KEYS = { name: true, description: true, overrides: true, base_hash: true } satisfies Record<keyof Scenario, true>

type ActorWithoutPerson = Omit<Actor, 'on_behalf_of'>
const ACTOR_KEYS = { kind: true, id: true, name: true } satisfies Record<keyof ActorWithoutPerson, true>

function expectActorKeys(actor: ActorWithoutPerson): void {
  expectKeys(actor, ACTOR_KEYS)
}

const CHANGE_KEYS = { op: true, entity: true, id: true, field: true, before: true, after: true } satisfies Record<keyof Change, true>

const LOG_ENTRY_KEYS = {
  seq: true,
  timestamp: true,
  actor: true,
  source: true,
  base_hash: true,
  result_hash: true,
  changes: true,
  message: true,
} satisfies Record<keyof LogEntry, true>

const REQUEST_KEYS = {
  id: true,
  seq: true,
  timestamp: true,
  actor: true,
  kind: true,
  at_hash: true,
  message: true,
  entity: true,
  entity_id: true,
  outcome: true,
  open: true,
} satisfies Record<keyof Request, true>

const OUTCOME_KEYS = { timestamp: true, actor: true, resolution: true, message: true } satisfies Record<keyof Outcome, true>

const SYSTEM_CARD_KEYS = {
  id: true,
  name: true,
  description: true,
  database: true,
  hash: true,
  treats_waste: true,
  protected: true,
  copied_from: true,
  view_url: true,
} satisfies Record<keyof SystemCard, true>

const COPIED_FROM_KEYS = { place: true, source: true, id: true, hash: true } satisfies Record<keyof CopiedFrom, true>

const ANSWER_KEYS = { value: true, hint: true, view_url: true } satisfies Record<keyof Answer<unknown>, true>
const REPORT_ANSWER_KEYS = { value: true, hint: true, view_url: true, history_url: true, pdf_url: true } satisfies Record<keyof ReportAnswer, true>
const LISTING_KEYS = { items: true, has_more: true, next_cursor: true, hint: true, view_url: true } satisfies Record<keyof Listing<unknown>, true>
const METHOD_LISTING_KEYS = { ...LISTING_KEYS, weighting_sets: true } satisfies Record<keyof MethodListing, true>
const INVENTORY_LISTING_KEYS = { ...LISTING_KEYS, database: true, credit_loops: true, linked_credit_loops: true, floor: true, dropped: true, variant: true } satisfies Record<keyof InventoryListing, true>
const SYSTEM_READ_KEYS = { kind: true, value: true, hint: true, view_url: true, open_requests: true, uncertain_reads: true } satisfies Record<keyof SystemRead, true>

const METHOD_KEYS = {
  caveat: true,
  direction: true,
  id: true,
  tuple: true,
  spec: true,
  unit: true,
  impact_method: true,
  impact_category: true,
  indicator: true,
} satisfies Record<keyof Method, true>

const LABELLED_METHOD_KEYS = { ...METHOD_KEYS, short_label: true } satisfies Record<keyof LabelledMethod, true>

const SCORE_KEYS = { value: true, unit: true, method_id: true } satisfies Record<keyof Score, true>

const VARIANT_SCORES_KEYS = { name: true, scores: true, deltas: true, totals: true, total_deltas: true, credit_loops: true, linked_credit_loops: true, uncertainty: true, paired_deltas: true } satisfies Record<keyof VariantScores, true>
const PAIRED_DELTA_KEYS = { delta_abs: true, delta_pct: true, delta_ci95: true } satisfies Record<keyof PairedDelta, true>
const DRAWN_COUNT_KEYS = { there: true, carried: true, drawn: true, held: true } satisfies Record<keyof DrawnCount, true>
const DRAWN_KEYS = { parameters: true, foreground: true, background: true } satisfies Record<keyof Drawn, true>
const MONTE_CARLO_SUMMARY_KEYS = { n: true, mean: true, median: true, median_ci95: true, percentiles: true, rel_se: true } satisfies Record<keyof MonteCarloSummary, true>
const MONTE_CARLO_CATEGORY_KEYS = { method_id: true, summary: true, samples: true, histogram: true } satisfies Record<keyof MonteCarloCategory, true>
const MONTE_CARLO_TOTAL_KEYS = { impact_method: true, weighting_set: true, position: true, unit: true, categories: true, normalised_by_zero: true, summary: true, samples: true, histogram: true, reason: true, value_choices: true } satisfies Record<keyof MonteCarloTotal, true>
const TOTAL_KEYS = { impact_method: true, weighting_set: true, position: true, unit: true, value: true, categories: true, normalised_by_zero: true, reason: true, value_choices: true } satisfies Record<keyof Total, true>
const WEIGHTING_FACTOR_KEYS = { method_id: true, normalisation: true, weighting: true } satisfies Record<keyof WeightingFactor, true>
const WEIGHTING_SET_KEYS = { impact_method: true, name: true, unit: true, factors: true } satisfies Record<keyof WeightingSet, true>
const MONTE_CARLO_RESULT_KEYS = { database: true, n: true, stopped: true, gating_method: true, constant: true, indistinguishable_from_zero: true, scope: true, drawn: true, credit_loops: true, dropped_draws: true, dropped_loops: true, dropped_background: true, linked_credit_loops: true, dropped_linked_loops: true, categories: true, totals: true } satisfies Record<keyof MonteCarloResult, true>

const IMPACT_RESULT_KEYS = { product_system: true, database: true, methods: true, scores: true, demand: true, totals: true, credit_loops: true, linked_credit_loops: true, links_behind: true, credit_inside: true, variants: true, uncertainty: true, product_system_id: true, at_hash: true } satisfies Record<keyof ImpactResult, true>

const MONTE_CARLO_CONFIG_KEYS = { n_min: true, n_max: true, rel_se_target: true, seed: true, scope: true, n: true } satisfies Record<keyof MonteCarloConfig, true>
const DEMAND_ITEM_KEYS = { ref: true, amount: true } satisfies Record<keyof DemandItem, true>
const RUN_PROGRESS_KEYS = { iterations: true, worst_rel_se: true } satisfies Record<keyof RunProgress, true>
const RUN_STATE_KEYS = {
  id: true,
  product_system_id: true,
  at_hash: true,
  demand: true,
  methods: true,
  weighting_sets: true,
  config: true,
 
  separate: true,
  status: true,
  progress: true,
  error: true,
  posted_at: true,
  started_at: true,
  finished_at: true,
  cancel_requested: true,
  pid: true,
  open: true,
} satisfies Record<keyof RunState, true>
const RUN_KEYS = { ...RUN_STATE_KEYS, result: true } satisfies Record<keyof Run, true>

const HOTSPOT_KEYS = {
  rank: true,
  ref: true,
  name: true,
  location: true,
  reference_product: true,
  score: true,
  fraction: true,
} satisfies Record<keyof Hotspot, true>

const FLOW_HOTSPOT_KEYS = {
  rank: true,
  flow: true,
  name: true,
  compartment: true,
  sub_compartment: true,
  amount: true,
  unit: true,
  score: true,
  fraction: true,
} satisfies Record<keyof FlowHotspot, true>

const TREE_NODE_KEYS = {
  kind: true,
  ref: true,
  name: true,
  location: true,
  score: true,
  fraction: true,
  level: true,
  children: true,
} satisfies Record<keyof TreeNode, true>

const STAGE_INPUT_KEYS = { kind: true, ref: true, name: true, location: true, score: true, fraction: true } satisfies Record<keyof StageInput, true>

const STAGE_PROCESS_KEYS = {
  ref: true,
  name: true,
  location: true,
  score: true,
  fraction: true,
  direct: true,
  inputs: true,
} satisfies Record<keyof StageProcess, true>

const STAGE_PART_KEYS = { stage: true, score: true, fraction: true, processes: true } satisfies Record<keyof StagePart, true>

const AVOIDED_PART_KEYS = {
  taken_by: true,
  taken_by_name: true,
  stage: true,
  exchange_id: true,
  type: true,
  ref: true,
  name: true,
  location: true,
  score: true,
  counted: true,
} satisfies Record<keyof AvoidedPart, true>

const CONTRIBUTION_RESULT_KEYS = {
  database: true,
  by: true,
  method: true,
  total: true,
  credit_loops: true,
  linked_credit_loops: true,
  credit_inside: true,
  variant: true,
  product_system_id: true,
  at_hash: true,
} satisfies Record<Exclude<keyof ContributionResult, ContributionRow>, true>

type ContributionRow =
  | 'processes'
  | 'root'
  | 'truncated'
  | 'flows'
  | 'stages'
  | 'cut'
  | 'avoided_products'
  | 'without_avoided'
  | 'avoided_total'

const CONTRIBUTION_ROW_OF = { process: 'processes', path: 'root', flow: 'flows', stage: 'stages' } as const satisfies Record<ContributionResult['by'], ContributionRow>

const CUT_KEYS = { cutoff: true, below: true, below_burdens: true, below_credits: true, unlisted: true, unlisted_burdens: true, unlisted_credits: true } satisfies Record<keyof Cut, true>

const INVENTORY_ROW_KEYS = {
  flow: true,
  name: true,
  compartment: true,
  sub_compartment: true,
  flow_type: true,
  side: true,
  unit: true,
  amount: true,
  source: true,
} satisfies Record<keyof InventoryRow, true>

const ELEMENTARY_FLOW_KEYS = {
  ref: true,
  name: true,
  compartment: true,
  sub_compartment: true,
  unit: true,
  flow_type: true,
  side: true,
  cas_number: true,
  cas_as_published: true,
  synonyms: true,
} satisfies Record<keyof ElementaryFlow, true>

const VALIDATION_CASE_KEYS = { id: true, passed: true, detail: true } satisfies Record<keyof ValidationCase, true>

const VALIDATION_ISSUE_KEYS = { case: true, code: true, message: true, process_codes: true, suggestion: true } satisfies Record<keyof ValidationIssue, true>

const VALIDATION_REPORT_KEYS = {
  is_valid: true,
  target: true,
  roots: true,
  cases: true,
  errors: true,
} satisfies Record<keyof ValidationReport, true>

const ARRANGEMENT_KEYS = { kind: true, map: true, cards: true, edges: true, troubles: true, score: true, bounds: true, scaling: true, stages: true, shared_suppliers: true, card: true } satisfies Record<keyof Arrangement, true>

const STAGE_REGIONS_KEYS = { stage: true, codes: true, regions: true } satisfies Record<keyof StageRegions, true>
const REGION_KEYS = { x: true, y: true, width: true, height: true } satisfies Record<keyof Region, true>
const SHARED_SUPPLIER_KEYS = { code: true, processes: true, stages: true } satisfies Record<keyof SharedSupplier, true>

const CARD_GEOMETRY_KEYS = { width: true, header_height: true, section_padding: true, section_label: true, row_height: true } satisfies Record<keyof CardGeometry, true>

const PLACEMENT_KEYS = {
  code: true,
  x: true,
  y: true,
  width: true,
  height: true,
  depth: true,
  shown_inputs: true,
  shown_outputs: true,
  folded_inputs: true,
  folded_outputs: true,
  held: true,
  placed_by: true,
  inputs: true,
  outputs: true,
  output: true,
  activity: true,
  scaled: true,
} satisfies Record<keyof Placement, true>

const PROCESS_HIT_KEYS = {
  ref: true,
  name: true,
  reference_product: true,
  treats_waste: true,
  location: true,
  unit: true,
  category: true,
  relevance: true,
} satisfies Record<keyof ProcessHit, true>

const ELEMENTARY_FLOW_HIT_KEYS = {
  ref: true,
  name: true,
  compartment: true,
  sub_compartment: true,
  unit: true,
  flow_type: true,
  cas_number: true,
  cas_as_published: true,
} satisfies Record<keyof ElementaryFlowHit, true>

const BACKGROUND_EXCHANGE_KEYS = {
  input: true,
  type: true,
  side: true,
  reference: true,
  flow: true,
  supplier: true,
  supplier_location: true,
  amount: true,
  unit: true,
  cut_off: true,
} satisfies Record<keyof BackgroundExchange, true>

const BACKGROUND_PROCESS_KEYS = {
  ref: true,
  name: true,
  reference_product: true,
  treats_waste: true,
  location: true,
  unit: true,
  classifications: true,
  comment: true,
  url: true,
  exchanges: true,
} satisfies Record<keyof BackgroundProcess, true>

const PAGE_KEYS = {
  items: true,
  has_more: true,
  next_cursor: true,
  total: true,
  previous_cursor: true,
} satisfies Record<keyof Page<unknown>, true>

const DATABASE_SUMMARY_KEYS = {
  processes: true,
  elementary_flows: true,
  indicators: true,
  units: true,
  locations: true,
} satisfies Record<keyof DatabaseSummary, true>

const CLASSIFICATION_SCHEME_KEYS = { scheme: true, processes: true, values: true } satisfies Record<keyof ClassificationScheme, true>

const CLASSIFICATION_NODE_KEYS = {
  id: true,
  label: true,
  code: true,
  name: true,
  value: true,
  own: true,
  processes: true,
  children: true,
} satisfies Record<keyof ClassificationNode, true>

const SUB_COMPARTMENT_KEYS = { name: true, flow_count: true } satisfies Record<keyof SubCompartment, true>
const COMPARTMENT_KEYS = { name: true, flow_count: true, sub_compartments: true } satisfies Record<keyof Compartment, true>
const METHOD_CATEGORY_KEYS = { name: true, indicators: true } satisfies Record<keyof MethodCategory, true>
const METHOD_FAMILY_KEYS = { name: true, categories: true } satisfies Record<keyof MethodFamily, true>

const FACTOR_KEYS = {
  flow: true,
  name: true,
  compartment: true,
  sub_compartment: true,
  unit: true,
  factor: true,
  published: true,
} satisfies Record<keyof Factor, true>

const TERM_KEYS = { value: true, detail: true } satisfies Record<keyof Term, true>

const ERROR_ENVELOPE_KEYS = { error: true, message: true, details: true } satisfies Record<keyof ErrorEnvelope, true>

const SOURCE_REF_KEYS = {
  alias: true,
  label: true,
  product_system_id: true,
  content_hash: true,
  variant: true,
  quantity: true,
  role: true,
  metadata: true,
  reported_separately: true,
} satisfies Record<keyof SourceRef, true>

const GROUP_HEADING_KEYS = { id: true, title: true, number: true } satisfies Record<keyof GroupHeading, true>

const REPORT_SUMMARY_KEYS = {
  id: true,
  title: true,
  seq: true,
  updated_at: true,
  updated_by: true,
  sources: true,
  groups: true,
  block_count: true,
} satisfies Record<keyof ReportSummary, true>

const LISTED_REPORT_KEYS = { ...REPORT_SUMMARY_KEYS, moved: true } satisfies Record<keyof ListedReport, true>

const NAMED_GROUP_KEYS = {
  id: true,
  title: true,
  description: true,
  place: true,
  blocks: true,
} satisfies Record<keyof NamedGroup, true>

const REPORT_DOCUMENT_KEYS = {
  id: true,
  title: true,
  description: true,
  language: true,
  look: true,
  settings: true,
  template: true,
  cover: true,
  sources: true,
  groups: true,
  images: true,
  title_pins: true,
} satisfies Record<keyof ReportDocument, true>

const REPORT_COVER_KEYS = {
  client: true,
  author: true,
  version: true,
  date: true,
} satisfies Record<keyof ReportCover, true>

const HYDRATED_SOURCE_KEYS = {
  alias: true,
  label: true,
  product_system_id: true,
  content_hash: true,
  short_hash: true,
  variant: true,
  quantity: true,
  role: true,
  metadata: true,
  name: true,
  current_hash: true,
  current: true,
  unit: true,
  reference_product: true,
  database: true,
  state: true,
  reason: true,
  reported_separately: true,
  avoided: true,
  avoided_label: true,
  stages_out: true,
  counted: true,
  counts_avoided: true,
  separates_avoided: true,
  decided: true,
} satisfies Record<keyof HydratedSource, true>

const TABLE_COLUMN_KEYS = { key: true, label: true, short_label: true, unit: true, separate: true } satisfies Record<keyof TableColumn, true>
const TABLE_ROW_KEYS = { key: true, label: true, cells: true, printed: true, terms: true, unit: true, method_id: true, family: true, separate: true } satisfies Record<keyof TableRow, true>

const HYDRATED_TABLE_KEYS = {
  form: true,
  kind: true,
  id: true,
  title: true,
  state: true,
  causes: true,
  reason: true,
  method_id: true,
  total: true,
  columns: true,
  rows: true,
  missing: true,
  notes: true,
  lead: true,
  listed: true,
  drawn: true,
  unprinted: true,
  separate: true,
} satisfies Record<keyof HydratedTable, true>

const GATE_FINDING_KEYS = {
  check: true,
  check_label: true,
  outcome: true,
  outcome_label: true,
  detail: true,
} satisfies Record<keyof GateFinding, true>

const HYDRATED_GATE_KEYS = {
  form: true,
  kind: true,
  id: true,
  title: true,
  passed: true,
  findings: true,
  notices: true,
} satisfies Record<keyof HydratedGate, true>

const MOVED_FIGURE_KEYS = { key: true, pinned: true, current: true, unit: true, grade: true } satisfies Record<keyof MovedFigure, true>
const MOVED_SOURCE_KEYS = { alias: true, pinned_hash: true, current_hash: true, counts_other_stages: true } satisfies Record<keyof MovedSource, true>

const NARRATIVE_BLOCK_KEYS = {
  kind: true,
  id: true,
  title: true,
  width: true,
  body: true,
  prompt: true,
  declared_ranks: true,
  declared_signs: true,
  pinned: true,
  pinned_hashes: true,
  pinned_sources: true,
} satisfies Record<keyof NarrativeBlock, true>

const NARRATIVE_CHECK_KEYS = {
  rendered: true,
  terms: true,
  missing: true,
  causes: true,
  bare_numbers: true,
  claim_errors: true,
  staleness: true,
  moved: true,
  moved_sources: true,
  open_points: true,
} satisfies Record<keyof NarrativeCheck, true>

const HYDRATED_NARRATIVE_KEYS = {
  form: true,
  kind: true,
  id: true,
  title: true,
  prompt: true,
  check: true,
  runs: true,
  parts: true,
  moved: true,
} satisfies Record<keyof HydratedNarrative, true>

const PRINTED_FACT_KEYS = { label: true, value: true } satisfies Record<keyof PrintedFact, true>

const HYDRATED_HEADLINE_KEYS = {
  form: true,
  kind: true,
  id: true,
  title: true,
  state: true,
  causes: true,
  reason: true,
  method_id: true,
  value: true,
  unit: true,
  printed: true,
  per: true,
  separate: true,
  taken: true,
  case: true,
  method: true,
  facts: true,
} satisfies Record<keyof HydratedHeadline, true>

const STAGE_NODE_KEYS = { key: true, label: true, named: true, score: true, share: true, printed: true, listed: true, separate: true } satisfies Record<keyof StageNode, true>
const STAGE_ARROW_KEYS = { provider: true, consumer: true } satisfies Record<keyof StageArrow, true>

const STAGE_GRAPH_KEYS = {
  nodes: true,
  arrows: true,
  product: true,
  avoided: true,
  processes: true,
  linked: true,
  shares: true,
  total: true,
  unit: true,
} satisfies Record<keyof StageGraph, true>

const PLACED_STAGE_KEYS = {
  key: true,
  x: true,
  y: true,
  width: true,
  height: true,
  band: true,
  lines: true,
} satisfies Record<keyof PlacedStage, true>

const PLACED_ARROW_KEYS = { provider: true, consumer: true, points: true } satisfies Record<keyof PlacedArrow, true>
const STAGE_DRAWING_KEYS = { height: true, stages: true, arrows: true } satisfies Record<keyof StageDrawing, true>
const STAGE_LAYOUT_KEYS = { form: true, why: true, roomy: true, close: true } satisfies Record<keyof StageLayout, true>

const HYDRATED_GRAPH_KEYS = {
  form: true,
  kind: true,
  id: true,
  title: true,
  state: true,
  causes: true,
  reason: true,
  method_id: true,
  graph: true,
  layout: true,
  counts: true,
  note: true,
  supplies: true,
} satisfies Record<keyof HydratedGraph, true>

const HYDRATED_IMAGE_KEYS = {
  form: true,
  kind: true,
  id: true,
  title: true,
  alt: true,
  credit: true,
  image: true,
  awaiting: true,
} satisfies Record<keyof HydratedImage, true>

const CITED_FIGURE_KEYS = {
  key: true,
  placeholder: true,
  label: true,
  printed: true,
  block_id: true,
  alias: true,
  content_hash: true,
  short_hash: true,
} satisfies Record<keyof CitedFigure, true>

const TEXT_PART_KEYS = { kind: true, text: true } satisfies Record<keyof TextPart, true>

const PLACEHOLDER_PART_KEYS = {
  kind: true,
  source: true,
  term: true,
  printed: true,
} satisfies Record<keyof PlaceholderPart, true>

const REPORT_METHOD_KEYS = {
  id: true,
  short_label: true,
  label: true,
  unit: true,
  family: true,
} satisfies Record<keyof ReportMethod, true>

const TEXT_RUN_KEYS = { kind: true, text: true } satisfies Record<keyof TextRun, true>

const FIGURE_RUN_KEYS = {
  kind: true,
  text: true,
  term: true,
  derivation: true,
  cites: true,
} satisfies Record<keyof FigureRun, true>

const HYDRATED_REPORT_KEYS = {
  document: true,
  words: true,
  look: true,
  seq: true,
  log: true,
  sources: true,
  blocks: true,
  values: true,
  figures: true,
  methods: true,
  opening: true,
  sections: true,
  about: true,
  check: true,
  draft: true,
} satisfies Record<keyof HydratedReport, true>

const REPORT_WORDS_KEYS = {
  table: true,
  figure: true,
  contents: true,
  sources: true,
  version: true,
  draft_version: true,
  continued: true,
  appendix: true,
  total: true,
  stage: true,
  amount: true,
  share: true,
  supplies: true,
  base: true,
  case: true,
  change: true,
  central: true,
  median: true,
  reported: true,
  variation: true,
  running: true,
} satisfies Record<keyof ReportWords, true>

const LOOK_STATE_KEYS = { name: true, held: true, looks: true, under: true, settings: true } satisfies Record<keyof LookState, true>

const SECTION_ITEM_KEYS = {
  id: true,
  number: true,
  label: true,
  caption: true,
  footnote: true,
  chart: true,
  table: true,
  width: true,
  gap: true,
  layout: true,
} satisfies Record<keyof SectionItem, true>

const HYDRATED_SECTION_KEYS = {
  id: true,
  number: true,
  appendix: true,
  title: true,
  description: true,
  items: true,
} satisfies Record<keyof HydratedSection, true>

const DRAFT_LINE_KEYS = {
  section_id: true,
  block_id: true,
  text: true,
} satisfies Record<keyof DraftLine, true>

const DRAFT_PART_KEYS = {
  section_id: true,
  block_id: true,
  name: true,
  reason: true,
} satisfies Record<keyof DraftPart, true>

const DRAFT_GROUP_KEYS = {
  text: true,
  count: true,
  parts: true,
} satisfies Record<keyof DraftGroup, true>

const DRAFT_KEYS = { heading: true, lines: true, groups: true, next: true } satisfies Record<keyof Draft, true>

const REPORT_LOG_ENTRY_KEYS = {
  seq: true,
  timestamp: true,
  actor: true,
  message: true,
} satisfies Record<keyof ReportLogEntry, true>

const NARRATIVE_STATUS_KEYS = {
  block_id: true,
  staleness: true,
  moved: true,
  moved_sources: true,
  open_points: true,
} satisfies Record<keyof NarrativeStatus, true>

const INCOMPLETE_BLOCK_KEYS = {
  block_id: true,
  kind: true,
  state: true,
  causes: true,
  reason: true,
} satisfies Record<keyof IncompleteBlock, true>

const TAKEN_AWAY_KEYS = { label: true, score: true, credit: true } satisfies Record<keyof TakenAway, true>

const SOURCE_BOUNDARY_KEYS = {
  alias: true,
  stages_out: true,
  counted: true,
  counts_avoided: true,
  separates_avoided: true,
  decided: true,
  taken: true,
  counted_avoided: true,
  unmarked: true,
} satisfies Record<keyof SourceBoundary, true>

const REPORT_CHECK_KEYS = {
  id: true,
  seq: true,
  sources: true,
  sources_current: true,
  boundaries: true,
  narratives: true,
  gates: true,
  incomplete: true,
  open: true,
  passed: true,
} satisfies Record<keyof ReportCheck, true>

function expectRefKeys(ref: BackgroundRef | ForegroundRef | SystemRef | LinkedProcessRef | ElementaryFlowRef | null): void {
  if (ref === null) return
  if (ref.kind === 'background') expectKeys(ref, BACKGROUND_REF_KEYS)
  else if (ref.kind === 'foreground') expectKeys(ref, FOREGROUND_REF_KEYS)
  else if (ref.kind === 'elementary_flow') expectKeys(ref, ELEMENTARY_FLOW_REF_KEYS)
  else if (ref.kind === 'system') expectKeys(ref, SYSTEM_REF_KEYS)
  else expectKeys(ref, LINKED_PROCESS_REF_KEYS)
}

function expectBodyPartKeys(part: BodyPart): void {
  if (part.kind === 'text') expectKeys(part, TEXT_PART_KEYS)
  else expectKeys(part, PLACEHOLDER_PART_KEYS)
}

function expectExchangeKeys(exchange: Exchange): void {
  expectKeys(exchange, EXCHANGE_KEYS)
  expectRefKeys(exchange.input)
  if (exchange.uncertainty) expectKeys(exchange.uncertainty, UNCERTAINTY_KEYS)
}

function expectProcessKeys(process: Process): void {
  expectKeys(process, PROCESS_KEYS)
  process.exchanges.forEach(expectExchangeKeys)
}

function expectOverrideKeys(override: Override): void {
  if (override.kind === 'exchange') {
    expectKeys(override, EXCHANGE_OVERRIDE_KEYS)
    expectRefKeys(override.input)
  } else expectKeys(override, PARAMETER_OVERRIDE_KEYS)
}

function expectScoreKeys(score: Score, methods: Method[]): void {
  expectKeys(score, SCORE_KEYS)
  expect(methods.map((method) => method.id)).toContain(score.method_id)
}

function expectContributionKeys(result: ContributionResult): void {
  const {
    processes,
    root,
    truncated,
    flows,
    stages,
    cut,
    avoided_products,
    without_avoided,
    avoided_total,
    ...always
  } = result
  expectKeys(always, CONTRIBUTION_RESULT_KEYS)
  const carried = { processes, root, flows, stages }
  expect(Object.entries(carried).filter(([, rows]) => rows !== undefined).map(([name]) => name)).toEqual([CONTRIBUTION_ROW_OF[result.by]])
  expect(truncated !== undefined).toBe(result.by === 'path')
  expect(cut !== undefined).toBe(result.by === 'process' || result.by === 'flow')
  if (result.by === 'stage') {
    expect(avoided_products).toBeDefined()
    if (avoided_products && avoided_products.length > 0) {
      expect(without_avoided).toBeDefined()
      expect(avoided_total).toBeDefined()
      avoided_products.forEach((one) => {
        expectKeys(one, AVOIDED_PART_KEYS)
        expectRefKeys(one.taken_by)
        expectRefKeys(one.ref)
      })
    } else {
      expect(without_avoided).toBeUndefined()
      expect(avoided_total).toBeUndefined()
    }
  } else {
    expect(avoided_products).toBeUndefined()
    expect(without_avoided).toBeUndefined()
    expect(avoided_total).toBeUndefined()
  }
  expectKeys(result.method, METHOD_KEYS)
  expectKeys(result.total, SCORE_KEYS)
  expect(result.total.method_id).toBe(result.method.id)
}

function expectTreeNodeKeys(node: TreeNode): void {
  expectKeys(node, TREE_NODE_KEYS)
  expectRefKeys(node.ref)
  node.children.forEach(expectTreeNodeKeys)
}

function expectClassificationNodeKeys(node: ClassificationNode): void {
  expectKeys(node, CLASSIFICATION_NODE_KEYS)
  node.children.forEach(expectClassificationNodeKeys)
}

function expectWeightingSetKeys(set: WeightingSet): void {
  expectKeys(set, WEIGHTING_SET_KEYS)
  set.factors.forEach((factor) => expectKeys(factor, WEIGHTING_FACTOR_KEYS))
}

function expectTotalKeys(total: Total): void {
  expectKeys(total, TOTAL_KEYS)
}

function expectMonteCarloTotalKeys(total: MonteCarloTotal): void {
  expectKeys(total, MONTE_CARLO_TOTAL_KEYS)
  if (total.summary) expectKeys(total.summary, MONTE_CARLO_SUMMARY_KEYS)
}

function expectRunStateKeys(run: RunState, keys: Record<string, true> = RUN_STATE_KEYS): void {
  expectKeys(run, keys)
  run.weighting_sets.forEach(expectWeightingSetKeys)
  expectKeys(run.progress, RUN_PROGRESS_KEYS)
  expectKeys(run.config, MONTE_CARLO_CONFIG_KEYS)
  run.demand.forEach((item) => {
    expectKeys(item, DEMAND_ITEM_KEYS)
    expectRefKeys(item.ref)
  })
  run.methods.forEach((method) => expectKeys(method, METHOD_KEYS))
}

function expectRunKeys(run: Run): void {
  expectRunStateKeys(run, RUN_KEYS)
  if (run.result) {
    const result = run.result
    const ids = run.methods.map((method) => method.id)
    expectKeys(result, MONTE_CARLO_RESULT_KEYS)
    expectKeys(result.drawn, DRAWN_KEYS)
    for (const count of [result.drawn.parameters, result.drawn.foreground, result.drawn.background]) expectKeys(count, DRAWN_COUNT_KEYS)
    // a run of a stated count names no category as holding it
    if (result.gating_method !== null) expect(ids).toContain(result.gating_method)
    for (const id of [...result.constant, ...result.indistinguishable_from_zero]) expect(ids).toContain(id)
    result.categories.forEach((category) => {
      expectKeys(category, MONTE_CARLO_CATEGORY_KEYS)
      expect(category.histogram).toBeNull()
      expect(ids).toContain(category.method_id)
    })
    result.totals.forEach(expectMonteCarloTotalKeys)
  }
}

const typedDatabases = databases as Answer<ListedDatabase[]>
const typedVocabularyImpactMethods = vocabularyImpactMethods as Answer<Term[]>
const typedVocabularyCompartments = vocabularyCompartments as Answer<Term[]>
const typedSearchProcesses = searchProcesses as Listing<ProcessHit>
const typedSearchMethods = searchMethods as MethodListing
const typedSearchElementaryFlows = searchElementaryFlows as Listing<ElementaryFlowHit>
const typedElementaryFlow = elementaryFlowFixture as Answer<ElementaryFlow>
const typedSystems = systems as Answer<SystemCard[]>
const typedSystem = systemFixture as SystemRead
const typedLog = log as Answer<LogEntry[]>
const typedValidation = validation as Answer<ValidationReport>
const typedValidationErrors = validationErrors as Answer<ValidationReport>
const typedMonteCarlo = monteCarlo as unknown as Answer<MonteCarloConfig>
const typedLayout = layout as unknown as Answer<Arrangement>
const typedRequests = requests as Answer<Request[]>
const typedImpact = impact as Answer<ImpactResult>
const typedImpactMonteCarlo = impactMonteCarlo as unknown as Answer<ImpactResult>
const typedByProcess = byProcess as Answer<ContributionResult>
const typedByFlow = byFlow as Answer<ContributionResult>
const typedByPath = byPath as Answer<ContributionResult>
const typedByStage = byStage as Answer<ContributionResult>
const typedByWords = byWords as Answer<ContributionResult>
const typedInventory = inventory as InventoryListing
const typedBackgroundProcess = backgroundProcess as Answer<BackgroundProcess>
const typedNotFound = notFound as ErrorEnvelope
const typedRun = run as unknown as Answer<Run>
const typedRuns = runs as unknown as Answer<RunState[]>
const typedExplorerSummary = explorerSummary as Answer<DatabaseSummary>
const typedExplorerSchemes = explorerSchemes as Answer<ClassificationScheme[]>
const typedExplorerTree = explorerTree as Answer<ClassificationNode[]>
const typedExplorerProcesses = explorerProcesses as Answer<Page<ProcessHit>>
const typedExplorerCompartments = explorerCompartments as Answer<Compartment[]>
const typedExplorerFlows = explorerFlows as Answer<Page<ElementaryFlowHit>>
const typedExplorerMethods = explorerMethods as Answer<MethodFamily[]>
const typedExplorerFactors = explorerFactors as Answer<Page<Factor>>
const typedReports = reports as Answer<ListedReport[]>
const typedReportsDeleted = reportsDeleted as Answer<ListedReport[]>
const typedReport = report as unknown as ReportAnswer
const typedReportCheck = reportCheck as unknown as Answer<ReportCheck>

describe('recorded responses', () => {
  it('carry the fields the page reads', () => {
    expect(typedSystem.value.processes.length).toBeGreaterThan(0)
    expect(typedSystem.open_requests).toBe(1)
    expect(typedRequests.value[0].open).toBe(true)
    expect(typedElementaryFlow.value.side).toBe('input')
    expect(new Set(typedInventory.items.map((r) => r.side))).toEqual(new Set(['output']))
    expect(typedImpact.value.scores[0].unit).toBe('kg CO2-Eq')
    expect(typedByPath.value.root?.children.length).toBeGreaterThan(0)
    expect(typedNotFound.error).toBe('not_found')
    expect(typedRun.value.status).toBe('done')
    expect(typedRun.value.result?.n).toBe(6)
  })
})

describe('recorded response keys match the types field for field', () => {
  it('databases', () => {
    expectKeys(typedDatabases, ANSWER_KEYS)
    typedDatabases.value.forEach((d) => expectKeys(d, LISTED_DATABASE_KEYS))
  })

  it('vocabulary', () => {
    expectKeys(typedVocabularyImpactMethods, ANSWER_KEYS)
    typedVocabularyImpactMethods.value.forEach((t) => expectKeys(t, TERM_KEYS))
    expectKeys(typedVocabularyCompartments, ANSWER_KEYS)
    typedVocabularyCompartments.value.forEach((t) => expectKeys(t, TERM_KEYS))
  })

  it('search results', () => {
    expectKeys(typedSearchProcesses, LISTING_KEYS)
    typedSearchProcesses.items.forEach((hit) => {
      expectKeys(hit, PROCESS_HIT_KEYS)
      expectRefKeys(hit.ref)
    })
    expectKeys(typedSearchMethods, METHOD_LISTING_KEYS)
    typedSearchMethods.items.forEach((method) => expectKeys(method, LABELLED_METHOD_KEYS))
    const families = [...new Set(typedSearchMethods.items.map((method) => method.impact_method))].sort()
    expect(Object.keys(typedSearchMethods.weighting_sets).sort()).toEqual(families)
    expectKeys(typedSearchElementaryFlows, LISTING_KEYS)
    typedSearchElementaryFlows.items.forEach((hit) => {
      expectKeys(hit, ELEMENTARY_FLOW_HIT_KEYS)
      expectRefKeys(hit.ref)
    })
  })

  it('one elementary flow by reference', () => {
    expectKeys(typedElementaryFlow, ANSWER_KEYS)
    expectKeys(typedElementaryFlow.value, ELEMENTARY_FLOW_KEYS)
    expectRefKeys(typedElementaryFlow.value.ref)
  })

  it('the system cards and the system whole', () => {
    expectKeys(typedSystems, ANSWER_KEYS)
    typedSystems.value.forEach((card) => expectKeys(card, SYSTEM_CARD_KEYS))
    expectKeys(typedSystem, SYSTEM_READ_KEYS)
    expectKeys(typedSystem.value, PRODUCT_SYSTEM_KEYS)
    expectKeys(typedSystem.value.database, DATABASE_KEYS)
    typedSystem.value.processes.forEach(expectProcessKeys)
    expect(new Set(typedSystem.value.parameters.map((p) => p.formula === null))).toEqual(new Set([true, false]))
    typedSystem.value.parameters.forEach((p) => expectKeys(p, PARAMETER_KEYS))
    expect(typedSystem.value.cases.length).toBeGreaterThan(0)
    typedSystem.value.cases.forEach((c) => expectKeys(c, CASE_KEYS))
    expect(new Set(typedSystem.value.scenarios.flatMap((s) => s.overrides.map((o) => o.kind)))).toEqual(new Set(['exchange', 'parameter']))
    typedSystem.value.scenarios.forEach((scenario) => {
      expectKeys(scenario, SCENARIO_KEYS)
      scenario.overrides.forEach(expectOverrideKeys)
    })
  })

  it('the place a copy came from', () => {
    const engineCopy = {
      place: 'engine',
      source: 'the engine that sent it',
      id: 'b7f31920-33c5-4e54-bfa5-c05a2479dc66',
      hash: 'ab4a4851ae4bc8a41d356d0da3b12a8727e59dcd7f46776f7016caa670b616d9',
    } satisfies CopiedFrom
    expectKeys(engineCopy, COPIED_FROM_KEYS)
    expect(typedSystem.value.copied_from).toBeNull()
    expect(typedSystems.value.every((card) => card.copied_from === null)).toBe(true)
  })

  it('the log and its change entries', () => {
    expectKeys(typedLog, ANSWER_KEYS)
    typedLog.value.forEach((entry) => {
      expectKeys(entry, LOG_ENTRY_KEYS)
      expectActorKeys(entry.actor)
      entry.changes.forEach((change) => expectKeys(change, CHANGE_KEYS))
    })
  })

  it('validation', () => {
    expectKeys(typedValidation, ANSWER_KEYS)
    expectKeys(typedValidation.value, VALIDATION_REPORT_KEYS)
    typedValidation.value.cases.forEach((c) => expectKeys(c, VALIDATION_CASE_KEYS))
    expect(typedValidation.value.errors).toEqual([])
  })

  it('validation that fails', () => {
    expectKeys(typedValidationErrors, ANSWER_KEYS)
    expectKeys(typedValidationErrors.value, VALIDATION_REPORT_KEYS)
    typedValidationErrors.value.cases.forEach((c) => expectKeys(c, VALIDATION_CASE_KEYS))
    expect(typedValidationErrors.value.errors.length).toBeGreaterThan(0)
    typedValidationErrors.value.errors.forEach((e) => expectKeys(e, VALIDATION_ISSUE_KEYS))
  })

  it('the simulation defaults', () => {
    expectKeys(typedMonteCarlo, ANSWER_KEYS)
    expectKeys(typedMonteCarlo.value, MONTE_CARLO_CONFIG_KEYS)
  })

  it('the arrangement of the cards', () => {
    expectKeys(typedLayout, ANSWER_KEYS)
    expectKeys(typedLayout.value, ARRANGEMENT_KEYS)
    expectKeys(typedLayout.value.card, CARD_GEOMETRY_KEYS)
    expect(typedLayout.value.cards.length).toBeGreaterThan(0)
    typedLayout.value.cards.forEach((card) => expectKeys(card, PLACEMENT_KEYS))
    typedLayout.value.stages.forEach((stage) => {
      expectKeys(stage, STAGE_REGIONS_KEYS)
      stage.regions.forEach((region) => expectKeys(region, REGION_KEYS))
    })
    typedLayout.value.shared_suppliers.forEach((supplier) => expectKeys(supplier, SHARED_SUPPLIER_KEYS))
  })

  it('requests', () => {
    expectKeys(typedRequests, ANSWER_KEYS)
    typedRequests.value.forEach((request) => {
      expectKeys(request, REQUEST_KEYS)
      expectActorKeys(request.actor)
      if (request.outcome) {
        expectKeys(request.outcome, OUTCOME_KEYS)
        expectActorKeys(request.outcome.actor)
      }
    })
    expect(typedRequests.value.some((r) => r.outcome !== null)).toBe(true)
  })

  it('impact', () => {
    expectKeys(typedImpact, ANSWER_KEYS)
    expectKeys(typedImpact.value, IMPACT_RESULT_KEYS)
    typedImpact.value.methods.forEach((method) => expectKeys(method, METHOD_KEYS))
    typedImpact.value.scores.forEach((score) => expectScoreKeys(score, typedImpact.value.methods))
    typedImpact.value.totals.forEach(expectTotalKeys)
    expect(typedImpact.value.variants).toEqual([])
    expect(typedImpact.value.uncertainty).toBeNull()
  })

  it('impact with variants and Monte Carlo', () => {
    expectKeys(typedImpactMonteCarlo, ANSWER_KEYS)
    expectKeys(typedImpactMonteCarlo.value, IMPACT_RESULT_KEYS)
    typedImpactMonteCarlo.value.methods.forEach((method) => expectKeys(method, METHOD_KEYS))
    typedImpactMonteCarlo.value.scores.forEach((score) => expectScoreKeys(score, typedImpactMonteCarlo.value.methods))
    expect(typedImpactMonteCarlo.value.variants.length).toBeGreaterThan(0)
    typedImpactMonteCarlo.value.variants.forEach((variant) => {
      expectKeys(variant, VARIANT_SCORES_KEYS)
      variant.scores.forEach((score) => expectScoreKeys(score, typedImpactMonteCarlo.value.methods))
      variant.totals.forEach(expectTotalKeys)
      expect(variant.paired_deltas).toHaveLength(variant.scores.length)
      variant.paired_deltas?.forEach((paired) => expectKeys(paired, PAIRED_DELTA_KEYS))
      expect(variant.uncertainty).not.toBeNull()
      if (variant.uncertainty) {
        expectKeys(variant.uncertainty, MONTE_CARLO_RESULT_KEYS)
        variant.uncertainty.categories.forEach((category) => expectKeys(category.summary, MONTE_CARLO_SUMMARY_KEYS))
      }
    })
    const uncertainty = typedImpactMonteCarlo.value.uncertainty
    expect(uncertainty).not.toBeNull()
    if (uncertainty) {
      expectKeys(uncertainty, MONTE_CARLO_RESULT_KEYS)
      const ids = typedImpactMonteCarlo.value.methods.map((method) => method.id)
      if (uncertainty.gating_method !== null) expect(ids).toContain(uncertainty.gating_method)
      for (const id of [...uncertainty.constant, ...uncertainty.indistinguishable_from_zero]) expect(ids).toContain(id)
      uncertainty.categories.forEach((category) => {
        expectKeys(category, MONTE_CARLO_CATEGORY_KEYS)
        expect(category.histogram).toBeNull()
        expect(typedImpactMonteCarlo.value.methods.map((method) => method.id)).toContain(category.method_id)
        expectKeys(category.summary, MONTE_CARLO_SUMMARY_KEYS)
      })
    }
  })

  it('contributions by process', () => {
    expectKeys(typedByProcess, ANSWER_KEYS)
    expectContributionKeys(typedByProcess.value)
    const processes = typedByProcess.value.processes
    expect(processes).toBeDefined()
    processes?.forEach((hotspot) => {
      expectKeys(hotspot, HOTSPOT_KEYS)
      expectRefKeys(hotspot.ref)
    })
    expect(typedByProcess.value.root).toBeUndefined()
    expect(typedByProcess.value.flows).toBeUndefined()
    if (typedByProcess.value.cut) expectKeys(typedByProcess.value.cut, CUT_KEYS)
  })

  it('contributions by flow', () => {
    expectKeys(typedByFlow, ANSWER_KEYS)
    expectContributionKeys(typedByFlow.value)
    const flows = typedByFlow.value.flows
    expect(flows).toBeDefined()
    flows?.forEach((hotspot) => {
      expectKeys(hotspot, FLOW_HOTSPOT_KEYS)
      expectKeys(hotspot.flow, ELEMENTARY_FLOW_REF_KEYS)
    })
    expect(typedByFlow.value.processes).toBeUndefined()
    expect(typedByFlow.value.root).toBeUndefined()
  })

  it('contributions by path', () => {
    expectKeys(typedByPath, ANSWER_KEYS)
    expectContributionKeys(typedByPath.value)
    expect(typedByPath.value.root).toBeDefined()
    if (typedByPath.value.root) expectTreeNodeKeys(typedByPath.value.root)
    expect(typedByPath.value.processes).toBeUndefined()
    expect(typedByPath.value.flows).toBeUndefined()
    expect(typedByPath.value.cut).toBeUndefined()
  })

  it('contributions by stage', () => {
    expectKeys(typedByStage, ANSWER_KEYS)
    expectContributionKeys(typedByStage.value)
    const stages = typedByStage.value.stages
    expect(stages).toBeDefined()
    stages?.forEach((part) => {
      expectKeys(part, STAGE_PART_KEYS)
      part.processes.forEach((process) => {
        expectKeys(process, STAGE_PROCESS_KEYS)
        expectRefKeys(process.ref)
        process.inputs.forEach((input) => {
          expectKeys(input, STAGE_INPUT_KEYS)
          if (input.kind === 'remainder') expect(input.ref).toBeNull()
          else expectRefKeys(input.ref)
        })
      })
    })
    expect(typedByStage.value.by).toBe('stage')
    expect(typedByStage.value.processes).toBeUndefined()
    expect(typedByStage.value.root).toBeUndefined()
    expect(typedByStage.value.flows).toBeUndefined()
  })

  it('contributions with avoided products', () => {
    expectKeys(typedByWords, ANSWER_KEYS)
    expectContributionKeys(typedByWords.value)
    const avoided = typedByWords.value.avoided_products
    expect(avoided).toBeDefined()
    expect(avoided!.length).toBeGreaterThan(0)
    for (const one of avoided!) {
      expectKeys(one, AVOIDED_PART_KEYS)
      expectRefKeys(one.taken_by)
      expectRefKeys(one.ref)
    }
    expect(typedByWords.value.without_avoided).not.toBeNull()
    expect(typedByWords.value.avoided_total).toBeDefined()
    expect(avoided!.every((one) => one.taken_by_name.length > 0)).toBe(true)
  })

  it('inventory', () => {
    expectKeys(typedInventory, INVENTORY_LISTING_KEYS)
    typedInventory.items.forEach((row) => {
      expectKeys(row, INVENTORY_ROW_KEYS)
      expectKeys(row.flow, ELEMENTARY_FLOW_REF_KEYS)
      expectRefKeys(row.source)
    })
  })

  it('a background process with its exchanges', () => {
    expectKeys(typedBackgroundProcess, ANSWER_KEYS)
    expectKeys(typedBackgroundProcess.value, BACKGROUND_PROCESS_KEYS)
    expectRefKeys(typedBackgroundProcess.value.ref)
    const exchanges = typedBackgroundProcess.value.exchanges
    expect(exchanges).not.toBeNull()
    exchanges?.forEach((exchange) => {
      expectKeys(exchange, BACKGROUND_EXCHANGE_KEYS)
      if (exchange.input !== null) expectRefKeys(exchange.input)
    })
  })

  it('a run and the runs of a system', () => {
    expectKeys(typedRun, ANSWER_KEYS)
    expectRunKeys(typedRun.value)
    expectKeys(typedRuns, ANSWER_KEYS)
    typedRuns.value.forEach((listed) => expectRunStateKeys(listed))
  })

  it('the explorer’s summary and schemes', () => {
    expectKeys(typedExplorerSummary, ANSWER_KEYS)
    expectKeys(typedExplorerSummary.value, DATABASE_SUMMARY_KEYS)
    expectKeys(typedExplorerSchemes, ANSWER_KEYS)
    typedExplorerSchemes.value.forEach((scheme) => expectKeys(scheme, CLASSIFICATION_SCHEME_KEYS))
  })

  it('a classification tree, a node and its child', () => {
    expectKeys(typedExplorerTree, ANSWER_KEYS)
    expect(typedExplorerTree.value.length).toBeGreaterThan(0)
    typedExplorerTree.value.forEach(expectClassificationNodeKeys)
    const parent = typedExplorerTree.value.find((node) => node.children.length > 0)
    expect(parent).toBeDefined()
    if (!parent) return
    expectKeys(parent, CLASSIFICATION_NODE_KEYS)
    expectKeys(parent.children[0], CLASSIFICATION_NODE_KEYS)
    expect(parent.children[0].id).not.toBe(parent.id)
  })

  it('the processes under a node', () => {
    expectKeys(typedExplorerProcesses, ANSWER_KEYS)
    expectKeys(typedExplorerProcesses.value, PAGE_KEYS)
    typedExplorerProcesses.value.items.forEach((hit) => {
      expectKeys(hit, PROCESS_HIT_KEYS)
      expectRefKeys(hit.ref)
    })
    expect(typedExplorerProcesses.value.items.length).toBeGreaterThan(0)
  })

  it('the compartments and their sub-compartments', () => {
    expectKeys(typedExplorerCompartments, ANSWER_KEYS)
    typedExplorerCompartments.value.forEach((compartment) => {
      expectKeys(compartment, COMPARTMENT_KEYS)
      compartment.sub_compartments.forEach((sub) => expectKeys(sub, SUB_COMPARTMENT_KEYS))
    })
    expect(typedExplorerCompartments.value.some((compartment) => compartment.sub_compartments.length > 0)).toBe(true)
  })

  it('the flows in a compartment', () => {
    expectKeys(typedExplorerFlows, ANSWER_KEYS)
    expectKeys(typedExplorerFlows.value, PAGE_KEYS)
    typedExplorerFlows.value.items.forEach((hit) => {
      expectKeys(hit, ELEMENTARY_FLOW_HIT_KEYS)
      expectRefKeys(hit.ref)
    })
    expect(typedExplorerFlows.value.items.length).toBeGreaterThan(0)
  })

  it('the method tree and an indicator’s factors', () => {
    expectKeys(typedExplorerMethods, ANSWER_KEYS)
    typedExplorerMethods.value.forEach((family) => {
      expectKeys(family, METHOD_FAMILY_KEYS)
      family.categories.forEach((category) => {
        expectKeys(category, METHOD_CATEGORY_KEYS)
        category.indicators.forEach((indicator) => expectKeys(indicator, METHOD_KEYS))
      })
    })
    expectKeys(typedExplorerFactors, ANSWER_KEYS)
    expectKeys(typedExplorerFactors.value, PAGE_KEYS)
    typedExplorerFactors.value.items.forEach((factor) => {
      expectKeys(factor, FACTOR_KEYS)
      expectKeys(factor.flow, ELEMENTARY_FLOW_REF_KEYS)
    })
    expect(typedExplorerFactors.value.items.length).toBeGreaterThan(0)
  })

  it('the not-found error envelope', () => {
    expectKeys(typedNotFound, ERROR_ENVELOPE_KEYS)
  })

  it('the reports the store holds', () => {
    expectKeys(typedReports, ANSWER_KEYS)
    expect(typedReports.value.length).toBeGreaterThan(0)
    typedReports.value.forEach((summary) => {
      expectKeys(summary, LISTED_REPORT_KEYS)
      expectActorKeys(summary.updated_by)
      summary.sources.forEach((source) => expectKeys(source, SOURCE_REF_KEYS))
      summary.groups.forEach((group) => expectKeys(group, GROUP_HEADING_KEYS))
    })
    expect(typedReports.value[0].moved).toEqual([])
    expect(typedReports.value[0].groups.map((group) => group.number)).toEqual([null, '1'])
  })

  it('the reports the store holds as deleted', () => {
    expectKeys(typedReportsDeleted, ANSWER_KEYS)
    expect(typedReportsDeleted.value.length).toBeGreaterThan(0)
    typedReportsDeleted.value.forEach((summary) => {
      expectKeys(summary, LISTED_REPORT_KEYS)
      expectActorKeys(summary.updated_by)
      summary.sources.forEach((source) => expectKeys(source, SOURCE_REF_KEYS))
      summary.groups.forEach((group) => expectKeys(group, GROUP_HEADING_KEYS))
    })
  })

  it('one report, its document and every block it answered', () => {
    expectKeys(typedReport, REPORT_ANSWER_KEYS)
    expectKeys(typedReport.value, HYDRATED_REPORT_KEYS)
    expectKeys(typedReport.value.words, REPORT_WORDS_KEYS)
    expectKeys(typedReport.value.look, LOOK_STATE_KEYS)
    expect(typedReport.value.figures.length).toBeGreaterThan(0)
    typedReport.value.figures.forEach((figure) => {
      expectKeys(figure, CITED_FIGURE_KEYS)
      expect(figure.placeholder).toBe('{{' + figure.key + '}}')
    })
    expect(typedReport.value.methods.length).toBeGreaterThan(0)
    typedReport.value.methods.forEach((method) => expectKeys(method, REPORT_METHOD_KEYS))
    typedReport.value.log.forEach((entry) => {
      expectKeys(entry, REPORT_LOG_ENTRY_KEYS)
      expectActorKeys(entry.actor)
    })
    expectKeys(typedReport.value.document, REPORT_DOCUMENT_KEYS)
    expectKeys(typedReport.value.document.cover, REPORT_COVER_KEYS)
    typedReport.value.document.sources.forEach((source) => expectKeys(source, SOURCE_REF_KEYS))
    typedReport.value.document.groups.forEach((group) => {
      expectKeys(group, NAMED_GROUP_KEYS)
      group.blocks.forEach((held) => {
        if (held.kind === 'narrative') expectKeys(held, NARRATIVE_BLOCK_KEYS)
      })
    })
    typedReport.value.sources.forEach((source) => {
      expectKeys(source, HYDRATED_SOURCE_KEYS)
      if (source.database) expectKeys(source.database, DATABASE_KEYS)
    })
    expect(Object.keys(typedReport.value.blocks).length).toBeGreaterThan(0)
    expect(typedReport.value.sections.length).toBeGreaterThan(0)
    typedReport.value.sections.forEach((section) => {
      expectKeys(section, HYDRATED_SECTION_KEYS)
      section.items.forEach((item) => expectKeys(item, SECTION_ITEM_KEYS))
    })
    expectKeys(typedReport.value.check, REPORT_CHECK_KEYS)
    Object.values(typedReport.value.blocks).forEach((block) => {
      if (block.form === 'table') {
        expectKeys(block, HYDRATED_TABLE_KEYS)
        block.columns.forEach((column) => expectKeys(column, TABLE_COLUMN_KEYS))
        block.rows.forEach((row) => expectKeys(row, TABLE_ROW_KEYS))
      } else if (block.form === 'gate') {
        expectKeys(block, HYDRATED_GATE_KEYS)
        block.findings.forEach((finding) => expectKeys(finding, GATE_FINDING_KEYS))
      } else if (block.form === 'headline') {
        expectKeys(block, HYDRATED_HEADLINE_KEYS)
        block.facts.forEach((fact) => expectKeys(fact, PRINTED_FACT_KEYS))
      } else if (block.form === 'graph') {
        expectKeys(block, HYDRATED_GRAPH_KEYS)
        expect(block.graph).not.toBeNull()
        expect(block.layout).not.toBeNull()
        expectKeys(block.graph!, STAGE_GRAPH_KEYS)
        block.graph!.nodes.forEach((node) => expectKeys(node, STAGE_NODE_KEYS))
        block.graph!.arrows.forEach((arrow) => expectKeys(arrow, STAGE_ARROW_KEYS))
        expectKeys(block.layout!, STAGE_LAYOUT_KEYS)
        for (const drawing of [block.layout!.roomy, block.layout!.close]) {
          if (drawing === null) continue
          expectKeys(drawing, STAGE_DRAWING_KEYS)
          drawing.stages.forEach((stage) => expectKeys(stage, PLACED_STAGE_KEYS))
          drawing.arrows.forEach((arrow) => expectKeys(arrow, PLACED_ARROW_KEYS))
        }
      } else if (block.form === 'image') {
        expectKeys(block, HYDRATED_IMAGE_KEYS)
      } else {
        expectKeys(block, HYDRATED_NARRATIVE_KEYS)
        expectKeys(block.check, NARRATIVE_CHECK_KEYS)
        block.moved.forEach((line) => expect(typeof line).toBe('string'))
        block.check.moved.forEach((figure) => expectKeys(figure, MOVED_FIGURE_KEYS))
        block.check.moved_sources.forEach((source) => expectKeys(source, MOVED_SOURCE_KEYS))
        const parts: BodyPart[] = block.parts
        expect(parts.length).toBeGreaterThan(0)
        parts.forEach(expectBodyPartKeys)
        const written = typedReport.value.document.groups
          .flatMap((group) => group.blocks)
          .find((held) => held.id === block.id)
        if (written?.kind === 'narrative') {
          expect(parts.map((part) => (part.kind === 'text' ? part.text : part.source)).join('')).toBe(written.body)
        }
        const runs: ProseRun[] = block.runs ?? []
        expect(runs.length).toBeGreaterThan(0)
        runs.forEach((run) => {
          if (run.kind === 'text') {
            expectKeys(run, TEXT_RUN_KEYS)
          } else {
            expectKeys(run, FIGURE_RUN_KEYS)
            run.cites.forEach((cite) => expectKeys(cite, CITED_FIGURE_KEYS))
          }
        })
      }
    })
  })

  it('the draft a report that does not pass opens with', () => {
    const draft: Draft = {
      heading: 'Draft · incomplete',
      lines: [
        {
          section_id: 'findings',
          block_id: 'scores',
          text: '1 Findings — Scores of each source: This figure has nothing to show.',
        },
      ],
      groups: [
        {
          text: 'This figure has nothing to show.',
          count: '1 part',
          parts: [
            {
              section_id: 'findings',
              block_id: 'scores',
              name: '1 Findings — Scores of each source',
              reason: 'the table holds no rows',
            },
          ],
        },
      ],
      next: 'review',
    }
    expectKeys(draft, DRAFT_KEYS)
    draft.lines.forEach((line) => expectKeys(line, DRAFT_LINE_KEYS))
    draft.groups.forEach((group) => {
      expectKeys(group, DRAFT_GROUP_KEYS)
      group.parts.forEach((part) => expectKeys(part, DRAFT_PART_KEYS))
    })
    expect(typedReport.value.draft).toBeNull()
  })

  it('the check of a report', () => {
    expectKeys(typedReportCheck, ANSWER_KEYS)
    expectKeys(typedReportCheck.value, REPORT_CHECK_KEYS)
    typedReportCheck.value.sources.forEach((source) => {
      expectKeys(source, HYDRATED_SOURCE_KEYS)
    })
    typedReportCheck.value.boundaries.forEach((boundary) => {
      expectKeys(boundary, SOURCE_BOUNDARY_KEYS)
      Object.values(boundary.taken).forEach((amounts) => amounts.forEach((amount) => expectKeys(amount, TAKEN_AWAY_KEYS)))
    })
    typedReportCheck.value.narratives.forEach((narrative) => {
      expectKeys(narrative, NARRATIVE_STATUS_KEYS)
      narrative.moved.forEach((figure) => expectKeys(figure, MOVED_FIGURE_KEYS))
      narrative.moved_sources.forEach((source) => expectKeys(source, MOVED_SOURCE_KEYS))
    })
    typedReportCheck.value.incomplete.forEach((entry) => expectKeys(entry, INCOMPLETE_BLOCK_KEYS))
    typedReportCheck.value.gates.forEach((gate) => {
      expectKeys(gate, HYDRATED_GATE_KEYS)
      gate.findings.forEach((finding) => expectKeys(finding, GATE_FINDING_KEYS))
    })
  })
})
