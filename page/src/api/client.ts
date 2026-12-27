import type {
  AccountEntry,
  AgentSummary,
  Answer,
  BackgroundProcess,
  Brand,
  Call,
  ClassificationNode,
  ClassificationScheme,
  CloudCopy,
  Compartment,
  ContributionArguments,
  ContributionResult,
  Credential,
  CredentialKind,
  DatabaseSource,
  DatabaseSummary,
  ElementaryFlow,
  ElementaryFlowHit,
  ErrorEnvelope,
  Factor,
  Holding,
  ImpactArguments,
  ImpactResult,
  InventoryArguments,
  InventoryListing,
  Install,
  InstallDraft,
  Json,
  Language,
  ListedDatabase,
  ListedReport,
  Listing,
  LogEntry,
  LookSettings,
  NamedGroup,
  ParameterSpace,
  PendingCopy,
  Arrangement,
  MethodFamily,
  MethodListing,
  MonteCarloConfig,
  Outline,
  Page,
  PlacedBlock,
  ProcessHit,
  ProductSystem,
  ReportAnswer,
  ReportBlock,
  ReportCover,
  Request,
  RequestDraft,
  ReportDocument,
  Rerun,
  ReportFormat,
  ReportSummary,
  ReportTemplate,
  ReportWritten,
  ReportedSeparately,
  SourceRef,
  Run,
  RunState,
  ServerInfo,
  StartRunArguments,
  StoredTemplate,
  SystemCard,
  SystemRead,
  SystemRow,
  Term,
  TemplateSections,
  TemplateSummary,
  Unchanged,
  ValidationReport,
  Value,
  VocabularyKind,
  WaitingCopy,
} from './types'

export class ApiError extends Error {
  readonly status: number
  readonly kind: string
  readonly details: ErrorEnvelope['details']
  constructor(status: number, envelope: ErrorEnvelope) {
    super(envelope.message)
    this.status = status
    this.kind = envelope.error
    this.details = envelope.details
  }
}

let token: string | null = null

export function rememberToken(fromSearch: string): void {
  const found = new URLSearchParams(fromSearch).get('token')
  if (found) token = found
}

export function currentToken(): string | null {
  return token
}

/** A path's address, its query and its hash, which is drawn last whatever the query holds. */
function parts(path: string): { address: string; search: string; hash: string } {
  const hashed = path.indexOf('#')
  const hash = hashed === -1 ? '' : path.slice(hashed)
  const rest = hashed === -1 ? path : path.slice(0, hashed)
  const asked = rest.indexOf('?')
  if (asked === -1) return { address: rest, search: '', hash }
  return { address: rest.slice(0, asked), search: rest.slice(asked + 1), hash }
}

export function withToken(path: string): string {
  if (!token) return path
  const { address, search, hash } = parts(path)
  const params = new URLSearchParams(search)
  params.set('token', token)
  return `${address}?${params.toString()}${hash}`
}

export function withoutToken(path: string): string {
  const { address, search, hash } = parts(path)
  if (search === '') return path
  const params = new URLSearchParams(search)
  params.delete('token')
  const rest = params.toString()
  return (rest ? `${address}?${rest}` : address) + hash
}

export interface ResultFile {
  blob: Blob
  name: string
}

function fileNamed(disposition: string | null): string {
  const named = /filename="([^"]+)"/.exec(disposition ?? '')
  if (named === null) throw new Error('the server named no file')
  return named[1]
}

const inflight = new Map<number, number>()
let calls = 0

export function oldestPending(now: number = Date.now()): number | null {
  if (inflight.size === 0) return null
  return now - Math.min(...inflight.values())
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const id = calls++
  inflight.set(id, Date.now())
  try {
    const response = await fetch(withToken(path), { ...init, headers: { 'content-type': 'application/json', ...init?.headers } })
    const text = await response.text()
    const body: unknown = text ? JSON.parse(text) : null
    if (!response.ok) {
      const envelope = body as ErrorEnvelope
      throw new ApiError(response.status, envelope)
    }
    return body as T
  } finally {
    inflight.delete(id)
  }
}

