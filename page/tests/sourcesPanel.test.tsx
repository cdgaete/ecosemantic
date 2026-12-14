import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ApiError, api } from '@/api/client'
import { clearUndoOffer, useUndoOffer } from '@/api/undoOffers'
import type {
  Answer,
  HydratedReport,
  HydratedSource,
  ReportDocument,
  ReportWritten,
  SystemCard,
  SystemRead,
  ReportAnswer,
} from '@/api/types'
import { SourcesPanel } from '@/editors/reports/SourcesPanel'
import { useUi } from '@/store/ui'
import report from './fixtures/report.json'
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
      server: vi.fn(async () => server),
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
const source = held.value.sources[0]

function written(document: ReportDocument): ReportWritten<ReportDocument> {
  return {
    value: document,
    logged: { seq: 2, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'wrote the report' },
    view_url: null,
    hint: null,
  }
}

function shownAs(changed: (source: HydratedSource) => void): HydratedReport {
  const copy = structuredClone(held.value)
  changed(copy.sources[0])
  return copy
}

function UndoOffer({ reportId }: { reportId: string }) {
  const offer = useUndoOffer(reportId)
  return <p>{offer === null ? 'no undo offered' : 'undo offered: ' + offer.said}</p>
}

function shows(changed: (source: HydratedSource) => void = () => undefined) {
  return renderAt(
    '/',
    <>
      <SourcesPanel report={shownAs(changed)} />
      <UndoOffer reportId={id} />
    </>,
  )
}

function opens(name: string): void {
  fireEvent.pointerDown(screen.getByRole('button', { name }), { button: 0, ctrlKey: false })
}

async function picks(name: string, value: string): Promise<void> {
  opens(name)
  fireEvent.click(await screen.findByRole('menuitem', { name: value }))
}

beforeEach(() => {
  vi.clearAllMocks()
  clearUndoOffer(id)
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.system).mockResolvedValue(system as unknown as SystemRead)
  vi.mocked(api.systems).mockResolvedValue(systems as unknown as Answer<SystemCard[]>)
  vi.mocked(api.changeReportSource).mockResolvedValue(written(held.value.document))
  vi.mocked(api.removeReportSource).mockResolvedValue(written(held.value.document))
  vi.mocked(api.rebaseReportSources).mockResolvedValue(written(held.value.document))
  vi.mocked(api.addReportSource).mockResolvedValue(written(held.value.document))
})

describe("a report's sources in the side panel", () => {
  it('names the source by its label, its state and the hash it is pinned at', () => {
    shows()
    expect(screen.getAllByText(source.label).length).toBeGreaterThan(0)
    expect(screen.getByText(source.short_hash)).toBeInTheDocument()
    expect(screen.getByText(source.state)).toBeInTheDocument()
    expect(screen.getByText('at the hash its system holds now')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Rebase' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Rebase all' })).toBeNull()
  })

  it('applies the case the picker names as the variant of the source', async () => {
    shows()
    await picks('Case of ' + source.alias, 'heavy')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(
      id,
      source.alias,
      expect.objectContaining({ actor: 'Carlos', base: held.value.seq, variant: 'heavy', quantity: source.quantity, role: source.role }),
    )
  })

  it('applies a metadata row it added with its key and its text', async () => {
    shows()
    fireEvent.click(screen.getByRole('button', { name: 'Add a metadata row' }))
    fireEvent.change(screen.getByLabelText('Metadata key'), { target: { value: 'owner' } })
    fireEvent.change(screen.getByLabelText('Metadata value'), { target: { value: 'Carlos' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(id, source.alias, expect.objectContaining({ metadata: { owner: 'Carlos' } }))
  })

  it('keeps a metadata value that is not text as the answer holds it until the row is edited', async () => {
    shows((one) => {
      one.metadata = { release: 3, reviewed: false }
    })
    expect(screen.getByDisplayValue('3')).toBeInTheDocument()
    expect(screen.getByDisplayValue('false')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(id, source.alias, expect.objectContaining({ metadata: { release: 3, reviewed: false } }))
  })

  it('removes the source at once and offers Undo for it', async () => {
    shows()
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(api.removeReportSource).toHaveBeenCalledWith(id, source.alias, { actor: 'Carlos', base: held.value.seq }))
    expect(await screen.findByText('undo offered: Removed the source ' + source.alias)).toBeInTheDocument()
  })

  it('shows a refused remove beside its button and offers no Undo', async () => {
    vi.mocked(api.removeReportSource).mockRejectedValue(
      new ApiError(400, { error: 'refused', message: 'the block scores names the source ' + source.alias, details: {} }),
    )
    shows()
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    const row = screen.getByRole('listitem')
    expect(await within(row).findByText('the block scores names the source ' + source.alias)).toBeInTheDocument()
    expect(screen.getByText('no undo offered')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove' })).toBeInTheDocument()
  })

  it('rebases one source and all of them while one is stale', async () => {
    shows((one) => {
      one.current = false
      one.current_hash = 'b'.repeat(64)
    })
    expect(screen.getByText('pinned at an earlier hash')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Rebase' }))
    await waitFor(() => expect(api.rebaseReportSources).toHaveBeenCalledWith(id, { actor: 'Carlos', base: held.value.seq, alias: source.alias }))
    fireEvent.click(screen.getByRole('button', { name: 'Rebase all' }))
    await waitFor(() => expect(api.rebaseReportSources).toHaveBeenCalledWith(id, { actor: 'Carlos', base: held.value.seq }))
  })

  it('adds a source at the hash its system holds now, named as the workbench proposed', async () => {
    shows()
    await picks('Product system', 'unfinished')
    fireEvent.click(screen.getByRole('button', { name: 'Add the source' }))
    await waitFor(() => expect(api.addReportSource).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportSource).mock.calls[0]
    expect(body).toMatchObject({ actor: 'Carlos', base: held.value.seq })
    expect(body.source).toMatchObject({
      alias: 's_9636d8de',
      product_system_id: '9636d8de-03e7-51d5-9f1a-02ca5de97e82',
      content_hash: (systems as unknown as Answer<SystemCard[]>).value[0].hash,
      quantity: 1,
      variant: null,
      role: null,
      metadata: {},
    })
  })
})

