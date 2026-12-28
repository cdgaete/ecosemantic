import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { BrowserRouter, Route, Routes, useLocation, useNavigate, useNavigationType } from 'react-router-dom'
import { AccountsScreen } from '@/accounts/AccountsScreen'
import { rememberToken, withToken, withoutToken } from '@/api/client'
import { useHeldStream } from '@/api/stream'
import { DatabasesEditor } from '@/editors/databases/DatabasesEditor'
import { BrandPage } from '@/editors/brand/BrandPage'
import { CopyScreen } from '@/editors/copies/CopyScreen'
import { DatasetPeek } from '@/editors/explorer/DatasetPeek'
import { ExplorerEditor } from '@/editors/explorer/ExplorerEditor'
import { NoEditor } from '@/editors/NoEditor'
import { ProcessEditor } from '@/editors/process/ProcessEditor'
import { ReportHistory } from '@/editors/reports/ReportHistory'
import { ReportEditor } from '@/editors/reports/ReportEditor'
import { ReportReading } from '@/editors/reports/ReportReading'
import { ReportVersion } from '@/editors/reports/ReportVersion'
import { ReportsList } from '@/editors/reports/ReportsList'
import { TemplatePage } from '@/editors/templates/TemplatePage'
import { TemplatesPage } from '@/editors/templates/TemplatesPage'
import { ResultsEditor } from '@/editors/results/ResultsEditor'
import { SimulationEditor } from '@/editors/simulation/SimulationEditor'
import { SystemEditor, VersionEditor } from '@/editors/system/SystemEditor'
import { Welcome } from '@/editors/Welcome'
import { goOf, hosted, type PageAt, type PageTheme } from '@/lib/hosted'
import { paths } from '@/lib/paths'
import { RequestDialog } from '@/requests/RequestDialog'
import { useUi } from '@/store/ui'
import { Toaster } from 'sonner'
import { Window } from '@/window/Window'
import { TooltipProvider } from '@/components/ui/tooltip'
import { Guard, PageGuard } from '@/window/Guard'

const client = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } })

function TokenKeeper() {
  const location = useLocation()
  useEffect(() => {
    rememberToken(location.search)
  }, [location.search])
  return null
}

/** Tells the host frame the address, system and theme the page shows, and follows the paths its host names. */
function HostLink() {
  const location = useLocation()
  const navigate = useNavigate()
  const navigationType = useNavigationType()
  const system = useUi((s) => s.canvasSystemId)
  const shownTheme = useUi((s) => s.shownTheme)
  const told = useRef<{ path: string; system: string | null; state: unknown } | null>(null)
  const path = withoutToken(`${location.pathname}${location.search}${location.hash}`)
  const state = location.state ?? null
  useEffect(() => {
    const current = useUi.getState().canvasSystemId
    const last = told.current
    if (last !== null && last.path === path && last.system === current && last.state === state) return
    const entry: PageAt['entry'] = last !== null && navigationType === 'PUSH' && (last.path !== path || last.state !== state) ? 'new' : 'same'
    told.current = { path, system: current, state }
    const message: PageAt = { source: 'ecosemantic-page', kind: 'at', path, system: current, title: document.title, state, entry }
    window.parent.postMessage(message, window.location.origin)
  }, [path, system, state, navigationType])
  useEffect(() => {
    const message: PageTheme = { source: 'ecosemantic-page', kind: 'theme', theme: shownTheme }
    window.parent.postMessage(message, window.location.origin)
  }, [shownTheme])
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const next = goOf(event, window)
      if (next !== null) navigate(withToken(next.path), { replace: next.entry === 'same', state: next.state })
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [navigate])
  return null
}

export function Screens() {
  const { pathname } = useLocation()
  return (
    <TooltipProvider>
      <TokenKeeper />
      <Routes>
        <Route path={paths.accounts()} element={<AccountsScreen />} />
        <Route element={<Window />}>
          <Route index element={<Welcome />} />
          <Route path="systems/:id/versions/:hash/*" element={<VersionEditor />} />
          <Route path="systems/:id/processes/:code/*" element={<ProcessEditor />} />
          <Route path="systems/:id/results/*" element={<ResultsEditor />} />
          <Route path="systems/:id/datasets/:database/*" element={<DatasetPeek />} />
          <Route path="databases" element={<DatabasesEditor />} />
          <Route path="databases/:name/*" element={<ExplorerEditor />} />
          <Route path="brand" element={<BrandPage />} />
          <Route path="templates" element={<TemplatesPage />} />
          <Route path="templates/:id" element={<TemplatePage />} />
          <Route path="copies/:pending" element={<CopyScreen />} />
          <Route path="reports" element={<ReportsList />} />
          <Route path="reports/:id/history" element={<ReportHistory />} />
          <Route path="reports/:id/versions/:seq" element={<ReportVersion />} />
          <Route path="reports/:id/edit" element={<ReportEditor />} />
          <Route path="reports/:id" element={<ReportReading />} />
          <Route path="systems/:id/simulations/:runId" element={<SimulationEditor />} />
          <Route path="systems/:id/*" element={<SystemEditor />} />
          <Route path="*" element={<NoEditor />} />
        </Route>
      </Routes>
      {hosted(window) ? <HostLink /> : null}
      <Guard part="The dialog" path={pathname}>
        <RequestDialog />
      </Guard>
      <Toaster />
    </TooltipProvider>
  )
}

function HeldStream() {
  useHeldStream()
  return null
}

export function App({ router = true }: { router?: boolean }) {
  const screens = <Screens />
  return (
    <PageGuard>
      <QueryClientProvider client={client}>
        {router ? <BrowserRouter>{screens}</BrowserRouter> : screens}
        <HeldStream />
      </QueryClientProvider>
    </PageGuard>
  )
}
