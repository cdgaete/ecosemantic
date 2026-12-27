import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Screens } from '@/App'
import { api } from '@/api/client'
import type {
  Answer,
  ImpactResult,
  ListedReport,
  ReportDocument,
  ReportLogEntry,
  ReportWritten,
  ReportAnswer,
} from '@/api/types'
import { firstMethodOf } from './method'
import { renderAt } from './render'
import { useUi } from '@/store/ui'
import { usePinResultDialog } from '@/window/useMenus'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import reportsDeleted from './fixtures/reports_deleted.json'
import system from './fixtures/system.json'
import systems from './fixtures/systems.json'
import databases from './fixtures/databases.json'
import validation from './fixtures/validation.json'
import recordedImpact from './fixtures/impact.json'
import calculations from './fixtures/calculations.json'
import server from './fixtures/server.json'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      reports: vi.fn(async (deleted = false) => (deleted ? reportsDeleted : reports)),
      report: vi.fn(),
      holding: vi.fn(),
      systems: vi.fn(async () => systems),
      system: vi.fn(async () => system),
      databases: vi.fn(async () => databases),
      validation: vi.fn(async () => validation),
      impact: vi.fn(),
      calculations: vi.fn(async () => calculations),
      server: vi.fn(async () => server),
      createReport: vi.fn(),
      updateReport: vi.fn(),
      deleteReport: vi.fn(),
      addReportSource: vi.fn(),
      changeReportSource: vi.fn(),
      removeReportSource: vi.fn(),
      rebaseReportSources: vi.fn(),
      addReportGroup: vi.fn(),
      changeReportGroup: vi.fn(),
      removeReportGroup: vi.fn(),
      addReportBlock: vi.fn(),
      replaceReportBlock: vi.fn(),
      moveReportBlock: vi.fn(),
      removeReportBlock: vi.fn(),
      restoreReport: vi.fn(),
    },
  }
})

const held = report as unknown as ReportAnswer
const listed = reports as Answer<ListedReport[]>
const deletedListed = reportsDeleted as Answer<ListedReport[]>
const impact = recordedImpact as unknown as Answer<ImpactResult>
const entry = (seq: number): ReportLogEntry => ({ seq, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'wrote the report' })

