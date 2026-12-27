import { hashKey, keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type NamedWrite } from './client'
import type { Brand, ContributionArguments, Credential, CredentialKind, ImpactArguments, InstallDraft, InventoryArguments, RequestDraft, StartRunArguments, VocabularyKind } from './types'
import { clearUndoOffer } from './undoOffers'

export const keys = {
  databases: ['databases'] as const,
  vocabulary: (database: string, kind: VocabularyKind) => ['vocabulary', database, kind] as const,
  systems: ['systems'] as const,
  home: ['systems', 'home'] as const,
  system: (id: string) => ['system', id] as const,
  log: (id: string) => ['log', id] as const,
  parameters: (id: string, hash: string | null, variant: string | null) => ['parameters', id, hash, variant] as const,
  validation: (id: string) => ['validation', id] as const,
  anchors: (id: string) => ['anchors', id] as const,
  layouts: (id: string) => ['layout', id] as const,
  layout: (id: string, variant: string | null, expanded: string[] = []) => ['layout', id, variant, expanded] as const,
  agents: ['agents'] as const,
  calls: (id: string, after: string | null) => ['calls', id, after] as const,
  trail: (id: string, seq: number) => ['trail', id, seq] as const,
  openTrail: (agent: string) => ['open-trail', agent] as const,
  requests: (id: string) => ['requests', id] as const,
  version: (id: string, hash: string) => ['version', id, hash] as const,
  holding: (id: string, hash: string) => ['holding', id, hash] as const,
  background: (database: string, ref: string) => ['background', database, ref] as const,
  flow: (database: string, id: string) => ['flow', database, id] as const,
  flows: (database: string, ids: string[]) => ['flows', database, [...ids].sort()] as const,
  search: (database: string, kind: string, params: Record<string, string | number | undefined>) => ['search', database, kind, params] as const,
  summary: (database: string) => ['summary', database] as const,
  schemes: (database: string) => ['schemes', database] as const,
  tree: (database: string, scheme: string) => ['tree', database, scheme] as const,
  underNode: (database: string, scheme: string, params: Record<string, string | number | undefined>) => ['under-node', database, scheme, params] as const,
  compartments: (database: string) => ['compartments', database] as const,
  flowsIn: (database: string, compartment: string, params: Record<string, string | number | undefined>) => ['flows-in', database, compartment, params] as const,
  methodTree: (database: string) => ['method-tree', database] as const,
  factors: (database: string, id: string, params: Record<string, string | number | undefined>) => ['factors', database, id, params] as const,
  impacts: (id: string) => ['impact', id] as const,
  impact: (id: string, hash: string, body: ImpactArguments) => ['impact', id, hash, body] as const,
  calculations: (id: string) => ['calculations', id] as const,
  contributions: (id: string, hash: string, body: ContributionArguments) => ['contributions', id, hash, body] as const,
  inventory: (id: string, hash: string, body: InventoryArguments) => ['inventory', id, hash, body] as const,
  runs: (id: string) => ['runs', id] as const,
  run: (runId: string) => ['run', runId] as const,
  sources: ['sources'] as const,
  installs: ['installs'] as const,
  credentials: ['credentials'] as const,
  accountEntry: ['account-entry'] as const,
  server: ['server'] as const,
  brand: ['brand'] as const,
  monteCarlo: ['monte-carlo'] as const,
  reports: ['reports'] as const,
  deletedReports: ['reports', 'deleted'] as const,
  report: (id: string) => ['report', id] as const,
  reportVersion: (id: string, seq: number) => ['report-version', id, seq] as const,
  reportTemplates: ['report-templates'] as const,
  retiredReportTemplates: ['report-templates', 'retired'] as const,
  reportLooks: ['report-looks'] as const,
  reportTemplate: (id: string) => ['report-template', id] as const,
  copy: (pending: string) => ['copy', pending] as const,
}

export const forever = { staleTime: Infinity, gcTime: 30 * 60 * 1000 }

export const useDatabases = () => useQuery({ queryKey: keys.databases, queryFn: api.databases, ...forever })
export const useVocabulary = (database: string, kind: VocabularyKind, enabled = true) =>
  useQuery({ queryKey: keys.vocabulary(database, kind), queryFn: () => api.vocabulary(database, kind), enabled, ...forever })
