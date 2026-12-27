import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Screens } from '@/App'
import { ApiError, api } from '@/api/client'
import type { Actor, Answer, HydratedSection, ListedReport, ReportAnswer, ReportDocument, ReportLogEntry, ReportWritten } from '@/api/types'
import { renderAt } from './render'
import { useUi } from '@/store/ui'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import server from './fixtures/server.json'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      reports: vi.fn(),
      report: vi.fn(),
      restoreReport: vi.fn(),
      server: vi.fn(async () => server),
    },
  }
})

const held = report as unknown as ReportAnswer
const listed = reports as Answer<ListedReport[]>
const address = '/reports/' + held.value.document.id
const history = address + '/history'

const carlos: Actor = { kind: 'person', id: null, name: 'Carlos' }

function logOf(...entries: { actor: Actor; message: string }[]): ReportLogEntry[] {
  return entries.map((entry, at) => ({ seq: at + 1, timestamp: '2026-12-12T13:05:27.970449Z', actor: entry.actor, message: entry.message }))
}

function heldWith(log: ReportLogEntry[], document = held.value.document, sections: HydratedSection[] = held.value.sections): ReportAnswer {
  return { ...held, value: { ...held.value, seq: log.length, log, document, sections } }
}

function written(reportDocument: ReportDocument, logged: ReportLogEntry): ReportWritten<ReportDocument> {
  return { value: reportDocument, logged, view_url: null, hint: null }
}

const firstVersion = heldWith(
  logOf({ actor: carlos, message: 'created the report' }),
  {
    ...held.value.document,
    groups: [
      {
        id: 'first',
        title: 'First findings',
        description: 'As first written',
        place: 'section',
        blocks: [{ kind: 'source_table', id: 'sources', title: 'Sources', width: 'full' }],
      },
    ],
  },
  [
    {
      id: 'first',
      number: '1',
      appendix: false,
      title: 'First findings',
      description: 'As first written',
      items: [{ id: 'sources', number: null, label: null, caption: 'Sources', footnote: null, chart: null, table: true, width: 'full', gap: null, layout: { transposed: false, wide: false, parts: [[0, 1, 2, 3]] } }],
    },
  ],
)

const current = heldWith(
  logOf(
    { actor: carlos, message: 'created the report' },
    { actor: carlos, message: 'changed the title' },
    { actor: carlos, message: 'changed the description' },
  ),
)

function openVersion(seq: number): string {
  return address + '/versions/' + seq
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reports).mockResolvedValue(listed)
  vi.mocked(api.report).mockResolvedValue(current)
  vi.mocked(api.restoreReport).mockResolvedValue(written(current.value.document, current.value.log[0]))
})

