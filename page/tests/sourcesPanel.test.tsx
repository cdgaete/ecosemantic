import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ApiError, api } from '@/api/client'
import { clearUndoOffer, useUndoOffer } from '@/api/undoOffers'
import type {
  Answer,
  HydratedReport,
  HydratedSource,
  Holding,
  ParameterSpace,
  ReportDocument,
  ReportWritten,
  SystemCard,
  SystemRead,
  ReportAnswer,
  ReportedSeparately,
} from '@/api/types'
import { SourcesPanel } from '@/editors/reports/SourcesPanel'
import { useUi } from '@/store/ui'
import parameters from './fixtures/parameters.json'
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
      version: vi.fn(),
      holding: vi.fn(),
      parameters: vi.fn(),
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
  copy.sources = [copy.sources[0]]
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

const parametersAnswer = parameters as unknown as Answer<ParameterSpace>

function holds(stages: string[], onlyAvoided: string[] = [], avoided: string[] = []): Holding {
  return { avoided, stages, only_avoided: onlyAvoided, avoided_in: [], unstaged: false }
}

function separate(avoided: boolean | null, stages: string[] | null, label = ''): ReportedSeparately {
  return { avoided_products: avoided, stages, label }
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
  vi.mocked(api.version).mockResolvedValue((system as unknown as SystemRead).value)
  vi.mocked(api.holding).mockResolvedValue(holds([]))
  vi.mocked(api.parameters).mockResolvedValue(parametersAnswer)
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

  it('writes a source label', async () => {
    shows()
    const row = screen.getByRole('listitem')
    fireEvent.change(within(row).getByLabelText('Label'), { target: { value: 'Caso base' } })
    const apply = within(row).getByRole('button', { name: 'Apply' })
    await waitFor(() => expect(apply).toBeEnabled())
    fireEvent.click(apply)
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(id, source.alias, expect.objectContaining({ actor: 'Carlos', base: held.value.seq, label: 'Caso base' }))
  })

  it('clears a source label left empty', async () => {
    const labelled = structuredClone(held.value)
    labelled.document.sources[0].label = 'Caso base'
    labelled.sources = [labelled.sources[0]]
    renderAt('/', <SourcesPanel report={labelled} />)
    const row = screen.getByRole('listitem')
    const label = within(row).getByLabelText('Label')
    expect(label).toHaveValue('Caso base')
    fireEvent.change(label, { target: { value: '   ' } })
    const apply = within(row).getByRole('button', { name: 'Apply' })
    await waitFor(() => expect(apply).toBeEnabled())
    fireEvent.click(apply)
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(id, source.alias, expect.objectContaining({ label: '' }))
  })

  it('applies a metadata row it added with its key and its text', async () => {
    shows()
    fireEvent.click(screen.getByRole('button', { name: 'Add a metadata row' }))
    const keys = screen.getAllByLabelText('Metadata key')
    const values = screen.getAllByLabelText('Metadata value')
    fireEvent.change(keys[keys.length - 1], { target: { value: 'owner' } })
    fireEvent.change(values[values.length - 1], { target: { value: 'Carlos' } })
    const apply = screen.getByRole('button', { name: 'Apply' })
    await waitFor(() => expect(apply).toBeEnabled())
    fireEvent.click(apply)
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(id, source.alias, expect.objectContaining({ metadata: { boundary: 'Cradle to gate', declared_unit: 'one finished widget', owner: 'Carlos' } }))
  })

  it('keeps a metadata value that is not text as the answer holds it until the row is edited', async () => {
    shows((one) => {
      one.metadata = { release: 3, reviewed: false }
    })
    expect(screen.getByDisplayValue('3')).toBeInTheDocument()
    expect(screen.getByDisplayValue('false')).toBeInTheDocument()
    const apply = screen.getByRole('button', { name: 'Apply' })
    await waitFor(() => expect(apply).toBeEnabled())
    fireEvent.click(apply)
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
    const add = screen.getByRole('button', { name: 'Add the source' })
    await waitFor(() => expect(add).toBeEnabled())
    fireEvent.click(add)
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

  it('adds a source with its label', async () => {
    shows()
    await picks('Product system', 'unfinished')
    const section = screen.getByRole('region', { name: 'Add a source' })
    fireEvent.change(within(section).getByLabelText('Label'), { target: { value: '  Caso base  ' } })
    const add = screen.getByRole('button', { name: 'Add the source' })
    await waitFor(() => expect(add).toBeEnabled())
    fireEvent.click(add)
    await waitFor(() => expect(api.addReportSource).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportSource).mock.calls[0]
    expect(body.source).toMatchObject({ alias: 's_9636d8de', label: 'Caso base' })
  })

  it('draws the avoided products and stage rows with their names in the page text', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = null
    heldReport.sources = [heldReport.sources[0]]
    vi.mocked(api.holding).mockResolvedValue(
      holds(['A1-A3', 'C4', 'D'], ['D'], ['heat from natural gas', 'electricity at medium voltage']),
    )
    renderAt('/', <SourcesPanel report={heldReport} />)
    expect(await screen.findByRole('radio', { name: 'Reported separately' })).not.toBeChecked()
    expect(screen.getByRole('radio', { name: 'Counted' })).not.toBeChecked()
    expect(screen.getByText('heat from natural gas; electricity at medium voltage')).toBeInTheDocument()
    expect(screen.getAllByText('Not decided yet')).toHaveLength(2)
    expect(screen.getByRole('radio', { name: 'Every stage counts' })).not.toBeChecked()
    expect(screen.getByText('or reported separately:')).toBeInTheDocument()
    for (const name of ['A1-A3', 'C4', 'D (avoided products)']) {
      expect(screen.getByRole('checkbox', { name })).toBeInTheDocument()
    }
    expect(screen.queryByLabelText('Name')).toBeNull()
    expect(screen.queryByRole('group', { name: 'Reported separately' })).toBeNull()
  })

  it('keeps a typed label while open and sends it empty when the avoided products are counted', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = null
    heldReport.sources = [heldReport.sources[0]]
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4'], ['D'], ['heat', 'electricity']))
    renderAt('/', <SourcesPanel report={heldReport} />)
    fireEvent.click(await screen.findByRole('radio', { name: 'Reported separately' }))
    const name = screen.getByLabelText('Name')
    expect(name).toHaveAttribute('placeholder', 'Avoided products')
    fireEvent.change(name, { target: { value: 'Credit' } })
    fireEvent.click(screen.getByRole('radio', { name: 'Counted' }))
    expect(screen.queryByLabelText('Name')).toBeNull()
    fireEvent.click(screen.getByRole('radio', { name: 'Reported separately' }))
    expect(screen.getByLabelText('Name')).toHaveValue('Credit')
    fireEvent.click(screen.getByRole('radio', { name: 'Counted' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'C4' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(
      id,
      source.alias,
      expect.objectContaining({
        reported_separately: { avoided_products: false, stages: ['C4'], label: '' },
      }),
    )
  })

  it('leaves the stages undecided when the last check is taken out and chooses them by the radio', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = null
    heldReport.sources = [heldReport.sources[0]]
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4']))
    renderAt('/', <SourcesPanel report={heldReport} />)
    const c4 = await screen.findByRole('checkbox', { name: 'C4' })
    fireEvent.click(c4)
    expect(c4).toBeChecked()
    expect(screen.queryByText('Not decided yet')).toBeNull()
    fireEvent.click(c4)
    expect(c4).not.toBeChecked()
    expect(screen.getByRole('radio', { name: 'Every stage counts' })).not.toBeChecked()
    expect(screen.getByText('Not decided yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    fireEvent.click(screen.getByRole('radio', { name: 'Every stage counts' }))
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(
      id,
      source.alias,
      expect.objectContaining({
        reported_separately: { avoided_products: null, stages: [], label: '' },
      }),
    )
  })

  it('shows only the avoided rows for a model holding avoided products alone', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = null
    heldReport.sources = [heldReport.sources[0]]
    vi.mocked(api.holding).mockResolvedValue(holds([], [], ['heat']))
    renderAt('/', <SourcesPanel report={heldReport} />)
    expect(await screen.findByRole('radio', { name: 'Reported separately' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Counted' })).toBeInTheDocument()
    expect(screen.getByText('heat')).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Every stage counts' })).toBeNull()
    expect(screen.queryByText('or reported separately:')).toBeNull()
    expect(screen.getAllByText('Not decided yet')).toHaveLength(1)
  })

  it('shows only the stage row for a model holding stages alone', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = null
    heldReport.sources = [heldReport.sources[0]]
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4']))
    renderAt('/', <SourcesPanel report={heldReport} />)
    expect(await screen.findByRole('radio', { name: 'Every stage counts' })).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Reported separately' })).toBeNull()
    expect(screen.queryByRole('radio', { name: 'Counted' })).toBeNull()
    expect(screen.queryByLabelText('Name')).toBeNull()
    expect(screen.getByText('or reported separately:')).toBeInTheDocument()
    expect(screen.getAllByText('Not decided yet')).toHaveLength(1)
  })

  it('shows nothing of reported separately for a model holding neither and sends null on Apply', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = null
    heldReport.sources = [heldReport.sources[0]]
    renderAt('/', <SourcesPanel report={heldReport} />)
    const row = await screen.findByRole('listitem')
    expect(within(row).queryByRole('radio', { name: 'Reported separately' })).toBeNull()
    expect(within(row).queryByRole('radio', { name: 'Every stage counts' })).toBeNull()
    expect(within(row).queryByLabelText('Name')).toBeNull()
    fireEvent.change(within(row).getByLabelText('Quantity of ' + source.alias), { target: { value: '2' } })
    const apply = within(row).getByRole('button', { name: 'Apply' })
    await waitFor(() => expect(apply).toBeEnabled())
    fireEvent.click(apply)
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(
      id,
      source.alias,
      expect.objectContaining({ quantity: 2, reported_separately: null }),
    )
  })

  it('adds a source of a model holding neither with nothing reported separately', async () => {
    shows()
    await picks('Product system', 'unfinished')
    const add = screen.getByRole('button', { name: 'Add the source' })
    await waitFor(() => expect(add).toBeEnabled())
    fireEvent.click(add)
    await waitFor(() => expect(api.addReportSource).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportSource).mock.calls[0]
    expect(body.source).toMatchObject({ reported_separately: null })
  })

  it('shows the refusal of a label under the Name field and keeps what was typed', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = separate(true, [], '')
    heldReport.sources = [heldReport.sources[0]]
    const reason = "the counted stage 'C4' is the name given as the label; give the avoided products another label, or report that stage separately"
    vi.mocked(api.changeReportSource).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message: reason, details: {} }),
    )
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4'], ['D'], ['heat']))
    renderAt('/', <SourcesPanel report={heldReport} />)
    const name = await screen.findByLabelText('Name')
    fireEvent.change(name, { target: { value: 'C4' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await screen.findByText(reason)).toBeInTheDocument()
    expect(name).toHaveValue('C4')
    expect(name.parentElement).toHaveTextContent(reason)
  })

  it('makes a new source wait for both questions and posts what was chosen whole', async () => {
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4'], ['D'], ['heat', 'electricity']))
    shows()
    await picks('Product system', 'unfinished')
    const section = screen.getByRole('region', { name: 'Add a source' })
    expect(await within(section).findByRole('radio', { name: 'Reported separately' })).toBeInTheDocument()
    expect(within(section).getAllByText('Not decided yet')).toHaveLength(2)
    const add = within(section).getByRole('button', { name: 'Add the source' })
    expect(add).toBeDisabled()
    expect(within(section).getByText('Answer every question marked Not decided yet before adding.')).toBeInTheDocument()
    fireEvent.click(within(section).getByRole('radio', { name: 'Reported separately' }))
    fireEvent.change(within(section).getByLabelText('Name'), { target: { value: 'Credit' } })
    expect(add).toBeDisabled()
    fireEvent.click(within(section).getByRole('checkbox', { name: 'C4' }))
    expect(add).toBeEnabled()
    fireEvent.click(add)
    await waitFor(() => expect(api.addReportSource).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportSource).mock.calls[0]
    expect(body.source).toMatchObject({
      reported_separately: { avoided_products: true, stages: ['C4'], label: 'Credit' },
    })
  })

  it('keeps the reported choice a source held when another field is applied, writing it whole', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = separate(true, ['C4'], 'Mine')
    heldReport.sources = [heldReport.sources[0]]
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4'], ['D'], ['heat']))
    renderAt('/', <SourcesPanel report={heldReport} />)
    const row = await screen.findByRole('listitem')
    expect(await screen.findByRole('radio', { name: 'Reported separately' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'C4' })).toBeChecked()
    expect(screen.getByLabelText('Name')).toHaveValue('Mine')
    fireEvent.change(within(row).getByLabelText('Label'), { target: { value: 'Caso base' } })
    fireEvent.click(within(row).getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(
      id,
      source.alias,
      expect.objectContaining({
        reported_separately: { avoided_products: true, stages: ['C4'], label: 'Mine' },
      }),
    )
  })

  it('shows a model holding it cannot read and applies the rest with the source choice it holds', async () => {
    const heldReport = structuredClone(held.value)
    heldReport.document.sources[0].reported_separately = separate(true, ['C4'], 'Mine')
    heldReport.sources = [heldReport.sources[0]]
    vi.mocked(api.holding).mockRejectedValue(
      new ApiError(400, { error: 'refused', message: 'the model cannot be read', details: {} }),
    )
    renderAt('/', <SourcesPanel report={heldReport} />)
    const row = await screen.findByRole('listitem')
    expect(await within(row).findByText('the model cannot be read')).toBeInTheDocument()
    fireEvent.change(within(row).getByLabelText('Label'), { target: { value: 'Caso base' } })
    fireEvent.change(within(row).getByLabelText('Quantity of ' + source.alias), { target: { value: '2' } })
    const apply = within(row).getByRole('button', { name: 'Apply' })
    await waitFor(() => expect(apply).toBeEnabled())
    fireEvent.click(apply)
    await waitFor(() => expect(api.changeReportSource).toHaveBeenCalledTimes(1))
    expect(api.changeReportSource).toHaveBeenCalledWith(
      id,
      source.alias,
      expect.objectContaining({
        label: 'Caso base',
        quantity: 2,
        reported_separately: { avoided_products: true, stages: ['C4'], label: 'Mine' },
      }),
    )
  })

  it('shows an undecided source after a rebase as undecided for both questions', async () => {
    const moved = structuredClone(held.value)
    moved.document.sources[0].reported_separately = null
    moved.sources = [moved.sources[0]]
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4'], ['D'], ['heat']))
    renderAt('/', <SourcesPanel report={moved} />)
    expect(await screen.findAllByText('Not decided yet')).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    fireEvent.click(screen.getByRole('radio', { name: 'Counted' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'A1-A3' }))
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
  })

  it('offers the stages the holding names for a linked system the version states none for', async () => {
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3']))
    shows()
    expect(await screen.findByRole('checkbox', { name: 'A1-A3' })).toBeInTheDocument()
    expect(api.holding).toHaveBeenCalledWith(source.product_system_id, source.content_hash)
  })

  it('waits on the avoided products alone when the stages are answered', async () => {
    vi.mocked(api.holding).mockResolvedValue(holds(['A1-A3', 'C4'], [], ['heat']))
    shows()
    const reported = await screen.findByRole('radio', { name: 'Reported separately' })
    expect(reported.closest('div')).toHaveTextContent('Not decided yet')
    expect(screen.getAllByText('Not decided yet')).toHaveLength(1)
    expect(screen.getByRole('radio', { name: 'Every stage counts' })).toBeChecked()
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    expect(screen.getByText('Answer every question marked Not decided yet before applying.')).toBeInTheDocument()
  })

  it('waits on the avoided products alone for a new source of a model stating no stage', async () => {
    vi.mocked(api.holding).mockResolvedValue(holds([], [], ['heat']))
    shows()
    await picks('Product system', 'unfinished')
    const section = screen.getByRole('region', { name: 'Add a source' })
    const reported = await within(section).findByRole('radio', { name: 'Reported separately' })
    expect(reported.closest('div')).toHaveTextContent('Not decided yet')
    expect(within(section).getAllByText('Not decided yet')).toHaveLength(1)
    expect(within(section).queryByRole('radio', { name: 'Every stage counts' })).toBeNull()
    expect(within(section).getByRole('button', { name: 'Add the source' })).toBeDisabled()
    expect(within(section).getByText('Answer every question marked Not decided yet before adding.')).toBeInTheDocument()
  })
})
