import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { api, ApiError } from '@/api/client'
import { clearUndoOffer, useUndoOffer } from '@/api/undoOffers'
import type {
  Answer,
  HydratedReport,
  LabelledMethod,
  MethodListing,
  ReportAnswer,
  StoredTemplate,
  TakenTemplate,
  TemplateSections,
} from '@/api/types'
import { TemplateSectionsDialog } from '@/editors/reports/TemplateSectionsDialog'
import { baseSource } from '@/editors/reports/settings'
import { useUi } from '@/store/ui'
import { expectNoAxeViolations } from './axe'
import report from './fixtures/report.json'
import reportTemplate from './fixtures/report_template.json'
import server from './fixtures/server.json'
import templateSections from './fixtures/template_sections.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      server: vi.fn(async () => server),
      reportTemplate: vi.fn(),
      searchMethods: vi.fn(),
      addTemplateSections: vi.fn(),
      restoreReport: vi.fn(),
    },
  }
})

const held = report as unknown as ReportAnswer
const STORED = reportTemplate as Answer<StoredTemplate>
const RECORDED_ANSWER = templateSections as Answer<TemplateSections>
const TAKEN = held.value.document.template as TakenTemplate
const IDS = ['m1', 'm2', 'm3', 'm4', 'm5', 'm6']
const WORDS = ['gwp: Climate change', 'water: Water use', 'land: Land use', 'energy: Energy', 'acid: Acidification', 'ozone: Ozone']

function method(at: number): LabelledMethod {
  const n = at + 1
  return {
    id: IDS[at],
    tuple: ['fixture', 'gwp', 'indicator ' + n],
    spec: 'fixture > gwp > indicator ' + n,
    unit: 'kg CO2-Eq',
    impact_method: 'gwp',
    impact_category: 'indicator ' + n,
    indicator: 'Indicator ' + n,
    short_label: 'Indicator ' + n,
    direction: null,
    caveat: null,
  }
}

const METHODS = IDS.map((_, at) => method(at))

function template(methods: string[] = WORDS): StoredTemplate {
  const copy = structuredClone(STORED.value)
  copy.document.outline.methods = methods
  return copy
}

function withEntries(
  entries: StoredTemplate['document']['outline']['groups'][number]['entries'],
): StoredTemplate {
  const copy = template()
  copy.document.outline.groups[0].entries = entries
  return copy
}

function baseReport(): HydratedReport {
  return structuredClone(held.value)
}

function answer(value: TemplateSections): Answer<TemplateSections> {
  return { value, hint: null, view_url: null }
}

function UndoOffer({ reportId }: { reportId: string }) {
  const offer = useUndoOffer(reportId)
  if (offer === null) return <p>no undo offered</p>
  return (
    <button type="button" onClick={offer.undo}>
      {'undo offered: ' + offer.said + ' base ' + offer.base + ' seq ' + String(offer.seq)}
    </button>
  )
}

async function openDialog(reportValue: HydratedReport = baseReport(), stored: StoredTemplate = template()) {
  vi.mocked(api.reportTemplate).mockResolvedValue({ value: stored, hint: null, view_url: null })
  const view = renderAt('/', <TemplateSectionsDialog report={reportValue} template={TAKEN} />)
  const trigger = screen.getByRole('button', { name: 'Add its sections\u2026' })
  fireEvent.click(trigger)
  await screen.findByRole('dialog')
  await screen.findAllByRole('button', { name: /^Method 1:/ })
  return { view, trigger }
}

async function pick(row: number): Promise<void> {
  fireEvent.click(screen.getByRole('button', { name: new RegExp('^Method ' + String(row) + ':') }))
  fireEvent.change(await screen.findByLabelText('Search the indicators'), { target: { value: 'gwp' } })
  fireEvent.click(await screen.findByRole('button', { name: new RegExp('^Indicator ' + String(row)) }))
}

beforeEach(() => {
  vi.clearAllMocks()
  clearUndoOffer(held.value.document.id)
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reportTemplate).mockResolvedValue({ value: template(), hint: null, view_url: null })
  vi.mocked(api.searchMethods).mockResolvedValue({ items: METHODS, has_more: false, next_cursor: null, hint: null, view_url: null, weighting_sets: {} } as MethodListing)
  vi.mocked(api.addTemplateSections).mockResolvedValue(
    answer({ seq: 4, placed: [], waiting: [], logged: null }),
  )
  vi.mocked(api.restoreReport).mockResolvedValue(held as never)
})

it('sends six chosen method ids in order', async () => {
  await openDialog()
  expect(api.reportTemplate).toHaveBeenCalledWith(TAKEN.id, TAKEN.revision)
  for (let row = 1; row <= 6; row += 1) await pick(row)
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  await waitFor(() =>
    expect(api.addTemplateSections).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      method_ids: IDS,
    }),
  )
})