export const useCompartments = (database: string, enabled = true) =>
  useQuery({
    queryKey: keys.vocabulary(database, 'compartments'),
    queryFn: () => api.vocabulary(database, 'compartments'),
    select: (answer) => answer.value.filter((term) => !term.value.includes('/')),
    enabled,
    ...forever,
  })
export const useSystems = () => useQuery({ queryKey: keys.systems, queryFn: ({ signal }) => api.systems(signal), ...forever })
export const useHome = () => useQuery({ queryKey: keys.home, queryFn: ({ signal }) => api.home(signal), ...forever })
export const useSystem = (id: string, enabled = true) => useQuery({ queryKey: keys.system(id), queryFn: ({ signal }) => api.system(id, signal), enabled, ...forever })
export const useSystemAs = (id: string, variant: string | null) =>
  useQuery({ queryKey: [...keys.system(id), 'variant', variant] as const, queryFn: () => api.systemAs(id, variant!), enabled: variant !== null, ...forever })
export const useLog = (id: string, enabled = true) => useQuery({ queryKey: keys.log(id), queryFn: ({ signal }) => api.log(id, signal), enabled, ...forever })
export const useParameters = (id: string, hash: string | null, variant: string | null) =>
  useQuery({ queryKey: keys.parameters(id, hash, variant), queryFn: () => api.parameters(id, hash ?? undefined, variant ?? undefined), ...forever })
export const useValidation = (id: string, enabled = true) => useQuery({ queryKey: keys.validation(id), queryFn: ({ signal }) => api.validation(id, undefined, signal), enabled, ...forever })
export const useAnchors = (id: string, enabled = true) => useQuery({ queryKey: keys.anchors(id), queryFn: ({ signal }) => api.anchors(id, signal), enabled, ...forever })
export const useAgents = () => useQuery({ queryKey: keys.agents, queryFn: ({ signal }) => api.agents(signal), ...forever })
export const useCalls = (id: string, after: string | null, enabled = true) =>
  useQuery({ queryKey: keys.calls(id, after), queryFn: () => api.activity({ product_system_id: id, after: after ?? undefined }), enabled, ...forever })
export const useTrail = (id: string, seq: number, enabled = true) => useQuery({ queryKey: keys.trail(id, seq), queryFn: () => api.trail(id, seq), enabled, ...forever })
export function openTrailQuery(agent: string, systemId: string) {
  return { queryKey: [...keys.openTrail(agent), systemId], queryFn: ({ signal }: { signal: AbortSignal }) => api.openTrail(agent, systemId, signal), ...forever }
}
export const useOpenTrail = (agent: string, systemId: string) => useQuery(openTrailQuery(agent, systemId))
export const useRerun = () => useMutation({ mutationFn: (callId: string) => api.rerun(callId) })
export const useRequests = (id: string) => useQuery({ queryKey: keys.requests(id), queryFn: () => api.requests(id), ...forever })
export const useVersion = (id: string, hash: string, enabled = true) =>
  useQuery({ queryKey: keys.version(id, hash), queryFn: () => api.version(id, hash), enabled, ...forever })
export const useHolding = (id: string, hash: string, enabled = true) =>
  useQuery({ queryKey: keys.holding(id, hash), queryFn: () => api.holding(id, hash), enabled, ...forever })
export const useBackgroundProcess = (database: string, ref: string, enabled = true) =>
  useQuery({ queryKey: keys.background(database, ref), queryFn: () => api.backgroundProcess(database, ref), enabled, ...forever })
export const useElementaryFlow = (database: string, id: string, enabled = true) =>
  useQuery({ queryKey: keys.flow(database, id), queryFn: () => api.elementaryFlow(database, id), enabled, ...forever })
export const useSearchProcesses = (database: string, params: { query: string; location?: string; unit?: string; limit?: number; cursor?: string }) =>
  useQuery({ queryKey: keys.search(database, 'processes', params), queryFn: () => api.searchProcesses(database, params), enabled: params.query.length > 0, ...forever })
export const useSearchElementaryFlows = (database: string, params: { query: string; compartment?: string; limit?: number; cursor?: string }) =>
  useQuery({ queryKey: keys.search(database, 'elementary-flows', params), queryFn: () => api.searchElementaryFlows(database, params), enabled: params.query.length > 0, ...forever })
