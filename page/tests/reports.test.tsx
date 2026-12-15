import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { createElement } from 'react'
import { useLocation } from 'react-router-dom'
import { Screens } from '@/App'
import { api, ApiError } from '@/api/client'
import { keys } from '@/api/queries'
import { useHeldStream } from '@/api/stream'
import { paths } from '@/lib/paths'
import { useUi } from '@/store/ui'
import type {
  Answer,
  ListedReport,
  ReportAnswer,
} from '@/api/types'
import { FakeSource } from './fakeSource'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import reportsDeleted from './fixtures/reports_deleted.json'
import server from './fixtures/server.json'
import { renderAt } from './render'
import { unhandledDuring } from './unhandled'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      reports: vi.fn(async (deleted = false) => (deleted ? reportsDeleted : reports)),
      report: vi.fn(async () => report),
      server: vi.fn(async () => server),
      deleteReport: vi.fn(async () => listed.value[0]),
      restoreReport: vi.fn(),
      createReport: vi.fn(),
    },
  }
})

function Place() {
  return <output data-testid="place">{useLocation().pathname}</output>
}

const listed = reports as Answer<ListedReport[]>
const deletedListed = reportsDeleted as Answer<ListedReport[]>
const held = report as unknown as ReportAnswer
const reading = `/reports/${held.value.document.id}`

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reports).mockImplementation(async (deleted = false) => (deleted ? deletedListed : listed))
  vi.mocked(api.report).mockResolvedValue(held)
  vi.mocked(api.deleteReport).mockResolvedValue(listed.value[0])
})

describe('the reports the store holds', () => {
  it('lists each report by the title that opens it, when it was written and what it holds', async () => {
    renderAt('/reports', <Screens />)
    const link = await screen.findByRole('link', { name: held.value.document.title })
    expect(link.getAttribute('href')).toBe(reading)
    expect(screen.getByRole('heading', { name: 'Reports – 1 report' })).toBeInTheDocument()
    const row = within(link.closest('li')!)
    expect(row.getByText('5 blocks in 1 group · written by Carlos')).toBeInTheDocument()
    expect(row.getByText('widget')).toBeInTheDocument()
    expect(row.queryByTitle(/^Sources moved/)).toBeNull()
  })

  it('marks a report whose sources moved past their pin, naming them', async () => {
    vi.mocked(api.reports).mockResolvedValue({ ...listed, value: [{ ...listed.value[0], moved: ['widget', 'frame'] }] })
    renderAt('/reports', <Screens />)
    const row = within((await screen.findByRole('link', { name: held.value.document.title })).closest('li') as HTMLElement)
    expect(row.getByTitle('Sources moved: widget, frame')).toBeInTheDocument()
  })

  it('opens a report it makes at its composer rather than at the reading view', async () => {
    vi.mocked(api.createReport).mockResolvedValue({
      value: { ...held.value.document, id: 'made-up-report', title: 'A second look', sources: [], groups: [] },
      logged: held.value.log[0],
      view_url: null,
      hint: null,
    })
    renderAt('/reports', <><Screens /><Place /></>)
    fireEvent.change(await screen.findByLabelText('Title'), { target: { value: 'A second look' } })
    fireEvent.click(screen.getByRole('button', { name: 'New report' }))
    await waitFor(() => expect(screen.getByTestId('place')).toHaveTextContent(paths.reportEdit('made-up-report')))
  })

  it('shows a refused new report under its button and leaves no rejection unhandled', async () => {
    const refusal = 'EcoSemantic Cloud holds no reports yet; write a report on an engine of your own'
    vi.mocked(api.createReport).mockRejectedValue(new ApiError(501, { error: 'not_supported', message: refusal, details: {} }))
    const unhandled = await unhandledDuring(async () => {
      renderAt('/reports', <><Screens /><Place /></>)
      fireEvent.change(await screen.findByLabelText('Title'), { target: { value: 'A second look' } })
      fireEvent.click(screen.getByRole('button', { name: 'New report' }))
      expect(await screen.findByText(refusal)).toBeInTheDocument()
    })
    expect(unhandled).toEqual([])
    expect(screen.getByTestId('place')).toHaveTextContent('/reports')
  })

  it('says so while no report is held', async () => {
    vi.mocked(api.reports).mockResolvedValue({ ...listed, value: [] })
    renderAt('/reports', <Screens />)
    expect(await screen.findByText(/No report is held yet/)).toBeInTheDocument()
  })

  it('deletes a report at once and offers Undo', async () => {
    vi.mocked(api.deleteReport).mockResolvedValue({ ...listed.value[0], seq: 2 })
    renderAt('/reports', <Screens />)
    fireEvent.click(await screen.findByRole('button', { name: 'Remove the report' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    await waitFor(() => expect(api.deleteReport).toHaveBeenCalledWith(listed.value[0].id, { actor: 'Carlos', base: 1 }))
    expect(await screen.findByText('Removed the report Widget study')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(listed.value[0].id, { actor: 'Carlos', base: 2 }))
  })

  it('lists the deleted reports with Restore and Delete for good', async () => {
    renderAt('/reports', <Screens />)
    const row = within((await screen.findByText('Retired study')).closest('li') as HTMLElement)
    expect(row.getByText(/^deleted .+ by Carlos$/)).toBeInTheDocument()
    fireEvent.click(row.getByRole('button', { name: 'Restore' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(deletedListed.value[0].id, { actor: 'Carlos', base: 2 }))
    fireEvent.click(row.getByRole('button', { name: 'Delete for good' }))
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Delete the report Retired study for good? Its versions go with it.')
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() =>
      expect(api.deleteReport).toHaveBeenCalledWith(deletedListed.value[0].id, { actor: 'Carlos', base: 2, for_good: true }),
    )
    act(() => useUi.setState({ person: null }))
    await waitFor(() => expect(row.getByRole('button', { name: 'Restore' })).toBeDisabled())
    expect(row.getByRole('button', { name: 'Delete for good' })).toBeDisabled()
  })
})

describe('a report event', () => {
  beforeEach(() => {
    FakeSource.instances = []
    vi.stubGlobal('EventSource', FakeSource)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('refetches the reports, and the one it names', async () => {
    const client = new QueryClient()
    const spy = vi.spyOn(client, 'invalidateQueries')
    function Held() {
      useHeldStream()
      return null
    }
    const view = render(createElement(QueryClientProvider, { client }, createElement(Held)))
    const source = FakeSource.instances[0]
    act(() => source.emit('report', { kind: 'report', product_system_id: null, report_id: 'r1' }))
    await act(() => new Promise(requestAnimationFrame))
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.reports })
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.report('r1') })
    view.unmount()
  })

  it('refetches the listing for a report it names none of', async () => {
    const client = new QueryClient()
    const spy = vi.spyOn(client, 'invalidateQueries')
    function Held() {
      useHeldStream()
      return null
    }
    const view = render(createElement(QueryClientProvider, { client }, createElement(Held)))
    act(() => FakeSource.instances[0].emit('report', { kind: 'report', product_system_id: null, report_id: null }))
    await act(() => new Promise(requestAnimationFrame))
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.reports })
    expect(spy).toHaveBeenCalledTimes(1)
    view.unmount()
  })
})