it('opens the second method picker searched by its words with them selected', async () => {
  await openDialog()
  fireEvent.click(screen.getByRole('button', { name: /^Method 2:/ }))
  const field = (await screen.findByLabelText('Search the indicators')) as HTMLInputElement
  expect(field.value).toBe('water: Water use')
  await waitFor(() =>
    expect(api.searchMethods).toHaveBeenCalledWith('fixture', { query: 'water: Water use', limit: 25 }),
  )
  expect(field.selectionStart).toBe(0)
  expect(field.selectionEnd).toBe('water: Water use'.length)
  fireEvent.change(field, { target: { value: 'typed' } })
  const dialogs = screen.getAllByRole('dialog')
  fireEvent.keyDown(dialogs[dialogs.length - 1], { key: 'Escape' })
  await waitFor(() => expect(screen.queryByLabelText('Search the indicators')).toBeNull())
  fireEvent.click(screen.getByRole('button', { name: /^Method 2:/ }))
  expect(((await screen.findByLabelText('Search the indicators')) as HTMLInputElement).value).toBe('water: Water use')
})

it('selects the search words when the picker opens', async () => {
  const select = vi.spyOn(HTMLInputElement.prototype, 'select')
  await openDialog()
  fireEvent.click(screen.getByRole('button', { name: /^Method 2:/ }))
  await screen.findByLabelText('Search the indicators')
  expect(select).toHaveBeenCalled()
  select.mockRestore()
})

it('leaves out the sixth of six and sends five ids', async () => {
  await openDialog()
  for (let row = 1; row <= 6; row += 1) await pick(row)
  const sixth = screen.getByRole('button', { name: /^Method 6:/ }).closest('.grid') as HTMLElement
  fireEvent.click(within(sixth).getByRole('button', { name: 'Leave out' }))
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  await waitFor(() =>
    expect(api.addTemplateSections).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      method_ids: IDS.slice(0, 5),
    }),
  )
})

it('makes a gap when the second of three chosen methods is left out', async () => {
  await openDialog()
  for (let row = 1; row <= 3; row += 1) await pick(row)
  const second = screen.getByRole('button', { name: /^Method 2:/ }).closest('.grid') as HTMLElement
  fireEvent.click(within(second).getByRole('button', { name: 'Leave out' }))
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Choose method 2 first')
  expect(api.addTemplateSections).not.toHaveBeenCalled()
})

it('sends four ids where the fifth and sixth are left out', async () => {
  await openDialog()
  for (let row = 1; row <= 4; row += 1) await pick(row)
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  await waitFor(() =>
    expect(api.addTemplateSections).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      method_ids: IDS.slice(0, 4),
    }),
  )
})

it('refuses a gap before the last chosen method and writes nothing', async () => {
  await openDialog()
  await pick(1)
  await pick(3)
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Choose method 2 first')
  expect(api.addTemplateSections).not.toHaveBeenCalled()
})

it('shows the answer with Added titles, the Waiting names and every server line, with Undo', async () => {
  const stored = withEntries([
    ...STORED.value.document.outline.groups[0].entries,
    {
      kind: 'monte_carlo_entry',
      id: 'runs',
      title: '',
      width: 'full',
      show_as: 'chart',
      digits: 3,
      alias: '@base',
      draw: 'interval',
    },
    {
      kind: 'stage_inputs_entry',
      id: 'inputs',
      title: '',
      width: 'full',
      show_as: 'chart',
      digits: 3,
      alias: '@base',
      method_id: '@method1',
      top_n: 10,
      cutoff: 0.001,
    },
  ])
  const recorded = structuredClone(RECORDED_ANSWER)
  recorded.value.waiting = [
    ...recorded.value.waiting,
    { group_id: 'appendix', block_id: 'runs', title: '', waits_for: ['a finished Monte Carlo run'] },
    { group_id: 'appendix', block_id: 'inputs', title: '', waits_for: ['the stage it lists'] },
  ]
  vi.mocked(api.addTemplateSections).mockResolvedValue(recorded)
  await openDialog(baseReport(), stored)
  await pick(1)
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText('Added')).toBeInTheDocument()
  expect(screen.getByText('1 block')).toBeInTheDocument()
  expect(screen.getByText('Source list')).toBeInTheDocument()
  expect(screen.getByText('Waiting')).toBeInTheDocument()
  expect(screen.getByText('Water by stage')).toBeInTheDocument()
  expect(screen.getByText('method 2: water: Water use')).toBeInTheDocument()
  expect(screen.getByText('Monte Carlo run')).toBeInTheDocument()
  expect(screen.getByText('Stage inputs')).toBeInTheDocument()
  expect(screen.getByText('a finished Monte Carlo run')).toBeInTheDocument()
  expect(screen.getByText('the stage it lists')).toBeInTheDocument()
  expect(screen.queryByText(/waits for/i)).toBeNull()
})