export const useSearchMethods = (database: string, params: { query: string; limit?: number; cursor?: string }) =>
  useQuery({ queryKey: keys.search(database, 'methods', params), queryFn: () => api.searchMethods(database, params), enabled: params.query.length > 0, ...forever })
export const useSummary = (database: string) =>
  useQuery({ queryKey: keys.summary(database), queryFn: () => api.summary(database), ...forever })
export const useSchemes = (database: string) =>
  useQuery({ queryKey: keys.schemes(database), queryFn: () => api.schemes(database), ...forever })
export const useTree = (database: string, scheme: string | null) =>
  useQuery({ queryKey: keys.tree(database, scheme ?? ''), queryFn: () => api.tree(database, scheme!), enabled: Boolean(scheme), ...forever })
export const useUnderNode = (database: string, scheme: string | null, params: { node: string; query?: string; limit?: number; cursor?: string; item?: string }) =>
  useQuery({
    queryKey: keys.underNode(database, scheme ?? '', params),
    queryFn: () => api.underNode(database, scheme!, params),
    enabled: Boolean(scheme) && params.node.length > 0,
    placeholderData: keepPreviousData,
    ...forever,
  })
export const useCompartmentList = (database: string) =>
  useQuery({ queryKey: keys.compartments(database), queryFn: () => api.compartments(database), ...forever })
export const useFlowsIn = (database: string, compartment: string | null, params: { sub_compartment?: string; query?: string; limit?: number; cursor?: string; item?: string }) =>
  useQuery({
    queryKey: keys.flowsIn(database, compartment ?? '', params),
    queryFn: () => api.flowsIn(database, compartment!, params),
    enabled: Boolean(compartment),
    placeholderData: keepPreviousData,
    ...forever,
  })
export const useMethodTree = (database: string) =>
  useQuery({ queryKey: keys.methodTree(database), queryFn: () => api.methodTree(database), ...forever })
export const useFactors = (database: string, id: string | null, params: { query?: string; limit?: number; cursor?: string }) =>
  useQuery({
    queryKey: keys.factors(database, id ?? '', params),
    queryFn: () => api.factors(database, id!, params),
    enabled: Boolean(id),
    ...forever,
  })
export const useImpact = (id: string, hash: string, body: ImpactArguments, enabled = true, started: () => boolean = () => false) =>
  useQuery({ queryKey: keys.impact(id, hash, body), queryFn: () => api.impact(id, body, started()), enabled, ...forever })
export const useCalculations = (id: string, enabled = true) => useQuery({ queryKey: keys.calculations(id), queryFn: () => api.calculations(id), enabled, ...forever })
export const useContributions = (id: string, hash: string, body: ContributionArguments, enabled = true) =>
  useQuery({ queryKey: keys.contributions(id, hash, body), queryFn: () => api.contributions(id, body), enabled, ...forever })
export const useInventory = (id: string, hash: string, body: InventoryArguments, enabled = true) =>
  useQuery({ queryKey: keys.inventory(id, hash, body), queryFn: () => api.inventory(id, body), enabled, ...forever })
export const useRuns = (id: string, enabled = true) =>
  useQuery({
    queryKey: keys.runs(id),
    queryFn: () => api.runs(id),
    enabled,
    refetchInterval: (query) => ((query.state.data?.value ?? []).some((run) => run.open) ? 1000 : false),
    ...forever,
  })
export const useRun = (runId: string) =>
  useQuery({
    queryKey: keys.run(runId),
    queryFn: () => api.run(runId),
    refetchInterval: (query) => (query.state.data?.value.open ? 1000 : false),
    ...forever,
  })
export const useSources = () =>
  useQuery({ queryKey: keys.sources, queryFn: api.sources, ...forever, refetchOnWindowFocus: 'always' })
export const useInstalls = () => useQuery({ queryKey: keys.installs, queryFn: api.installs, ...forever })
export const useCredentials = (enabled = true) =>
  useQuery({ queryKey: keys.credentials, queryFn: api.credentials, enabled, ...forever, refetchOnWindowFocus: 'always' })