function written(document: ReportDocument, seq: number): ReportWritten<ReportDocument> {
  return { value: document, logged: entry(seq), view_url: null, hint: null }
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  usePinResultDialog.setState({ open: false })
  vi.mocked(api.reports).mockImplementation(async (deleted = false) => (deleted ? deletedListed : listed))
  vi.mocked(api.report).mockResolvedValue(held)
  vi.mocked(api.holding).mockResolvedValue({ avoided: [], stages: [], only_avoided: [], avoided_in: [], unstaged: false })
  vi.mocked(api.impact).mockResolvedValue(impact)
  vi.mocked(api.createReport).mockResolvedValue(written({ ...held.value.document, id: 'made-up-report', title: 'A second look', sources: [], groups: [] }, 1))
  vi.mocked(api.addReportSource).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.changeReportSource).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.removeReportSource).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.rebaseReportSources).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.addReportGroup).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.changeReportGroup).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.removeReportGroup).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.moveReportBlock).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.removeReportBlock).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.replaceReportBlock).mockResolvedValue({
    value: { group_id: 'findings', block: { kind: 'source_table', id: 'sources', title: 'The sources', width: 'full' }, check: null },
    logged: entry(2),
    view_url: null,
    hint: null,
  })
  vi.mocked(api.addReportBlock).mockResolvedValue({
    value: {
      group_id: 'findings',
      block: { kind: 'narrative', id: 'b_prose', title: '', width: 'full', body: 'The widget scores {{score:widget:m_bff077f3bd}}.', prompt: '', declared_ranks: [], declared_signs: [], pinned: {}, pinned_hashes: {}, pinned_sources: {} },
      check: {
        rendered: 'The widget scores 2.5 kg CO2-Eq.',
        terms: {},
        missing: [],
        causes: [],
        bare_numbers: [],
        claim_errors: [],
        staleness: 'review',
        moved: [],
        moved_sources: [],
        open_points: ['the prose types 2024'],
      },
    },
    logged: entry(2),
    view_url: null,
    hint: null,
  })
})
describe('pinning the result on screen', () => {
  const page = '/systems/' + system.value.id + '/results/impact?impact_method=' + encodeURIComponent(firstMethodOf(impact.value).impact_method)

  async function open(): Promise<void> {
    renderAt(page, <Screens />)
    await screen.findByText('Impact analysis: ' + firstMethodOf(impact.value).impact_method)
    act(() => usePinResultDialog.getState().show())
    await screen.findByLabelText('Report')
  }

  it('pins a comparison of the source over the result methods into a report and a group it names', async () => {
    vi.mocked(api.addReportSource).mockResolvedValue(written({ ...held.value.document, id: 'made-up-report' }, 3))
    await open()
    const dialog = screen.getByRole('dialog')
    expect(await within(dialog).findByText('Counts every stage, as on screen')).toBeInTheDocument()
    fireEvent.change(within(dialog).getByLabelText('Title of the new report'), { target: { value: 'Pinned widget' } })
    fireEvent.change(within(dialog).getByLabelText('Title of the new group'), { target: { value: 'Results' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Pin' }))
    await waitFor(() => expect(api.createReport).toHaveBeenCalledWith({ actor: 'Carlos', title: 'Pinned widget', description: '' }))
    await waitFor(() => expect(api.addReportGroup).toHaveBeenCalled())
    const [, group] = vi.mocked(api.addReportGroup).mock.calls[0]
    expect(group).toMatchObject({ actor: 'Carlos', base: 1, group: { title: 'Results', description: '', blocks: [] } })
    await waitFor(() =>
      expect(api.addReportSource).toHaveBeenCalledWith('made-up-report', {
        actor: 'Carlos',
        base: 2,
        source: {
          alias: 's_bb309f67',
          label: '',
          product_system_id: impact.value.product_system_id,
          content_hash: impact.value.at_hash,
          variant: null,
          quantity: 1,
          role: null,
          metadata: {},
          reported_separately: { avoided_products: false, stages: [], label: '' },
        },
      }),
    )
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalled())
    const [, block] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(block).toMatchObject({
      actor: 'Carlos',
      base: 3,
      group_id: group.group.id,
      block: { kind: 'comparison_matrix', title: '', aliases: ['s_bb309f67'], method_ids: impact.value.methods.map((method) => method.id) },
    })
    expect(await within(dialog).findByText(/in the report A second look, group Results/)).toBeInTheDocument()
  })

  it('reuses the source and the group the chosen report already holds at that hash', async () => {
    await open()
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Report'), { target: { value: held.value.document.id } })
    fireEvent.change(within(dialog).getByLabelText('Group'), { target: { value: 'findings' } })
    expect(await within(dialog).findByText('Counts every stage, as on screen')).toBeInTheDocument()
    await waitFor(() => expect(within(dialog).getByRole('button', { name: 'Pin' })).toBeEnabled())
    fireEvent.click(within(dialog).getByRole('button', { name: 'Pin' }))
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      group_id: 'findings',
      block: {
        kind: 'comparison_matrix',
        id: expect.stringMatching(/^b_/),
        title: '',
        show_as: 'table',
        width: 'full',
        digits: 3,
        aliases: ['widget'],
        method_ids: impact.value.methods.map((method) => method.id),
        base: null,
        bands: [],
        order: 'given',
      },
    }))
    expect(api.createReport).not.toHaveBeenCalled()
    expect(api.addReportGroup).not.toHaveBeenCalled()
    expect(api.addReportSource).not.toHaveBeenCalled()
  })

  it('names the source the report holds with stages apart before the pin', async () => {
    const summary = structuredClone(listed.value[0])
    summary.sources[0].reported_separately = { avoided_products: false, stages: ['D'], label: '' }
    vi.mocked(api.reports).mockResolvedValue({ ...listed, value: [summary, ...listed.value.slice(1)] })
    const hydrated = structuredClone(held.value)
    hydrated.sources[0].label = 'Widget'
    hydrated.sources[0].stages_out = ['D']
    hydrated.sources[0].avoided_label = 'Avoided products'
    hydrated.sources[0].counted = ['A1-A3']
    hydrated.sources[0].unit = 'kg'
    vi.mocked(api.report).mockResolvedValue({ ...held, value: hydrated })
    await open()
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Report'), { target: { value: summary.id } })
    expect(await within(dialog).findByText('Follows Widget: without D, Avoided products')).toBeInTheDocument()
  })

  it('says a pin counts every stage and the avoided products where the model holds some', async () => {
    vi.mocked(api.holding).mockResolvedValue({ avoided: ['heat'], stages: ['A1-A3'], only_avoided: [], avoided_in: [], unstaged: false })
    await open()
    const dialog = screen.getByRole('dialog')
    expect(await within(dialog).findByText('Counts every stage and its avoided products, as on screen')).toBeInTheDocument()
  })

  it('says the same of a source the report already holds that counts its avoided products', async () => {
    const hydrated = structuredClone(held.value)
    hydrated.sources[0].label = 'Widget'
    hydrated.sources[0].stages_out = []
    hydrated.sources[0].avoided_label = null
    hydrated.sources[0].avoided = ['heat']
    hydrated.sources[0].counted = ['A1-A3']
    vi.mocked(api.report).mockResolvedValue({ ...held, value: hydrated })
    await open()
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Report'), { target: { value: held.value.document.id } })
    expect(await within(dialog).findByText('Counts every stage and its avoided products, as on screen')).toBeInTheDocument()
  })

  it('holds Pin back while the source the report already holds is being read', async () => {
    let finish: (answer: ReportAnswer) => void = () => undefined
    const pending = new Promise<ReportAnswer>((resolve) => {
      finish = resolve
    })
    vi.mocked(api.report).mockReturnValue(pending)
    await open()
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Report'), { target: { value: held.value.document.id } })
    fireEvent.change(within(dialog).getByLabelText('Group'), { target: { value: 'findings' } })
    const pin = within(dialog).getByRole('button', { name: 'Pin' })
    expect(pin).toBeDisabled()
    expect(within(dialog).getByText('Reading the source…')).toBeInTheDocument()
    finish(held)
    await waitFor(() => expect(pin).toBeEnabled())
    expect(await within(dialog).findByText('Counts every stage, as on screen')).toBeInTheDocument()
  })

  it('says a result that names no hash offers nothing to pin', async () => {
    vi.mocked(api.impact).mockResolvedValue({ ...impact, value: { ...impact.value, at_hash: null } })
    renderAt(page, <Screens />)
    await screen.findByText('Impact analysis: ' + firstMethodOf(impact.value).impact_method)
    act(() => usePinResultDialog.getState().show())
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText(/names no hash or no method to pin/)).toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Pin' })).toBeNull()
  })
})