function query(params: Record<string, string | number | string[] | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    for (const one of Array.isArray(value) ? value : [String(value)]) search.append(key, one)
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

const systems = '/api/product-systems'
const databases = '/api/databases'
const reports = '/api/reports'
const reportTemplates = '/api/report-templates'
const pendingCopies = '/api/pending-copies'

export interface NamedWrite {
  actor: string | null
}

/** A write's body as the routes read it: the fields given, and `actor` only for a form that names the person a local engine writes as. */
function named<T extends NamedWrite>(body: T): string {
  const { actor, ...rest } = body
  return JSON.stringify(actor === null ? rest : { actor, ...rest })
}

async function postForm(path: string, field: string, file: File, actor: string | null, stated: Record<string, string> = {}): Promise<LogEntry | Unchanged> {
  const form = new FormData()
  form.set(field, file)
  if (actor !== null) form.set('actor', actor)
  for (const [name, value] of Object.entries(stated)) form.set(name, value)
  const response = await fetch(withToken(path), { method: 'POST', body: form })
  const body: unknown = await response.json()
  if (!response.ok) throw new ApiError(response.status, body as ErrorEnvelope)
  return body as LogEntry | Unchanged
}

export const api = {
  databases: () => call<Answer<ListedDatabase[]>>(databases),
  vocabulary: (database: string, kind: VocabularyKind) => call<Answer<Term[]>>(`${databases}/${database}/vocabulary/${kind}`),
  searchProcesses: (database: string, params: { query: string; location?: string; unit?: string; limit?: number; cursor?: string }) =>
    call<Listing<ProcessHit>>(`${databases}/${database}/processes${query(params)}`),
  searchElementaryFlows: (database: string, params: { query: string; compartment?: string; limit?: number; cursor?: string }) =>
    call<Listing<ElementaryFlowHit>>(`${databases}/${database}/elementary-flows${query(params)}`),
  searchMethods: (database: string, params: { query: string; limit?: number; cursor?: string }) =>
    call<MethodListing>(`${databases}/${database}/methods${query(params)}`),
  backgroundProcess: (database: string, ref: string) => call<Answer<BackgroundProcess>>(`${databases}/${database}/processes/${ref}`),
  elementaryFlow: (database: string, id: string) => call<Answer<ElementaryFlow>>(`${databases}/${database}/elementary-flows/${id}`),
  elementaryFlows: (database: string, ids: string[]) =>
    call<Answer<ElementaryFlow[]>>(`${databases}/${database}/elementary-flows/read`, { method: 'POST', body: JSON.stringify({ ids }) }),
  summary: (database: string) =>
    call<Answer<DatabaseSummary>>(`${databases}/${encodeURIComponent(database)}/summary`),
  schemes: (database: string) =>
    call<Answer<ClassificationScheme[]>>(`${databases}/${encodeURIComponent(database)}/classifications`),
  tree: (database: string, scheme: string) =>
    call<Answer<ClassificationNode[]>>(
      `${databases}/${encodeURIComponent(database)}/classifications/${encodeURIComponent(scheme)}`,
    ),
  underNode: (database: string, scheme: string, params: { node: string; query?: string; limit?: number; cursor?: string; item?: string }) =>
    call<Answer<Page<ProcessHit>>>(
      `${databases}/${encodeURIComponent(database)}/classifications/${encodeURIComponent(scheme)}/processes${query(params)}`,
    ),
  compartments: (database: string) =>
    call<Answer<Compartment[]>>(`${databases}/${encodeURIComponent(database)}/compartments`),
  flowsIn: (database: string, compartment: string, params: { sub_compartment?: string; query?: string; limit?: number; cursor?: string; item?: string }) =>
    call<Answer<Page<ElementaryFlowHit>>>(
      `${databases}/${encodeURIComponent(database)}/compartments/${encodeURIComponent(compartment)}/flows${query(params)}`,
    ),
  methodTree: (database: string) =>
    call<Answer<MethodFamily[]>>(`${databases}/${encodeURIComponent(database)}/impact-methods`),
  factors: (database: string, id: string, params: { query?: string; limit?: number; cursor?: string }) =>
    call<Answer<Page<Factor>>>(
      `${databases}/${encodeURIComponent(database)}/impact-methods/${encodeURIComponent(id)}/factors${query(params)}`,
    ),
  systems: (signal?: AbortSignal) => call<Answer<SystemCard[]>>(systems, { signal }),
  home: (signal?: AbortSignal) => call<Answer<SystemRow[]>>('/api/home', { signal }),
  system: (id: string, signal?: AbortSignal) => call<SystemRead>(`${systems}/${id}`, { signal }),
  systemAs: (id: string, variant: string) => call<SystemRead>(`${systems}/${id}?variant=${encodeURIComponent(variant)}`),
  parameters: (id: string, hash?: string, variant?: string) => call<Answer<ParameterSpace>>(`${systems}/${id}/parameters${query({ hash, variant })}`),
  log: (id: string, signal?: AbortSignal) => call<Answer<LogEntry[]>>(`${systems}/${id}/log`, { signal }),
  version: (id: string, hash: string) => call<ProductSystem>(`${systems}/${id}/versions/${hash}`),
  holding: (id: string, hash: string) => call<Holding>(`${systems}/${id}/versions/${hash}/holding`),
  validation: (id: string, target?: string, signal?: AbortSignal) => call<Answer<ValidationReport>>(`${systems}/${id}/validation${query({ target })}`, { signal }),
  anchors: (id: string, signal?: AbortSignal) => call<Answer<string[]>>(`${systems}/${id}/anchors`, { signal }),
  layout: (id: string, variant: string | null = null, expanded: string[] = [], signal?: AbortSignal) =>
    call<Answer<Arrangement>>(`${systems}/${id}/layout${query({ variant: variant ?? undefined, expanded })}`, { signal }),
  placeCards: (id: string, placements: { code: string; x: number; y: number }[], variant: string | null = null, expanded: string[] = []) =>
    call<Answer<Arrangement>>(`${systems}/${id}/layout`, {
      method: 'POST',
      body: JSON.stringify({ placements, ...(variant === null ? {} : { variant }), ...(expanded.length === 0 ? {} : { expanded }) }),
    }),
  releaseCards: (id: string, variant: string | null = null, expanded: string[] = []) =>
    call<Answer<Arrangement>>(`${systems}/${id}/layout${query({ variant: variant ?? undefined, expanded })}`, { method: 'DELETE' }),
  agents: (signal?: AbortSignal) => call<Value<AgentSummary[]>>('/api/agents', { signal }),
  activity: (params: { agent?: string; product_system_id?: string; after?: string }) => call<Value<Call[]>>(`/api/activity${query(params)}`),
  trail: (id: string, seq: number) => call<Value<Call[]>>(`${systems}/${id}/log/${seq}/trail`),
  openTrail: (agent: string, systemId: string, signal?: AbortSignal) =>
    call<Value<Call[]>>(`/api/agents/${encodeURIComponent(agent)}/trail?product_system_id=${encodeURIComponent(systemId)}`, { signal }),
  rerun: (callId: string) => call<Value<Rerun>>(`/api/activity/${callId}/rerun`, { method: 'POST' }),
  allEventsUrl: () => withToken('/api/events'),
  impact: (id: string, body: ImpactArguments, started = false) =>
    call<Answer<ImpactResult>>(`${systems}/${id}/impact${started ? '?started=true' : ''}`, { method: 'POST', body: JSON.stringify(body) }),
  calculations: (id: string) => call<Value<Call[]>>(`${systems}/${id}/calculations`),
  contributions: (id: string, body: ContributionArguments) =>
    call<Answer<ContributionResult>>(`${systems}/${id}/contributions`, { method: 'POST', body: JSON.stringify(body) }),
  inventory: (id: string, body: InventoryArguments) => call<InventoryListing>(`${systems}/${id}/inventory`, { method: 'POST', body: JSON.stringify(body) }),
  runs: (id: string) => call<Answer<RunState[]>>(`${systems}/${id}/runs`),
  startRun: (id: string, body: StartRunArguments) => call<Answer<Run>>(`${systems}/${id}/runs?started=true`, { method: 'POST', body: JSON.stringify(body) }),
  run: (runId: string) => call<Answer<Run>>(`/api/runs/${runId}`),
  cancelRun: (runId: string) => call<Answer<Run>>(`/api/runs/${runId}/cancel`, { method: 'POST' }),
  sources: () => call<Answer<DatabaseSource[]>>('/api/sources'),
  installs: () => call<Answer<Install[]>>('/api/installs'),
  install: (id: string) => call<Answer<Install>>(`/api/installs/${id}`),
  postInstall: (body: Omit<InstallDraft, 'actor'>) => call<Answer<Install>>('/api/installs', { method: 'POST', body: JSON.stringify(body) }),
  cancelInstall: (id: string) => call<Answer<Install>>(`/api/installs/${id}/cancel`, { method: 'POST' }),
  uploadDatabase: async (form: FormData): Promise<Answer<Install>> => {
    const response = await fetch(withToken('/api/installs/openlca'), { method: 'POST', body: form })
    const body: unknown = await response.json()
    if (!response.ok) throw new ApiError(response.status, body as ErrorEnvelope)
    return body as Answer<Install>
  },
  licenceUrl: (id: string) => withToken(`/api/installs/${id}/licence`),
  credentials: () => call<{ held: CredentialKind[] }>('/api/credentials'),
  accountEntry: () => call<AccountEntry>('/api/credentials/entry'),
  putCredential: (kind: CredentialKind, account: Credential) => call<null>(`/api/credentials/${kind}`, { method: 'PUT', body: JSON.stringify(account) }),
  deleteCredential: (kind: CredentialKind) => call<null>(`/api/credentials/${kind}`, { method: 'DELETE' }),
  server: () => call<ServerInfo>('/api/server'),
  brand: () => call<Brand>('/api/brand'),
  setBrand: (body: { name: string; primary: string; accent: string }) =>
    call<Brand>('/api/brand', { method: 'POST', body: JSON.stringify(body) }),
  brandLogoUrl: (sha256: string) => withToken(`/api/brand/logo?v=${sha256}`),
  uploadBrandLogo: async (file: File): Promise<Brand> => {
    const form = new FormData()
    form.set('file', file)
    const response = await fetch(withToken('/api/brand/logo'), { method: 'POST', body: form })
    const body: unknown = await response.json()
    if (!response.ok) throw new ApiError(response.status, body as ErrorEnvelope)
    return body as Brand
  },
  deleteBrandLogo: () => call<Brand>('/api/brand/logo/delete', { method: 'POST' }),
  monteCarlo: () => call<Answer<MonteCarloConfig>>('/api/monte-carlo'),
  reports: (deleted = false) => call<Answer<ListedReport[]>>(`/api/reports${query({ deleted: deleted ? 'true' : undefined })}`),
  report: (id: string, seq?: number) => call<ReportAnswer>(`/api/reports/${id}${query({ seq })}`),
  reportTemplates: (retired = false) => call<Answer<TemplateSummary[]>>(`${reportTemplates}${query({ retired: retired ? 'true' : undefined })}`),
  reportLooks: () => call<{ looks: string[] }>('/api/report-looks'),
  reportTemplate: (id: string, revision?: number) => call<Answer<StoredTemplate>>(`${reportTemplates}/${id}${query({ revision })}`),
  createReportTemplate: (
    body: NamedWrite & { name: string; description?: string; report_id?: string | null; standing?: string[] | null; language?: Language; look?: string; settings?: LookSettings; outline?: Outline },
  ) => call<ReportWritten<ReportTemplate>>(reportTemplates, { method: 'POST', body: named(body) }),
  updateReportTemplate: (
    id: string,
    body: NamedWrite & { base: number; name?: string; description?: string; language?: Language; look?: string; settings?: LookSettings; outline?: Outline; retired?: boolean },
  ) => call<ReportWritten<ReportTemplate>>(`${reportTemplates}/${id}`, { method: 'POST', body: named(body) }),
  addTemplateSections: (id: string, body: NamedWrite & { base: number; method_ids: string[] }) =>
    call<Answer<TemplateSections>>(`${reports}/${id}/template-sections`, { method: 'POST', body: named(body) }),
  previewReport: async (id: string, body: { look: string; settings: LookSettings }, signal?: AbortSignal): Promise<Blob> => {
    const response = await fetch(withToken(`${reports}/${id}/preview`), {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    })
    if (!response.ok) {
      const answer: unknown = await response.json()
      throw new ApiError(response.status, answer as ErrorEnvelope)
    }
    return new Blob([await response.arrayBuffer()], { type: response.headers.get('content-type') ?? '' })
  },
  reportExportUrl: (id: string, format: ReportFormat) => withToken(`/api/reports/${id}/export?format=${format}`),
  reportImageUrl: (id: string, sha256: string) => withToken(`/api/reports/${id}/images/${sha256}`),
  createReport: (body: NamedWrite & { title: string; description: string; template?: string }) =>
    call<ReportWritten<ReportDocument>>(reports, { method: 'POST', body: named(body) }),
  updateReport: (id: string, body: NamedWrite & { base: number; title?: string; description?: string; language?: Language; look?: string; cover?: ReportCover; settings?: LookSettings; template?: string }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}`, { method: 'POST', body: named(body) }),
  deleteReport: (id: string, body: NamedWrite & { base: number; for_good?: boolean }) =>
    call<ReportSummary>(`${reports}/${id}/delete`, { method: 'POST', body: named(body) }),
  restoreReport: (id: string, body: NamedWrite & { base: number; seq?: number }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/restore`, { method: 'POST', body: named(body) }),
  addReportSource: (id: string, body: NamedWrite & { base: number; source: SourceRef }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/sources`, { method: 'POST', body: named(body) }),
  changeReportSource: (
    id: string,
    alias: string,
    body: NamedWrite & {
      base: number
      quantity?: number
      variant?: string | null
      role?: string | null
      label?: string
      metadata?: Record<string, Json>
      reported_separately?: ReportedSeparately | null
    },
  ) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/sources/${encodeURIComponent(alias)}`, { method: 'POST', body: named(body) }),
  removeReportSource: (id: string, alias: string, body: NamedWrite & { base: number }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/sources/${encodeURIComponent(alias)}/delete`, { method: 'POST', body: named(body) }),
  rebaseReportSources: (id: string, body: NamedWrite & { base: number; alias?: string }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/rebase`, { method: 'POST', body: named(body) }),
  addReportGroup: (id: string, body: NamedWrite & { base: number; group: NamedGroup; position?: number }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/groups`, { method: 'POST', body: named(body) }),
  changeReportGroup: (
    id: string,
    groupId: string,
    body: NamedWrite & { base: number; title?: string; description?: string; position?: number },
  ) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/groups/${encodeURIComponent(groupId)}`, { method: 'POST', body: named(body) }),
  removeReportGroup: (id: string, groupId: string, body: NamedWrite & { base: number }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/groups/${encodeURIComponent(groupId)}/delete`, { method: 'POST', body: named(body) }),
  addReportBlock: (id: string, body: NamedWrite & { base: number; group_id: string; block: ReportBlock; position?: number }) =>
    call<ReportWritten<PlacedBlock>>(`${reports}/${id}/blocks`, { method: 'POST', body: named(body) }),
  replaceReportBlock: (id: string, blockId: string, body: NamedWrite & { base: number; block: ReportBlock }) =>
    call<ReportWritten<PlacedBlock>>(`${reports}/${id}/blocks/${encodeURIComponent(blockId)}`, { method: 'POST', body: named(body) }),
  moveReportBlock: (id: string, blockId: string, body: NamedWrite & { base: number; group_id: string; position?: number }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/blocks/${encodeURIComponent(blockId)}/move`, { method: 'POST', body: named(body) }),
  removeReportBlock: (id: string, blockId: string, body: NamedWrite & { base: number }) =>
    call<ReportWritten<ReportDocument>>(`${reports}/${id}/blocks/${encodeURIComponent(blockId)}/delete`, { method: 'POST', body: named(body) }),
  uploadReportImage: async (id: string, blockId: string, file: File, body: { base: number; actor: string | null }): Promise<ReportWritten<ReportDocument>> => {
    const form = new FormData()
    form.set('file', file)
    form.set('base', String(body.base))
    if (body.actor !== null) form.set('actor', body.actor)
    const response = await fetch(withToken(`${reports}/${id}/blocks/${encodeURIComponent(blockId)}/image`), { method: 'POST', body: form })
    const answer: unknown = await response.json()
    if (!response.ok) throw new ApiError(response.status, answer as ErrorEnvelope)
    return answer as ReportWritten<ReportDocument>
  },
  requests: (id: string) => call<Answer<Request[]>>(`${systems}/${id}/requests`),
  postRequest: (id: string, draft: RequestDraft) => call<Request>(`${systems}/${id}/requests`, { method: 'POST', body: JSON.stringify(draft) }),
  packageUrl: (id: string) => withToken(`${systems}/${id}/package.zip`),
  pendingCopy: (pending: string) => call<WaitingCopy>(`${pendingCopies}/${pending}`),
  confirmCopy: (pending: string) => call<CloudCopy>(`${pendingCopies}/${pending}/confirm`, { method: 'POST' }),
  cancelCopy: (pending: string) => call<PendingCopy>(`${pendingCopies}/${pending}/cancel`, { method: 'POST' }),
  tablesUrl: (id: string) => withToken(`${systems}/${id}/tables.zip`),
  eventsUrl: (id: string) => withToken(`${systems}/${id}/events`),
  returnPackage: (id: string, file: File, actor: string | null, atEntry: string) =>
    postForm(`${systems}/${id}/return`, 'package', file, actor, atEntry ? { at_entry: atEntry } : {}),
  returnTables: (id: string, file: File, actor: string | null) => postForm(`${systems}/${id}/tables`, 'tables', file, actor),
  resultZip: async (id: string, kind: 'impact' | 'contributions' | 'inventory', body: object): Promise<ResultFile> => {
    const response = await fetch(withToken(`${systems}/${id}/${kind}.zip`), { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
    if (!response.ok) throw new ApiError(response.status, (await response.json()) as ErrorEnvelope)
    const name = fileNamed(response.headers.get('content-disposition'))
    return { blob: await response.blob(), name }
  },
}