export const useAccountEntry = () =>
  useQuery({ queryKey: keys.accountEntry, queryFn: api.accountEntry, ...forever, refetchOnWindowFocus: 'always' })
export const useServer = () => useQuery({ queryKey: keys.server, queryFn: api.server, ...forever })
export const useBrand = () => useQuery({ queryKey: keys.brand, queryFn: api.brand, ...forever })

/** The writes of the brand, each re-reading the brand the page draws. */
export function useBrandWrite() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (send: () => Promise<Brand>) => send(),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.brand }),
  })
}
export const useReports = () => useQuery({ queryKey: keys.reports, queryFn: () => api.reports(), ...forever })
export const useReportLooks = () => useQuery({ queryKey: keys.reportLooks, queryFn: api.reportLooks, ...forever })
export const useDeletedReports = () => useQuery({ queryKey: keys.deletedReports, queryFn: () => api.reports(true), ...forever })
export const useReport = (id: string, enabled = true) =>
  useQuery({ queryKey: keys.report(id), queryFn: () => api.report(id), enabled, ...forever })
export const useReportVersion = (id: string, seq: number) =>
  useQuery({ queryKey: keys.reportVersion(id, seq), queryFn: () => api.report(id, seq), ...forever })
export const useReportTemplates = (retired = false) =>
  useQuery({
    queryKey: retired ? keys.retiredReportTemplates : keys.reportTemplates,
    queryFn: () => api.reportTemplates(retired),
    refetchOnMount: 'always',
    ...forever,
  })
export const useReportTemplate = (id: string, revision?: number, enabled = true) =>
  useQuery({
    queryKey: revision === undefined ? keys.reportTemplate(id) : ([...keys.reportTemplate(id), revision] as const),
    queryFn: () => api.reportTemplate(id, revision),
    enabled,
    refetchOnMount: 'always',
    ...forever,
  })
export const usePendingCopy = (pending: string) => useQuery({ queryKey: keys.copy(pending), queryFn: () => api.pendingCopy(pending) })

/** Reads the template listing again, and one template where its id is named. */
export function rereadTemplates(client: QueryClient, id: string | null): void {
  void client.invalidateQueries({ queryKey: keys.reportTemplates })
  if (id !== null) void client.invalidateQueries({ queryKey: keys.reportTemplate(id) })
}

export function useCreateReportTemplate() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: Parameters<typeof api.createReportTemplate>[0]) => api.createReportTemplate(body),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.reportTemplates }),
  })
}

/** The writes of one report template, each re-reading the listing and the template after it. */
export function useReportTemplateWrite<T = unknown>(id: string | null = null) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (send: () => Promise<T>) => send(),
    onSuccess: () => rereadTemplates(client, id),
    onError: () => rereadTemplates(client, id),
  })
}

/** The confirmation that sends a pending copy's package, re-reading the systems and the home table
 * the log entry it appends changes. */
export function useConfirmCopy(pending: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.confirmCopy(pending),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.systems })
      void client.invalidateQueries({ queryKey: keys.home })
    },
  })
}

/** The cancel that forgets a pending copy, posting nothing to the cloud. */
export function useCancelCopy(pending: string) {
  return useMutation({ mutationFn: () => api.cancelCopy(pending) })
}

export function useCreateReport() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { actor: string | null; title: string; description: string; template?: string }) => api.createReport(body),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.reports }),
  })
}

/**
 * Reads a report and the listing again, whether the write landed or was refused, so a
 * write made against a report another writer moved on shows the conflict beside the report as it
 * stands now.
 */
export function rereadReport(client: QueryClient, id: string | null): void {
  if (id !== null) {
    void client.invalidateQueries({ queryKey: keys.report(id) })
  }
  void client.invalidateQueries({ queryKey: keys.reports })
}

/** The id of the toast that offers to undo a remove of one report. */
export function undoToastId(reportId: string): string {
  return 'undo-report-' + reportId
}

/** Takes away the *Undo* a remove offered for a report, once a later write on it lands. */
export function withdrawUndo(reportId: string): void {
  const offer = clearUndoOffer(reportId)
  if (offer !== null) toast.dismiss(offer.toastId)
}