it('offers Undo for the write and restores the seq before', async () => {
  vi.mocked(api.addTemplateSections).mockResolvedValue(RECORDED_ANSWER)
  renderAt(
    '/',
    <>
      <TemplateSectionsDialog report={baseReport()} template={TAKEN} />
      <UndoOffer reportId={held.value.document.id} />
    </>,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Add its sections\u2026' }))
  await screen.findAllByRole('button', { name: /^Method 1:/ })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  const offered = await screen.findByRole('button', { name: 'undo offered: added 1 block from the template Firm report base 4 seq 3', hidden: true })
  fireEvent.click(offered)
  await waitFor(() =>
    expect(api.restoreReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: 4,
      seq: 3,
    }),
  )
})

it('says every section the template can fill is here where nothing was added', async () => {
  const none = structuredClone(RECORDED_ANSWER)
  none.value = { ...none.value, seq: held.value.seq, placed: [], logged: null }
  vi.mocked(api.addTemplateSections).mockResolvedValue(none)
  await openDialog()
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText('Every section the template can fill is here')).toBeInTheDocument()
})

it('prints the refusal of a report with two references as it comes', async () => {
  const refused = 'the sources widget and lighter both have the role reference; one source is the base'
  vi.mocked(api.addTemplateSections).mockRejectedValue(
    new ApiError(400, { error: 'invalid', message: refused, details: {} }),
  )
  const copy = structuredClone(held.value)
  copy.sources[1].role = 'reference'
  await openDialog(copy)
  fireEvent.click(screen.getByRole('button', { name: /^Method 1:/ }))
  const field = await screen.findByLabelText('Search the indicators')
  expect(field).toBeEnabled()
  await waitFor(() =>
    expect(api.searchMethods).toHaveBeenCalledWith('fixture', { query: WORDS[0], limit: 25 }),
  )
  fireEvent.click(await screen.findByRole('button', { name: /^Indicator 1/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(refused)
})

it('takes the source of role reference, and the first where none names it', () => {
  const copy = structuredClone(held.value)
  expect(baseSource(copy)?.alias).toBe('widget')
  copy.sources[0].role = null
  copy.sources[2].role = 'reference'
  expect(baseSource(copy)?.alias).toBe('avoided')
  for (const source of copy.sources) source.role = null
  expect(baseSource(copy)?.alias).toBe('widget')
})

it('searches the database of the second of two sources where it alone names the role reference', async () => {
  const copy = structuredClone(held.value)
  copy.sources = [copy.sources[0], copy.sources[1]]
  copy.sources[0].role = null
  copy.sources[1].role = 'reference'
  const database = copy.sources[1].database
  if (database === null) throw new Error('the recorded source names no database')
  copy.sources[1].database = { ...database, name: 'second-base' }
  await openDialog(copy)
  fireEvent.click(screen.getByRole('button', { name: /^Method 1:/ }))
  expect(await screen.findByLabelText('Search the indicators')).toBeEnabled()
  await waitFor(() =>
    expect(api.searchMethods).toHaveBeenCalledWith('second-base', { query: WORDS[0], limit: 25 }),
  )
})

it('keeps the dialog no higher than the screen and scrolls inside it', async () => {
  await openDialog()
  expect(screen.getByRole('dialog')).toHaveClass('max-h-[calc(100dvh-2rem)]', 'overflow-y-auto')
})

it('says beside the off Add button that the page needs a name', async () => {
  useUi.setState({ person: null })
  await openDialog()
  expect(screen.getByRole('button', { name: 'Add' })).toBeDisabled()
  expect(screen.getByText('Add your name to the page to change a report.')).toBeInTheDocument()
})

it('says nothing of a name beside Add while the page has one', async () => {
  await openDialog()
  expect(screen.getByRole('button', { name: 'Add' })).toBeEnabled()
  expect(screen.queryByText('Add your name to the page to change a report.')).toBeNull()
})

it('closes on Escape and gives the focus back to its trigger', async () => {
  const { trigger } = await openDialog()
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' })
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(trigger).toHaveFocus()
})

it('draws the dialog and its answer with no axe violation', async () => {
  vi.mocked(api.addTemplateSections).mockResolvedValue(RECORDED_ANSWER)
  const { view } = await openDialog()
  await expectNoAxeViolations(view.container)
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  await screen.findByText('Waiting')
  await expectNoAxeViolations(view.container)
})
