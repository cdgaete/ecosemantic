import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Screens } from '@/App'
import { ApiError, api } from '@/api/client'
import { useHeldStream } from '@/api/stream'
import { useUi } from '@/store/ui'
import type { Answer, HydratedBlock, HydratedSection, HydratedTable, ListedReport, ReportAnswer, ReportBlock, SectionItem } from '@/api/types'
import { FakeSource } from './fakeSource'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import reportsDeleted from './fixtures/reports_deleted.json'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      reports: vi.fn(),
      report: vi.fn(),
      restoreReport: vi.fn(),
      deleteReport: vi.fn(),
      server: vi.fn(async () => server),
    },
  }
})

const held = report as unknown as ReportAnswer
const listed = reports as Answer<ListedReport[]>
const deletedListed = reportsDeleted as Answer<ListedReport[]>
const address = '/reports/' + held.value.document.id

function blockNamed(id: string): HTMLElement {
  const found = document.querySelector('[data-block="' + id + '"]')
  if (found === null) throw new Error('the page drew no block ' + id)
  return found as HTMLElement
}

const INDICATORS = ['Climate change', 'Ozone depletion', 'Ionising radiation', 'Photochemical ozone', 'Particulate matter', 'Acidification', 'Eutrophication', 'Water use']
const SOURCE_LABELS = ['Electromovilidad', '(market-based)', 'Hidrógeno verde', 'Diésel', 'Gas natural', 'Carbón', 'Fotovoltaica', 'Eólica']

function comparison(sources: number, indicators: number): HydratedTable {
  const columns = INDICATORS.slice(0, indicators).map((short_label, at) => ({ key: 'm' + at, label: 'ef v3.1 > ' + short_label, short_label, unit: 'kg CO2-Eq' }))
  const rows = SOURCE_LABELS.slice(0, sources).map((label, at) => ({
    key: 's' + at,
    label,
    cells: INDICATORS.slice(0, indicators).map((_, at2) => at + at2 / 10),
    printed: INDICATORS.slice(0, indicators).map((_, at2) => at + '.' + at2),
    terms: INDICATORS.slice(0, indicators).map((_, at2) => 'score:s' + at + ':m' + at2),
  }))
  return { form: 'table', kind: 'comparison_matrix', id: 'cases', title: 'Cases', state: 'ok', reason: null, method_id: null, total: null, columns, rows, missing: [] }
}

