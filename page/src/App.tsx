import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useEffect } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
import { AccountsScreen } from '@/accounts/AccountsScreen'
import { rememberToken } from '@/api/client'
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
import { paths } from '@/lib/paths'
import { RequestDialog } from '@/requests/RequestDialog'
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