describe('the writes a report holds', () => {
  it('lists every write newest first and folds a run of one actor', async () => {
    const agent: Actor = { kind: 'agent', id: 'openai-mcp', name: 'openai-mcp' }
    const writes = Array.from({ length: 32 }, () => ({ actor: agent, message: 'wrote the report' }))
    vi.mocked(api.report).mockResolvedValue(heldWith(logOf(...writes, { actor: carlos, message: 'set the title' })))
    renderAt(history, <Screens />)
    expect(await screen.findByText('set the title')).toBeInTheDocument()
    expect(screen.queryAllByText('wrote the report')).toHaveLength(0)
    const folded = screen.getByText('openai-mcp made 32 changes')
    fireEvent.click(within(folded.closest('li') as HTMLElement).getByRole('button', { name: 'Expand' }))
    expect(await screen.findAllByText('wrote the report')).toHaveLength(32)
  })

  it('keeps the writes of two people with no id apart', async () => {
    const ada: Actor = { kind: 'person', id: null, name: 'Ada' }
    const mallory: Actor = { kind: 'person', id: null, name: 'Mallory' }
    vi.mocked(api.report).mockResolvedValue(
      heldWith(
        logOf(
          { actor: ada, message: 'Ada 1' },
          { actor: ada, message: 'Ada 2' },
          { actor: ada, message: 'Ada 3' },
          { actor: mallory, message: 'Mallory 4' },
          { actor: mallory, message: 'Mallory 5' },
          { actor: mallory, message: 'Mallory 6' },
          { actor: mallory, message: 'Mallory 7' },
        ),
      ),
    )
    renderAt(history, <Screens />)
    expect(await screen.findByText('Mallory 7')).toBeInTheDocument()
    expect(screen.queryByText('Mallory 6')).not.toBeInTheDocument()
    expect(screen.getByText('Mallory made 3 changes')).toBeInTheDocument()
    expect(screen.getByText('Ada made 3 changes')).toBeInTheDocument()
  })

  it('folds the writes an agent made for one person and keeps another person apart', async () => {
    const claude: Actor = { kind: 'agent', id: 'claude-ai', name: null }
    const forAda: Actor = { ...claude, on_behalf_of: { id: 'p1', name: 'Ada' } }
    const forMallory: Actor = { ...claude, on_behalf_of: { id: 'p2', name: 'Mallory' } }
    vi.mocked(api.report).mockResolvedValue(
      heldWith(
        logOf(
          { actor: forAda, message: 'Ada 1' },
          { actor: forAda, message: 'Ada 2' },
          { actor: forAda, message: 'Ada 3' },
          { actor: forMallory, message: 'Mallory 4' },
          { actor: forMallory, message: 'Mallory 5' },
          { actor: forMallory, message: 'Mallory 6' },
          { actor: carlos, message: 'set the title' },
        ),
      ),
    )
    renderAt(history, <Screens />)
    expect(await screen.findByText('set the title')).toBeInTheDocument()
    const folded = screen.getAllByText('agent made 3 changes')
    expect(folded).toHaveLength(2)
    fireEvent.click(within(folded[0].closest('li') as HTMLElement).getByRole('button', { name: 'Expand' }))
    expect(await screen.findByText('Mallory 6')).toBeInTheDocument()
    expect(screen.getByText('Mallory 4')).toBeInTheDocument()
    expect(screen.queryByText('Ada 3')).not.toBeInTheDocument()
  })
})

describe('one version of a report', () => {
  beforeEach(() => {
    vi.mocked(api.report).mockImplementation(async (_id: string, seq?: number) => (seq === undefined ? current : firstVersion))
  })

  it('opens a version read-only under its banner', async () => {
    renderAt(openVersion(1), <Screens />)
    expect(await screen.findByText('Viewing version 1 of 3')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: '1 First findings' })).toBeInTheDocument()
    expect(screen.getByText('Sources')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove the block' })).not.toBeInTheDocument()
    expect(api.report).toHaveBeenCalledWith(held.value.document.id, 1)
  })

  it('restores a version as the next write and returns to the report', async () => {
    renderAt(openVersion(1), <Screens />)
    fireEvent.click(await screen.findByRole('button', { name: 'Restore this version' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(held.value.document.id, { actor: 'Carlos', base: 3, seq: 1 }))
    // the version draws the same title as the report, so the reading view is told by its Edit link
    expect(await screen.findByRole('link', { name: 'Edit' })).toHaveAttribute('href', expect.stringContaining('/reports/' + held.value.document.id + '/edit'))
    expect(screen.queryByText('Viewing version 1 of 3')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: held.value.document.title })).toBeInTheDocument()
  })

  it('shows the conflict when the report moved on', async () => {
    vi.mocked(api.restoreReport).mockRejectedValue(
      new ApiError(409, {
        error: 'conflict',
        message: 'report ' + held.value.document.id + ' changed since it was read; read it again',
        details: {},
      }),
    )
    renderAt(openVersion(1), <Screens />)
    fireEvent.click(await screen.findByRole('button', { name: 'Restore this version' }))
    expect(await screen.findByText(/changed since it was read/)).toBeInTheDocument()
    expect(screen.getByText('Viewing version 1 of 3')).toBeInTheDocument()
  })

  it('shows no version of this report for a seq that is no whole number above zero', async () => {
    renderAt(openVersion(0), <Screens />)
    expect(await screen.findByText('No version 0 of this report')).toBeInTheDocument()
    expect(api.report).not.toHaveBeenCalled()
  })
})