/** The writes of one report, each re-reading the report and the listing after it. */
export function useReportWrite<T = unknown>(id: string | null) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (send: () => Promise<T>) => send(),
    onSuccess: () => {
      if (id !== null) withdrawUndo(id)
      rereadReport(client, id)
    },
    onError: () => rereadReport(client, id),
  })
}

/** The restore of one report's version, which writes the version as the next one and re-reads it. */
export function useRestoreReport() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: NamedWrite & { base: number; seq?: number } }) => api.restoreReport(id, body),
    onSuccess: (_written, { id }) => {
      withdrawUndo(id)
      rereadReport(client, id)
    },
    onError: (_error, { id }) => rereadReport(client, id),
  })
}

function sameDrawing(previous: { queryKey: readonly unknown[] } | undefined, id: string, variant: string | null): boolean {
  const [kind, held, heldVariant] = previous?.queryKey ?? []
  return kind === 'layout' && held === id && heldVariant === variant
}

export const useLayout = (id: string, variant: string | null, expanded: string[], enabled = true) =>
  useQuery({
    queryKey: keys.layout(id, variant, expanded),
    queryFn: ({ signal }) => api.layout(id, variant, expanded, signal),
    placeholderData: (previous, previousQuery) => (sameDrawing(previousQuery, id, variant) ? previous : undefined),
    enabled,
    ...forever,
  })

export const useMonteCarloDefaults = () => useQuery({ queryKey: keys.monteCarlo, queryFn: api.monteCarlo, ...forever })

export function usePlaceCards(id: string, variant: string | null, expanded: string[]) {
  const client = useQueryClient()
  const written = keys.layout(id, variant, expanded)
  return useMutation({
    mutationFn: (placements: { code: string; x: number; y: number }[]) => api.placeCards(id, placements, variant, expanded),
    onSuccess: (answer) => {
      client.setQueryData(written, answer)
      void client.invalidateQueries({ queryKey: keys.layouts(id), predicate: (query) => hashKey(query.queryKey) !== hashKey(written) })
    },
    onError: () => void client.invalidateQueries({ queryKey: written }),
  })
}

export function useReleaseCards(id: string, variant: string | null, expanded: string[]) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.releaseCards(id, variant, expanded),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.layouts(id) }),
  })
}

export function usePostRequest(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (draft: RequestDraft) => api.postRequest(id, draft),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.requests(id) })
      void client.invalidateQueries({ queryKey: keys.system(id) })
    },
  })
}

export function useReturnPackage(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ file, actor, atEntry }: { file: File; actor: string | null; atEntry: string }) => api.returnPackage(id, file, actor, atEntry),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.system(id) })
      void client.invalidateQueries({ queryKey: keys.log(id) })
    },
  })
}

export function useReturnTables(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ file, actor }: { file: File; actor: string | null }) => api.returnTables(id, file, actor),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.system(id) })
      void client.invalidateQueries({ queryKey: keys.log(id) })
      void client.invalidateQueries({ queryKey: keys.parameters(id, null, null) })
    },
  })
}

export function useCancelRun(runId: string, systemId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.cancelRun(runId),
    onSuccess: (answer) => {
      client.setQueryData(keys.run(runId), answer)
      void client.invalidateQueries({ queryKey: keys.runs(systemId) })
    },
  })
}

export function useStartRun(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: StartRunArguments) => api.startRun(id, body),
    onSuccess: (answer) => {
      client.setQueryData(keys.run(answer.value.id), answer)
      void client.invalidateQueries({ queryKey: keys.runs(id) })
    },
  })
}

export function usePostInstall() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (draft: Omit<InstallDraft, 'actor'>) => api.postInstall(draft),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.installs }),
  })
}

export function useUploadDatabase() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (form: FormData) => api.uploadDatabase(form),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.installs }),
  })
}

export function useCancelInstall() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.cancelInstall(id),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.installs }),
  })
}

export function usePutCredential() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ kind, account }: { kind: CredentialKind; account: Credential }) => api.putCredential(kind, account),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.credentials })
      void client.invalidateQueries({ queryKey: keys.sources })
    },
  })
}

export function useDeleteCredential() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (kind: CredentialKind) => api.deleteCredential(kind),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.credentials })
      void client.invalidateQueries({ queryKey: keys.sources })
    },
  })
}
