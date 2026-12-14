import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Screens } from '@/App'
import { api } from '@/api/client'
import type { Answer, HydratedReport, ListedReport, MethodListing, ReportAnswer, ReportBlock, ReportDocument, ReportWritten, SystemCard, SystemRead } from '@/api/types'
import { useUi } from '@/store/ui'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import searchMethods from './fixtures/search_methods.json'
import server from './fixtures/server.json'
import system from './fixtures/system.json'
import systems from './fixtures/systems.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      reports: vi.fn(),
      report: vi.fn(),
      server: vi.fn(async () => server),
      searchMethods: vi.fn(),
      addReportGroup: vi.fn(),
      changeReportGroup: vi.fn(),
      addReportBlock: vi.fn(),
      replaceReportBlock: vi.fn(),
      moveReportBlock: vi.fn(),
      removeReportBlock: vi.fn(),
      removeReportGroup: vi.fn(),
      system: vi.fn(),
      systems: vi.fn(),
      addReportSource: vi.fn(),
      changeReportSource: vi.fn(),
      removeReportSource: vi.fn(),
      rebaseReportSources: vi.fn(),
    },
  }
})

const held = report as unknown as ReportAnswer
const id = held.value.document.id
const address = '/reports/' + id + '/edit'

function withSecondSection(): HydratedReport {
  const copy = structuredClone(held.value)
  const source = copy.blocks['sources']
  const made: ReportBlock[] = ['s-a', 's-b'].map((blockId) => ({ kind: 'source_table', id: blockId, title: blockId, width: 'full' }))
  copy.document.groups.push({ id: 'second', title: 'Comparison', description: '', blocks: made })
  copy.sections.push({
    id: 'second',
    number: '2',
    title: 'Comparison',
    description: '',
    items: made.map((block, at) => ({
      id: block.id,
      number: '2.' + String(at + 1),
      label: 'table',
      caption: 'Scores ' + block.id,
      footnote: null,
      chart: null,
      table: true,
      width: 'full',
    })),
  })
  for (const block of made) {
    const hydrated = structuredClone(source)
    hydrated.id = block.id
    hydrated.title = block.id
    copy.blocks[block.id] = hydrated
  }
  return copy
}

function carried(): DataTransfer {
  const data = new Map<string, string>()
  return {
    dropEffect: 'move',
    effectAllowed: 'move',
    getData: (format: string) => data.get(format) ?? '',
    setData: (format: string, value: string) => {
      data.set(format, value)
    },
  } as unknown as DataTransfer
}

function outline(): HTMLElement {
  return screen.getByRole('navigation', { name: 'Outline' })
}

function place(where: string): Element {
  const found = document.querySelector('[data-place="' + where + '"]')
  if (found === null) throw new Error('the edit view draws no place ' + where)
  return found
}

function written(document: ReportDocument): ReportWritten<ReportDocument> {
  return {
    value: document,
    logged: { seq: 2, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'wrote the report' },
    view_url: null,
    hint: null,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reports).mockResolvedValue(reports as unknown as Answer<ListedReport[]>)
  vi.mocked(api.report).mockResolvedValue(held)
  vi.mocked(api.searchMethods).mockResolvedValue(searchMethods as unknown as MethodListing)
  vi.mocked(api.system).mockResolvedValue(system as unknown as SystemRead)
  vi.mocked(api.systems).mockResolvedValue(systems as unknown as Answer<SystemCard[]>)
  vi.mocked(api.moveReportBlock).mockResolvedValue(written(held.value.document))
  vi.mocked(api.changeReportGroup).mockResolvedValue(written(held.value.document))
})

describe('the outline of a report being edited', () => {
  it('lists each section and, under it, each item', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: withSecondSection() })
    renderAt(address, <Screens />)
    await screen.findByRole('navigation', { name: 'Outline' })
    expect(within(outline()).getByRole('button', { name: '1 Findings' })).toBeInTheDocument()
    expect(within(outline()).getByRole('button', { name: '2 Comparison' })).toBeInTheDocument()
    expect(within(outline()).getByRole('button', { name: 'Table 1.1 Sources' })).toBeInTheDocument()
    expect(within(outline()).getByRole('button', { name: 'Figure 1.3 Climate change of widget, by process' })).toBeInTheDocument()
    expect(within(outline()).getByRole('button', { name: 'Consistency check' })).toBeInTheDocument()
    expect(within(outline()).getByRole('button', { name: 'Table 2.2 Scores s-b' })).toBeInTheDocument()
    expect(within(outline()).getByRole('button', { name: '+ add a section' })).toBeInTheDocument()
  })

  it('moves a block into the section its row is dropped on', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: withSecondSection() })
    renderAt(address, <Screens />)
    const row = await screen.findByRole('button', { name: 'Consistency check' })
    fireEvent.dragStart(row, { dataTransfer: carried() })
    fireEvent.drop(place('outline:second:1'), { dataTransfer: carried() })
    await waitFor(() =>
      expect(api.moveReportBlock).toHaveBeenCalledWith(id, 'gate', { actor: 'Carlos', base: held.value.seq, group_id: 'second', position: 1 }),
    )
  })

  it('sends no write for a block dropped where it stands', async () => {
    renderAt(address, <Screens />)
    const row = await screen.findByRole('button', { name: 'Consistency check' })
    fireEvent.dragStart(row, { dataTransfer: carried() })
    fireEvent.drop(place('outline:findings:4'), { dataTransfer: carried() })
    fireEvent.drop(place('outline:findings:5'), { dataTransfer: carried() })
    expect(api.moveReportBlock).not.toHaveBeenCalled()
  })

  it('steps a section one place with Alt and an arrow', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: withSecondSection() })
    renderAt(address, <Screens />)
    const row = await screen.findByRole('button', { name: '1 Findings' })
    fireEvent.keyDown(row, { key: 'ArrowDown', altKey: true })
    await waitFor(() =>
      expect(api.changeReportGroup).toHaveBeenCalledWith(id, 'findings', { actor: 'Carlos', base: held.value.seq, position: 1 }),
    )
  })

  it('steps a block one place with Alt and an arrow', async () => {
    renderAt(address, <Screens />)
    const row = await screen.findByRole('button', { name: 'Table 1.1 Sources' })
    fireEvent.keyDown(row, { key: 'ArrowDown', altKey: true })
    await waitFor(() =>
      expect(api.moveReportBlock).toHaveBeenCalledWith(id, 'sources', { actor: 'Carlos', base: held.value.seq, group_id: 'findings', position: 2 }),
    )
  })

  it('drags the selected block of the document onto a place between its items', async () => {
    renderAt(address, <Screens />)
    await screen.findByRole('navigation', { name: 'Outline' })
    fireEvent.click(within(outline()).getByRole('button', { name: 'Consistency check' }))
    fireEvent.dragStart(screen.getByText('Drag'), { dataTransfer: carried() })
    fireEvent.drop(place('document:findings:0'), { dataTransfer: carried() })
    await waitFor(() =>
      expect(api.moveReportBlock).toHaveBeenCalledWith(id, 'gate', { actor: 'Carlos', base: held.value.seq, group_id: 'findings', position: 0 }),
    )
  })
})