function drawsComparison(block: HydratedBlock) {
  const item: SectionItem = { id: 'cases', number: '2.1', label: 'table', caption: block.title, footnote: null, chart: null, table: true, width: 'full' }
  vi.mocked(api.report).mockResolvedValue({
    ...held,
    value: {
      ...held.value,
      blocks: { ...held.value.blocks, cases: block },
      sections: [{ id: 'cases', number: '2', title: 'Cases', description: '', items: [item] }],
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reports).mockImplementation(async (deleted = false) => (deleted ? deletedListed : listed))
  vi.mocked(api.report).mockResolvedValue(held)
})

describe('reading a report', () => {
  it('opens the report as a document with its contents and status', async () => {
    renderAt(address, <Screens />)
    expect(await screen.findByRole('heading', { level: 1, name: held.value.document.title })).toBeInTheDocument()
    expect(screen.getByText(/fixture · gwp · 1 source/)).toBeInTheDocument()
    expect(screen.getByText(/last written by Carlos/)).toBeInTheDocument()
    expect(screen.getByText(held.value.document.description)).toBeInTheDocument()
    const rail = screen.getByRole('navigation', { name: 'Contents' })
    expect(within(rail).getByRole('link', { name: '1 Findings' })).toHaveAttribute('href', address + '#section-findings')
    const source = held.value.sources[0]
    expect(within(rail).getByText(source.label + ' · ' + source.short_hash)).toBeInTheDocument()
    expect(screen.getByText('passes')).toBeInTheDocument()
    expect(screen.getByText('1 of 1 sources at their current version')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add the source' })).toBeNull()
  })

  it('says when a report names a look the server holds not', async () => {
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        look: { name: 'sepia', held: false, looks: ['declaration', 'plain', 'technical'] },
      },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByText('look sepia is not held')).toBeInTheDocument()
    expect(screen.queryByText('look plain is not held')).toBeNull()
  })

  it('numbers and captions each figure and table, and prints the server cells', async () => {
    renderAt(address, <Screens />)
    await screen.findByText('Figure 1.3')
    const figure = blockNamed('processes')
    expect(within(figure).getByText('Climate change of widget, by process')).toBeInTheDocument()
    expect(within(figure).getByRole('img', { name: 'electricity production [GLO]: 3.20' })).toBeInTheDocument()
    expect(within(figure).getByText('3.20')).toBeInTheDocument()
    expect(within(figure).getByText('77.0%')).toBeInTheDocument()
    expect(within(figure).getByText('Total 4.16 kg CO2-Eq · gwp > climate change > GWP100 · fixture')).toBeInTheDocument()
    expect(screen.getByText('Table 1.1')).toBeInTheDocument()
    expect(screen.getByText('Table 1.2')).toBeInTheDocument()
    const scores = blockNamed('scores')
    expect(within(scores).getByText('Scores of each source')).toBeInTheDocument()
    const header = within(scores).getByRole('columnheader', { name: /Climate change/ })
    expect(header).toHaveAttribute('title', 'gwp > climate change > GWP100')
    expect(within(header).getByText('kg CO2-Eq')).toBeInTheDocument()
    expect(within(scores).getByRole('cell', { name: '4.16' })).toBeInTheDocument()
    expect(within(scores).queryAllByRole('img')).toHaveLength(0)
    const sources = blockNamed('sources')
    expect(within(sources).getByText('Sources')).toBeInTheDocument()
    expect(within(sources).getByRole('cell', { name: held.value.sources[0].short_hash })).toBeInTheDocument()
    expect(within(sources).getByRole('cell', { name: 'widget' })).not.toHaveClass('whitespace-nowrap')
    expect(within(sources).getByRole('cell', { name: '1.00' })).toHaveClass('whitespace-nowrap')
  })

  it('shows where a cited figure came from', async () => {
    renderAt(address, <Screens />)
    const mark = await screen.findByText('97.6%')
    fireEvent.focus(mark)
    expect(await screen.findByText(/^sum of share of electricity production \[GLO\] 77.0% and share of steel production/)).toBeInTheDocument()
    expect(await screen.findAllByText('block Climate change of widget, by process')).toHaveLength(2)
    expect(screen.getAllByText('source widget at ' + held.value.sources[0].short_hash)).toHaveLength(2)
  })

  it('draws the reason of a block that answers nothing, and no table', async () => {
    const block: HydratedBlock = {
      form: 'table',
      kind: 'sensitivity',
      id: 'study',
      title: 'Study',
      state: 'not_available',
      reason: 'the run it reads is not stored',
      method_id: null,
      total: null,
      columns: [],
      rows: [],
      missing: [],
    }
    const item: SectionItem = {
      id: 'study',
      number: null,
      label: null,
      caption: 'Monte Carlo spread of widget',
      footnote: null,
      chart: null,
      table: false,
      width: 'full',
    }
    const section: HydratedSection = { id: 'cases', number: '2', title: 'Cases', description: '', items: [item] }
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: { ...held.value, blocks: { ...held.value.blocks, study: block }, sections: [section] },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByText('the run it reads is not stored')).toBeInTheDocument()
    const drawn = blockNamed('study')
    expect(within(drawn).queryByRole('table')).toBeNull()
    expect(within(drawn).queryByText(/^(Table|Figure) /)).toBeNull()
  })

  it('goes to the edit view, History and the exports', async () => {
    renderAt(address, <Screens />)
    expect(await screen.findByRole('link', { name: 'Edit' })).toHaveAttribute('href', address + '/edit')
    expect(screen.getByRole('link', { name: 'History' })).toHaveAttribute('href', address + '/history')
    expect(screen.getByRole('link', { name: 'Reports ›' })).toHaveAttribute('href', '/reports')
    fireEvent.keyDown(screen.getByRole('button', { name: 'Export' }), { key: 'Enter' })
    const exported = await screen.findByRole('menuitem', { name: 'PDF' })
    expect(exported).toHaveAttribute('href', '/api/reports/' + held.value.document.id + '/export?format=pdf')
    expect(screen.getByRole('menuitem', { name: 'Excel' })).toHaveAttribute('href', '/api/reports/' + held.value.document.id + '/export?format=xlsx')
    expect(screen.getByRole('menuitem', { name: 'JSON' })).toHaveAttribute('href', '/api/reports/' + held.value.document.id + '/export?format=json')
    expect(screen.queryByRole('menuitem', { name: 'HTML' })).toBeNull()
    expect(screen.queryByRole('menuitem', { name: 'View report' })).toBeNull()
  })

  it('stands two half-width items to a row from 64rem, and gives a table of seven columns the whole width', async () => {
    const half: ReportBlock = { kind: 'source_table', id: 'half', title: 'Half', width: 'half' }
    const full: ReportBlock = { kind: 'source_table', id: 'full', title: 'Full', width: 'half' }
    const items: SectionItem[] = [
      { id: 'half', number: '1.1', label: 'table', caption: 'Half', footnote: null, chart: null, table: true, width: 'half' },
      { id: 'full', number: '1.2', label: 'table', caption: 'Full', footnote: null, chart: null, table: true, width: 'half' },
    ]
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        document: { ...held.value.document, groups: [{ id: 'findings', title: 'Findings', description: '', blocks: [half, full] }] },
        blocks: { half: { ...held.value.blocks.scores, id: 'half' }, full: { ...held.value.blocks.sources, id: 'full' } },
        sections: [{ id: 'findings', number: '1', title: 'Findings', description: '', items }],
      },
    })
    renderAt(address, <Screens />)
    await screen.findByText('Table 1.1')
    expect(blockNamed('half').parentElement).toHaveClass('@container')
    expect(blockNamed('half').parentElement).not.toHaveClass('@5xl:col-span-2')
    expect(blockNamed('full').parentElement).toHaveClass('@5xl:col-span-2')
  })

  it('draws a study as an interval around its median, from the printed cells', async () => {
    const block: HydratedBlock = {
      form: 'table',
      kind: 'sensitivity',
      id: 'study',
      title: 'Study',
      state: 'ok',
      reason: null,
      method_id: 'm_bff077f3bd',
      total: null,
      columns: [
        { key: 'median', label: 'median', short_label: 'median', unit: 'kg CO2-Eq' },
        { key: 'p2_5', label: '2.5th percentile', short_label: '2.5th percentile', unit: 'kg CO2-Eq' },
        { key: 'p97_5', label: '97.5th percentile', short_label: '97.5th percentile', unit: 'kg CO2-Eq' },
        { key: 'n', label: 'draws', short_label: 'draws', unit: null },
      ],
      rows: [
        {
          key: 'climate',
          label: 'Climate change',
          cells: [4.16, 3.02, 5.87, 400],
          printed: ['4.16', '3.02', '5.87', '400'],
          terms: [null, null, null, null],
        },
      ],
      missing: [],
    }
    const item: SectionItem = {
      id: 'study',
      number: '2.1',
      label: 'figure',
      caption: 'Monte Carlo spread of widget',
      footnote: null,
      chart: 'interval',
      table: false,
      width: 'full',
    }
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        blocks: { ...held.value.blocks, study: block },
        sections: [{ id: 'cases', number: '2', title: 'Cases', description: '', items: [item] }],
      },
    })
    renderAt(address, <Screens />)
    const drawn = (await screen.findByText('Figure 2.1')).closest('[data-block]') as HTMLElement
    expect(within(drawn).getByRole('img', { name: 'Climate change: 3.02 to 5.87, median 4.16' })).toBeInTheDocument()
    expect(within(drawn).getByText('4.16')).toBeInTheDocument()
    expect(within(drawn).getByText('3.02')).toBeInTheDocument()
    expect(within(drawn).getByText('5.87')).toBeInTheDocument()
  })

  it('draws a comparison of three sources against eight indicators with the indicators as rows', async () => {
    drawsComparison(comparison(3, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const headers = within(drawn).getAllByRole('columnheader')
    expect(headers.map((header) => header.textContent)).toEqual(SOURCE_LABELS.slice(0, 3))
    const row = within(drawn).getByRole('rowheader', { name: /^Ozone depletion/ })
    expect(row).toHaveAttribute('title', 'ef v3.1 > Ozone depletion')
    expect(within(row).getByText('kg CO2-Eq')).toBeInTheDocument()
    expect(within(row.closest('tr') as HTMLElement).getByRole('cell', { name: '2.1' })).toHaveClass('whitespace-nowrap')
    expect(within(row.closest('tr') as HTMLElement).getByRole('cell', { name: '0.1' })).toBeInTheDocument()
  })

  it('never breaks a number and lets a text cell of a transposed table wrap', async () => {
    const block = comparison(3, 8)
    block.rows[1] = {
      ...block.rows[1],
      cells: block.rows[1].cells.map((cell, at) => (at === 2 ? 'sin dato' : cell)),
      printed: block.rows[1].printed.map((value, at) => (at === 2 ? 'sin dato' : value)),
    }
    drawsComparison(block)
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const row = within(drawn).getByRole('rowheader', { name: /^Ionising radiation/ }).closest('tr') as HTMLElement
    const cells = within(row).getAllByRole('cell')
    expect(cells[0]).toHaveClass('whitespace-nowrap')
    expect(cells[1]).not.toHaveClass('whitespace-nowrap')
  })

  it('keeps a comparison of eight sources and eight indicators as its indicators stand', async () => {
    drawsComparison(comparison(8, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const headers = within(drawn).getAllByRole('columnheader')
    expect(headers).toHaveLength(8)
    expect(within(headers[0]).getByText('Climate change')).toBeInTheDocument()
    const upright = within(drawn).getByRole('rowheader', { name: 'Electromovilidad' })
    expect(within(upright.closest('tr') as HTMLElement).getByRole('cell', { name: '0.3' })).toHaveClass('whitespace-nowrap')
  })

  it('stacks a transposed comparison of five sources as each indicator over its sources', async () => {
    drawsComparison(comparison(5, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const headings = within(drawn)
      .getAllByText('Ozone depletion')
      .filter((node) => node.tagName === 'P')
    expect(headings).toHaveLength(1)
    const stacked = headings[0].parentElement as HTMLElement
    expect(headings[0].nextElementSibling?.textContent).toBe('kg CO2-Eq')
    expect(within(stacked).getByText('Electromovilidad:')).toBeInTheDocument()
    expect(within(stacked).getByText('2.1')).toBeInTheDocument()
    expect(within(stacked).getByText('Hidrógeno verde:')).toBeInTheDocument()
  })

  it('folds the contents into a disclosure below 64rem', async () => {
    window.innerWidth = 700
    renderAt(address, <Screens />)
    expect(await screen.findByRole('button', { name: 'Contents' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Contents' })).toBeNull()
    window.innerWidth = 1024
  })
})

describe('a report deleted while it is read', () => {
  const gone: Answer<ListedReport[]> = {
    ...deletedListed,
    value: [{ ...deletedListed.value[0], id: held.value.document.id, title: held.value.document.title }],
  }

  function Held() {
    useHeldStream()
    return null
  }

  beforeEach(() => {
    FakeSource.instances = []
    vi.stubGlobal('EventSource', FakeSource)
    vi.mocked(api.reports).mockImplementation(async (deleted = false) => (deleted ? gone : listed))
  })
  afterEach(() => vi.unstubAllGlobals())

  it('follows a deletion of the report it is open on', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    expect(await screen.findByRole('heading', { level: 1, name: held.value.document.title })).toBeInTheDocument()
    vi.mocked(api.report).mockRejectedValue(
      new ApiError(404, { error: 'not_found', message: 'report ' + held.value.document.id + ' is deleted; restore_report brings it back', details: {} }),
    )
    act(() => FakeSource.instances[0].emit('report', { kind: 'report', product_system_id: null, report_id: held.value.document.id }))
    await act(() => new Promise(requestAnimationFrame))
    expect(await screen.findByText('This report is deleted.')).toBeInTheDocument()
    vi.mocked(api.report).mockResolvedValue(held)
    vi.mocked(api.restoreReport).mockResolvedValue({ value: held.value.document, logged: held.value.log[0], view_url: null, hint: null })
    fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(held.value.document.id, { actor: 'Carlos', base: 2 }))
    expect(await screen.findByRole('heading', { level: 1, name: held.value.document.title })).toBeInTheDocument()
  })
})
