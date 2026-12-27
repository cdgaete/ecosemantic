import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Link } from 'react-router-dom'
import { Screens } from '@/App'
import { ApiError, api } from '@/api/client'
import { useHeldStream } from '@/api/stream'
import type {
  Answer,
  BlockWidth,
  ContributionBlock,
  HydratedReport,
  HydratedImage,
  HydratedTable,
  ListedReport,
  MethodListing,
  NamedGroup,
  ParameterSpace,
  ReportAnswer,
  ReportBlock,
  ReportDocument,
  ReportLogEntry,
  ReportWritten,
  SectionItem,
  SystemCard,
  SystemRead,
} from '@/api/types'
import { useUi } from '@/store/ui'
import { FakeSource } from './fakeSource'
import parametersFixture from './fixtures/parameters.json'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import reportsDeleted from './fixtures/reports_deleted.json'
import searchMethods from './fixtures/search_methods.json'
import server from './fixtures/server.json'
import system from './fixtures/system.json'
import systems from './fixtures/systems.json'
import { renderAt } from './render'
import { resizePage } from './setup'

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
      version: vi.fn(),
      holding: vi.fn(),
      parameters: vi.fn(),
      createReport: vi.fn(),
      updateReport: vi.fn(),
      addReportGroup: vi.fn(),
      changeReportGroup: vi.fn(),
      removeReportGroup: vi.fn(),
      addReportBlock: vi.fn(),
      replaceReportBlock: vi.fn(),
      moveReportBlock: vi.fn(),
      removeReportBlock: vi.fn(),
      restoreReport: vi.fn(),
      system: vi.fn(),
      systems: vi.fn(),
      addReportSource: vi.fn(),
      changeReportSource: vi.fn(),
      removeReportSource: vi.fn(),
      rebaseReportSources: vi.fn(),
      uploadReportImage: vi.fn(),
      brand: vi.fn(async () => ({ name: 'Acme', primary: '#112233', accent: '#445566', logo: null })),
      reportTemplates: vi.fn(async () => ({ value: [], hint: null, view_url: null })),
    },
  }
})

const held = report as unknown as ReportAnswer
const listed = reports as Answer<ListedReport[]>
const deletedListed = reportsDeleted as Answer<ListedReport[]>
const id = held.value.document.id
const address = '/reports/' + id + '/edit'
const title = held.value.document.title
const section = held.value.sections[0]

function entry(seq: number): ReportLogEntry {
  return { seq, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'wrote the report' }
}

function numbered(document: ReportDocument): NamedGroup {
  const found = document.groups.find((group) => group.place === 'section')
  if (found === undefined) throw new Error('the recorded report holds no numbered group')
  return found
}

function written(document: ReportDocument, seq: number): ReportWritten<ReportDocument> {
  return { value: document, logged: entry(seq), view_url: null, hint: null }
}

function bar(): HTMLElement {
  return screen.getByRole('toolbar', { name: 'Edit view' })
}

function opens(name: string): void {
  fireEvent.pointerDown(screen.getByRole('button', { name }), { button: 0, ctrlKey: false })
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reports).mockImplementation(async (deleted = false) => (deleted ? deletedListed : listed))
  vi.mocked(api.report).mockResolvedValue(held)
  vi.mocked(api.searchMethods).mockResolvedValue(searchMethods as unknown as MethodListing)
  vi.mocked(api.system).mockResolvedValue(system as unknown as SystemRead)
  vi.mocked(api.systems).mockResolvedValue(systems as unknown as Answer<SystemCard[]>)
  vi.mocked(api.version).mockResolvedValue((system as unknown as SystemRead).value)
  vi.mocked(api.holding).mockResolvedValue({ avoided: [], stages: [], only_avoided: [], avoided_in: [], unstaged: false })
  vi.mocked(api.parameters).mockResolvedValue(parametersFixture as unknown as Answer<ParameterSpace>)
  vi.mocked(api.updateReport).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.brand).mockResolvedValue({ name: 'Acme', primary: '#112233', accent: '#445566', logo: null })
  vi.mocked(api.reportTemplates).mockResolvedValue({ value: [], hint: null, view_url: null })
  vi.mocked(api.changeReportGroup).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.removeReportGroup).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.removeReportBlock).mockResolvedValue(written(held.value.document, 2))
  vi.mocked(api.replaceReportBlock).mockImplementation(async (_report, _block, body) => ({
    value: { group_id: section.id, block: body.block, check: null },
    logged: entry(2),
    view_url: null,
    hint: null,
  }))
  vi.mocked(api.addReportBlock).mockImplementation(async (_report, body) => ({
    value: { group_id: body.group_id, block: body.block, check: null },
    logged: entry(2),
    view_url: null,
    hint: null,
  }))
})

function clickTableButton(blockId: string, name: string): void {
  const table = document.querySelector('[data-block="' + blockId + '"]') as HTMLElement
  const cell = within(table).getByRole('button', { name })
  fireEvent.mouseDown(cell)
  fireEvent.click(cell)
}

function keyboardPress(element: HTMLElement, key = 'Enter'): void {
  element.focus()
  expect(element).toHaveFocus()
  fireEvent.keyDown(element, { key })
  fireEvent.click(element)
  fireEvent.keyUp(element, { key })
}

function keyboardOpen(element: HTMLElement): void {
  element.focus()
  expect(element).toHaveFocus()
  fireEvent.keyDown(element, { key: 'Enter' })
}

function keyboardChoose(role: 'menuitem' | 'menuitemcheckbox', name: string): void {
  const item = screen.getByRole(role, { name })
  item.focus()
  expect(item).toHaveFocus()
  fireEvent.keyDown(item, { key: 'Enter' })
}

async function focusedCaption(): Promise<HTMLInputElement> {
  renderAt(address, <Screens />)
  fireEvent.click(await screen.findByText('Climate change of widget, by process'))
  expect(await screen.findByText('Contribution — split one score')).toBeInTheDocument()
  const caption = screen.getByLabelText('Caption') as HTMLInputElement
  fireEvent.focus(caption)
  fireEvent.select(caption)
  return caption
}

describe('the report edited where it stands', () => {
  it('opens the edit view on the document with its bar', async () => {
    renderAt(address, <Screens />)
    expect(await screen.findByText('Editing ' + title)).toBeInTheDocument()
    expect(within(bar()).getByRole('link', { name: 'Done' })).toHaveAttribute('href', '/reports/' + id)
    expect(screen.getByRole('heading', { level: 2, name: section.number + ' ' + section.title })).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Outline' })).getByText(section.number + ' ' + section.title)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: title })).toBeInTheDocument()
  })

  it('selects a block and applies its settings as one write', async () => {
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    expect(await screen.findByText('Contribution — split one score')).toBeInTheDocument()
    opens('Width')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'half' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    expect(api.replaceReportBlock).toHaveBeenCalledWith(id, 'processes', {
      actor: 'Carlos',
      base: held.value.seq,
      block: expect.objectContaining({ id: 'processes', kind: 'contribution', width: 'half' }),
    })
  })

  it('puts a figure clicked in another block table into the focused caption and keeps its block selected', async () => {
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    expect(await screen.findByText('Contribution — split one score')).toBeInTheDocument()
    const caption = screen.getByLabelText('Caption')
    fireEvent.focus(caption)
    fireEvent.select(caption)
    const table = document.querySelector('[data-block="scores"]') as HTMLElement
    const cell = await within(table).findByRole('button', { name: '4.16' })
    fireEvent.mouseDown(cell)
    fireEvent.click(cell)
    expect(caption).toHaveValue('{{score:widget:m_bff077f3bd}}')
    expect(screen.getByText('Contribution — split one score')).toBeInTheDocument()
  })

  it('puts a parameter value clicked into the focused caption', async () => {
    const caption = await focusedCaption()
    clickTableButton('parameters', '0.250')
    expect(caption).toHaveValue('{{param:widget:frame_mass}}')
  })

  it('puts a matrix cell clicked into the focused caption', async () => {
    const caption = await focusedCaption()
    clickTableButton('matrix', '1.67')
    expect(caption).toHaveValue('{{part:matrix:m_bff077f3bd:frame_production}}')
  })

  it('puts a matrix total clicked into the focused caption', async () => {
    const caption = await focusedCaption()
    clickTableButton('matrix', '4.16')
    expect(caption).toHaveValue('{{total:matrix:m_bff077f3bd}}')
  })

  it('puts a run median clicked into the focused caption', async () => {
    const shown = structuredClone(held)
    const spread = shown.value.sections[0].items.find((item) => item.id === 'spread')
    if (spread === undefined) throw new Error('the recorded report holds no spread block')
    spread.table = true
    vi.mocked(api.report).mockResolvedValue(shown)
    const caption = await focusedCaption()
    clickTableButton('spread', '4.14')
    expect(caption).toHaveValue('{{run:spread:m_bff077f3bd:median}}')
  })

  it('opens the report sources in the side panel from the bar', async () => {
    renderAt(address, <Screens />)
    await screen.findByText('Editing ' + title)
    fireEvent.click(within(bar()).getByRole('button', { name: 'Sources (4)' }))
    const panel = await screen.findByRole('region', { name: 'Settings' })
    for (const source of held.value.sources) expect(within(panel).getAllByText(source.short_hash).length).toBeGreaterThan(0)
    expect(within(panel).getAllByRole('button', { name: 'Apply' })).toHaveLength(held.value.sources.length)
    expect(within(panel).getAllByRole('button', { name: 'Remove' })).toHaveLength(held.value.sources.length)
  })

  it('duplicates a block after it under a fresh id', async () => {
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    fireEvent.click(await screen.findByRole('button', { name: 'Duplicate' }))
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(body).toMatchObject({
      actor: 'Carlos',
      base: held.value.seq,
      group_id: section.id,
      position: 6,
      block: { kind: 'contribution', alias: 'widget', method_id: 'm_bff077f3bd', width: 'full' },
    })
    expect(body.block.id).toMatch(/^b_/)
  })

  it('removes a block at once and offers Undo in the toast and the bar', async () => {
    renderAt(address, <Screens />)
    expect(within(await screen.findByRole('toolbar', { name: 'Edit view' })).getByRole('button', { name: 'Undo' })).toBeDisabled()
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    await waitFor(() => expect(api.removeReportBlock).toHaveBeenCalledWith(id, 'processes', { actor: 'Carlos', base: held.value.seq }))
    expect(await screen.findByText('Removed Climate change of widget, by process from section 1 Findings')).toBeInTheDocument()
    await waitFor(() => expect(within(bar()).getByRole('button', { name: 'Undo' })).toBeEnabled())
    const inToast = screen.getAllByRole('button', { name: 'Undo' }).filter((button) => !bar().contains(button))
    expect(inToast).toHaveLength(1)
    fireEvent.click(inToast[0])
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(id, { actor: 'Carlos', base: 2, seq: 1 }))
    fireEvent.click(await screen.findByText('Scores of each source'))
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(api.removeReportBlock).toHaveBeenCalledWith(id, 'scores', { actor: 'Carlos', base: held.value.seq }))
    await waitFor(() => expect(within(bar()).getByRole('button', { name: 'Undo' })).toBeEnabled())
    fireEvent.click(within(bar()).getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledTimes(2))
    expect(api.restoreReport).toHaveBeenLastCalledWith(id, { actor: 'Carlos', base: 2, seq: 1 })
  })

  it('names a removed block with no caption by its printed title, never its raw one', async () => {
    const raw = 'Total {{score:widget:m_bff077f3bd}}'
    const printed = 'Total 4.16 kg CO2-Eq'
    const shown = structuredClone(held) as ReportAnswer
    const documentBlock = shown.value.document.groups.flatMap((group) => group.blocks).find((one) => one.id === 'read')
    if (documentBlock === undefined) throw new Error('the fixture holds no read block')
    documentBlock.title = raw
    shown.value.blocks = { ...shown.value.blocks, read: { ...shown.value.blocks.read, title: printed } }
    const item = shown.value.sections.flatMap((one) => one.items).find((one) => one.id === 'read')
    if (item === undefined) throw new Error('the fixture holds no read item')
    item.caption = ''
    vi.mocked(api.report).mockResolvedValue(shown)
    renderAt(address, <Screens />)
    await waitFor(() => expect(document.querySelector('[data-block="read"]')).not.toBeNull())
    fireEvent.click(document.querySelector('[data-block="read"]') as HTMLElement)
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    await waitFor(() =>
      expect(api.removeReportBlock).toHaveBeenCalledWith(id, 'read', { actor: 'Carlos', base: held.value.seq }),
    )
    expect(await screen.findByText('Removed ' + printed + ' from section 1 Findings')).toBeInTheDocument()
    expect(screen.queryByText(/Total \{\{score/)).toBeNull()
  })

  it('removes a section of every block at once and brings them back with Undo', async () => {
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByRole('heading', { level: 2, name: section.number + ' ' + section.title }))
    expect(await screen.findByLabelText('Title of the section')).toHaveValue(section.title)
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(api.removeReportGroup).toHaveBeenCalledWith(id, section.id, { actor: 'Carlos', base: held.value.seq }))
    expect(await screen.findByText('Removed section ' + section.number + ' ' + section.title + ' and its 11 blocks')).toBeInTheDocument()
    await waitFor(() => expect(within(bar()).getByRole('button', { name: 'Undo' })).toBeEnabled())
    fireEvent.click(within(bar()).getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(id, { actor: 'Carlos', base: 2, seq: 1 }))
  })

  it('places a new comparison where + was pressed once its settings are whole', async () => {
    renderAt(address, <Screens />)
    const slots = await screen.findAllByRole('button', { name: '+ add a block' })
    const opening = held.value.opening
    const openingSlots = opening === null ? 0 : opening.items.length + 1
    expect(slots).toHaveLength(openingSlots + section.items.length + 1)
    fireEvent.pointerDown(slots[openingSlots + 2], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Comparison table — sources × indicators' }))
    expect(await screen.findByText('New Comparison table — sources × indicators')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Indicator' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Search the indicators'), { target: { value: 'climate' } })
    fireEvent.click(await within(dialog).findByRole('button', { name: /Climate change/ }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(body).toMatchObject({
      actor: 'Carlos',
      base: held.value.seq,
      group_id: section.id,
      position: 2,
      block: { kind: 'comparison_matrix', aliases: ['widget'], method_ids: ['m_bff077f3bd'] },
    })
    expect(body.block.id).toMatch(/^b_/)
  })

  it('places a new results-by-stage matrix where + was pressed once its settings are whole', async () => {
    renderAt(address, <Screens />)
    const slots = await screen.findAllByRole('button', { name: '+ add a block' })
    const opening = held.value.opening
    const openingSlots = opening === null ? 0 : opening.items.length + 1
    fireEvent.pointerDown(slots[openingSlots + 2], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Results by stage — indicators × stages' }))
    expect(await screen.findByText('New Results by stage — indicators × stages')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Indicators' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Search the indicators'), { target: { value: 'climate' } })
    fireEvent.click(await within(dialog).findByRole('button', { name: /Climate change/ }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(body).toMatchObject({
      actor: 'Carlos',
      base: held.value.seq,
      group_id: section.id,
      position: 2,
      block: {
        kind: 'stage_matrix',
        alias: 'widget',
        method_ids: ['m_bff077f3bd'],
        stages: null,
        labels: {},
        total: true,
        width: 'full',
      },
    })
    expect(body.block.id).toMatch(/^b_/)
  })

  it('places a new parameter table where + was pressed once its settings are whole', async () => {
    renderAt(address, <Screens />)
    const slots = await screen.findAllByRole('button', { name: '+ add a block' })
    const opening = held.value.opening
    const openingSlots = opening === null ? 0 : opening.items.length + 1
    fireEvent.pointerDown(slots[openingSlots + 2], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Parameters — what the model assumes' }))
    expect(await screen.findByText('New Parameters — what the model assumes')).toBeInTheDocument()
    opens('Which')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'With a distribution' }))
    opens('Figures')
    fireEvent.click(await screen.findByRole('menuitem', { name: '4' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(body).toMatchObject({
      actor: 'Carlos',
      base: held.value.seq,
      group_id: section.id,
      position: 2,
      block: {
        kind: 'parameter_table',
        alias: 'widget',
        names: null,
        only: 'uncertain',
        labels: {},
        digits: 4,
        width: 'full',
      },
    })
    expect(body.block.id).toMatch(/^b_/)
  })

  it('adds a matrix, sets it and applies it with the keyboard alone', async () => {
    vi.mocked(api.holding).mockResolvedValue({ avoided: [], stages: ['A1-A3', 'C4'], only_avoided: [], avoided_in: [], unstaged: false })
    renderAt(address, <Screens />)
    const slots = await screen.findAllByRole('button', { name: '+ add a block' })
    const opening = held.value.opening
    const openingSlots = opening === null ? 0 : opening.items.length + 1
    keyboardOpen(slots[openingSlots + 2])
    keyboardChoose('menuitem', 'Results by stage — indicators × stages')
    expect(await screen.findByText('New Results by stage — indicators × stages')).toBeInTheDocument()
    keyboardPress(screen.getByRole('button', { name: 'Indicators' }))
    const dialog = await screen.findByRole('dialog')
    const filter = within(dialog).getByLabelText('Search the indicators')
    filter.focus()
    expect(filter).toHaveFocus()
    fireEvent.change(filter, { target: { value: 'climate' } })
    const hit = await within(dialog).findByRole('button', { name: /Climate change/ })
    keyboardPress(hit)
    const short = screen.getByLabelText('Climate change')
    short.focus()
    expect(short).toHaveFocus()
    fireEvent.change(short, { target: { value: 'GWP' } })
    keyboardPress(screen.getByRole('checkbox', { name: 'Every stage of the model' }), ' ')
    await waitFor(() => expect(screen.getByRole('button', { name: /^Stages(: |$)/ })).toBeEnabled())
    keyboardOpen(screen.getByRole('button', { name: /^Stages(: |$)/ }))
    keyboardChoose('menuitemcheckbox', 'A1-A3')
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    keyboardPress(screen.getByRole('switch', { name: 'Total' }), ' ')
    keyboardOpen(screen.getByRole('button', { name: 'Figures' }))
    keyboardChoose('menuitem', '2')
    keyboardPress(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(body.block).toMatchObject({
      kind: 'stage_matrix',
      alias: 'widget',
      method_ids: ['m_bff077f3bd'],
      stages: ['A1-A3'],
      labels: { m_bff077f3bd: 'GWP' },
      total: false,
      digits: 2,
    })
  })

  it('keeps a refused new block on screen with its message', async () => {
    vi.mocked(api.addReportBlock).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message: 'the indicator is not on the source database', details: {} }),
    )
    renderAt(address, <Screens />)
    fireEvent.pointerDown((await screen.findAllByRole('button', { name: '+ add a block' }))[0], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Sources table' }))
    expect(await screen.findByText('New Sources table')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await screen.findByText('the indicator is not on the source database')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply' })).toBeInTheDocument()
    expect(screen.getByText('New Sources table')).toBeInTheDocument()
  })

  it('renames a section and the report in the side panel', async () => {
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByRole('heading', { level: 2, name: section.number + ' ' + section.title }))
    fireEvent.change(await screen.findByLabelText('Title of the section'), { target: { value: 'Results' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() =>
      expect(api.changeReportGroup).toHaveBeenCalledWith(id, section.id, {
        actor: 'Carlos',
        base: held.value.seq,
        title: 'Results',
        description: section.description,
      }),
    )
    fireEvent.click(screen.getByRole('heading', { level: 1, name: title }))
    fireEvent.change(await screen.findByLabelText('Title of the report'), { target: { value: 'Widget study two' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() =>
      expect(api.updateReport).toHaveBeenCalledWith(id, {
        actor: 'Carlos',
        base: held.value.seq,
        title: 'Widget study two',
        description: held.value.document.description,
      }),
    )
  })

  it('adds a section at the foot of the document and opens its settings', async () => {
    vi.mocked(api.addReportGroup).mockImplementation(async (_report, body) => {
      const document = structuredClone(held.value.document)
      document.groups = [...document.groups, body.group]
      vi.mocked(api.report).mockResolvedValue({
        ...held,
        value: {
          ...held.value,
          document,
          sections: [...held.value.sections, { id: body.group.id, number: '2', appendix: false, title: body.group.title, description: '', items: [] }],
        },
      })
      return written(document, 2)
    })
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByRole('button', { name: '+ add a section' }))
    await waitFor(() => expect(api.addReportGroup).toHaveBeenCalled())
    const [, body] = vi.mocked(api.addReportGroup).mock.calls[0]
    expect(body).toMatchObject({ actor: 'Carlos', base: held.value.seq, group: { title: 'New section', description: '', blocks: [] } })
    expect(body.group.id).toMatch(/^g_/)
    expect(await screen.findByLabelText('Title of the section')).toHaveValue('New section')
  })

  it('sends the person to History when Undo meets a later write', async () => {
    vi.mocked(api.restoreReport).mockRejectedValue(
      new ApiError(409, { error: 'conflict', message: 'report ' + id + ' changed since it was read; read it again', details: {} }),
    )
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(api.removeReportBlock).toHaveBeenCalled())
    await waitFor(() => expect(within(bar()).getByRole('button', { name: 'Undo' })).toBeEnabled())
    fireEvent.click(within(bar()).getByRole('button', { name: 'Undo' }))
    expect(await screen.findByText(/changed since it was read/)).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'Report history – ' + title })).toBeInTheDocument()
  })

  it('says the report changed since it was read, reads it again and keeps the draft', async () => {
    vi.mocked(api.changeReportGroup).mockRejectedValue(
      new ApiError(409, { error: 'conflict', message: 'report ' + id + ' changed since it was read; read it again', details: {} }),
    )
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByRole('heading', { level: 2, name: section.number + ' ' + section.title }))
    fireEvent.change(await screen.findByLabelText('Title of the section'), { target: { value: 'Results' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await screen.findByText(/changed since it was read/)).toBeInTheDocument()
    await waitFor(() => expect(vi.mocked(api.report).mock.calls.length).toBeGreaterThan(1))
    expect(screen.getByLabelText('Title of the section')).toHaveValue('Results')
  })

  it('withdraws the Undo once the person writes again', async () => {
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    expect(await screen.findByText('Removed Climate change of widget, by process from section 1 Findings')).toBeInTheDocument()
    fireEvent.click(await screen.findByRole('heading', { level: 2, name: section.number + ' ' + section.title }))
    fireEvent.change(await screen.findByLabelText('Title of the section'), { target: { value: 'Results' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportGroup).toHaveBeenCalled())
    await waitFor(() => expect(screen.queryByText(/^Removed /)).toBeNull())
    await waitFor(() => expect(within(bar()).getByRole('button', { name: 'Undo' })).toBeDisabled())
  })

  it('folds the outline and opens the settings in a sheet below 1024 px', async () => {
    resizePage(700)
    renderAt(address, <Screens />)
    expect(await screen.findByRole('button', { name: 'Outline' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Outline' })).toBeNull()
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    const sheet = await screen.findByRole('dialog')
    expect(within(sheet).getByText('Contribution — split one score')).toBeInTheDocument()
    resizePage(1024)
  })
})

describe('a report deleted while it is open', () => {
  const gone: Answer<ListedReport[]> = {
    ...deletedListed,
    value: [{ ...deletedListed.value[0], id, title }],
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

  it('follows a deletion of the report it is open on, and offers Restore', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    expect(await screen.findByText('Editing ' + title)).toBeInTheDocument()
    vi.mocked(api.report).mockRejectedValue(
      new ApiError(404, { error: 'not_found', message: 'report ' + id + ' is deleted; restore_report brings it back', details: {} }),
    )
    act(() => FakeSource.instances[0].emit('report', { kind: 'report', product_system_id: null, report_id: id }))
    await act(() => new Promise(requestAnimationFrame))
    expect(await screen.findByText('This report is deleted.')).toBeInTheDocument()
    vi.mocked(api.report).mockResolvedValue(held)
    fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(id, { actor: 'Carlos', base: 2 }))
    expect(await screen.findByText('Editing ' + title)).toBeInTheDocument()
  })
})

function blockIn(value: HydratedReport, blockId: string): ReportBlock {
  for (const group of value.document.groups) for (const block of group.blocks) if (block.id === blockId) return block
  throw new Error('the report holds no block ' + blockId)
}

describe('a write an agent makes while the person edits', () => {
  let next = held.value.seq + 1

  function Held() {
    useHeldStream()
    return null
  }

  async function agentWrites(change: (value: HydratedReport) => void): Promise<void> {
    const answer = structuredClone(held) as ReportAnswer
    answer.value.seq = next
    next += 1
    change(answer.value)
    vi.mocked(api.report).mockResolvedValue(answer)
    act(() => FakeSource.instances[0].emit('report', { kind: 'report', product_system_id: null, report_id: id }))
    await act(() => new Promise(requestAnimationFrame))
  }

  beforeEach(() => {
    FakeSource.instances = []
    vi.stubGlobal('EventSource', FakeSource)
    next = held.value.seq + 1
  })
  afterEach(() => vi.unstubAllGlobals())

  it('follows the agent into a section and a source the person has not touched', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByRole('heading', { level: 2, name: section.number + ' ' + section.title }))
    expect(await screen.findByLabelText('Title of the section')).toHaveValue(section.title)
    await agentWrites((value) => {
      value.document.groups[0].title = 'Outcomes'
      value.sections[0].title = 'Outcomes'
    })
    await waitFor(() => expect(screen.getByLabelText('Title of the section')).toHaveValue('Outcomes'))
    expect(screen.queryByText('This section changed while you edited it')).toBeNull()
    fireEvent.click(within(bar()).getByRole('button', { name: 'Sources (4)' }))
    const alias = held.value.sources[0].alias
    expect(await screen.findByLabelText('Quantity of ' + alias)).toHaveValue(held.value.sources[0].quantity)
    await agentWrites((value) => {
      value.sources[0].quantity = 2
    })
    await waitFor(() => expect(screen.getByLabelText('Quantity of ' + alias)).toHaveValue(2))
    expect(screen.queryByText('This source changed while you edited it')).toBeNull()
  })

  it('offers the person their section title or the agents, and writes theirs at the new seq', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByRole('heading', { level: 2, name: section.number + ' ' + section.title }))
    fireEvent.change(await screen.findByLabelText('Title of the section'), { target: { value: 'Results' } })
    await agentWrites((value) => {
      value.document.groups[0].title = 'Outcomes'
      value.sections[0].title = 'Outcomes'
    })
    expect(await screen.findByText('This section changed while you edited it')).toBeInTheDocument()
    expect(screen.getByLabelText('Title of the section')).toHaveValue('Results')
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Take the current one' }))
    expect(screen.getByLabelText('Title of the section')).toHaveValue('Outcomes')
    expect(screen.queryByText('This section changed while you edited it')).toBeNull()
    fireEvent.change(screen.getByLabelText('Title of the section'), { target: { value: 'Results' } })
    await agentWrites((value) => {
      value.document.groups[0].title = 'Findings and outcomes'
      value.sections[0].title = 'Findings and outcomes'
    })
    expect(await screen.findByText('This section changed while you edited it')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Keep mine' }))
    expect(screen.queryByText('This section changed while you edited it')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.changeReportGroup).toHaveBeenCalledTimes(1))
    expect(api.changeReportGroup).toHaveBeenCalledWith(id, section.id, {
      actor: 'Carlos',
      base: next - 1,
      title: 'Results',
      description: section.description,
    })
  })

  it('offers the person their source quantity or the agents', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(within(await screen.findByRole('toolbar', { name: 'Edit view' })).getByRole('button', { name: 'Sources (4)' }))
    const alias = held.value.sources[0].alias
    const quantity = await screen.findByLabelText('Quantity of ' + alias)
    fireEvent.change(quantity, { target: { value: '3' } })
    await agentWrites((value) => {
      value.sources[0].quantity = 2
    })
    expect(await screen.findByText('This source changed while you edited it')).toBeInTheDocument()
    expect(screen.getByLabelText('Quantity of ' + alias)).toHaveValue(3)
    fireEvent.click(screen.getByRole('button', { name: 'Take the current one' }))
    expect(screen.getByLabelText('Quantity of ' + alias)).toHaveValue(2)
  })

  it('offers the person their report title or the agents', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByRole('heading', { level: 1, name: title }))
    fireEvent.change(await screen.findByLabelText('Title of the report'), { target: { value: 'Widget study two' } })
    await agentWrites((value) => {
      value.document.description = 'A study of the widget.'
    })
    expect(await screen.findByText('This report changed while you edited it')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Keep mine' }))
    expect(screen.queryByText('This report changed while you edited it')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReport).toHaveBeenCalledTimes(1))
    expect(api.updateReport).toHaveBeenCalledWith(id, {
      actor: 'Carlos',
      base: next - 1,
      title: 'Widget study two',
      description: 'A study of the widget.',
    })
  })

  it('follows the agent into a block the person has not touched', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    expect(await screen.findByRole('button', { name: 'Width' })).toHaveTextContent('full')
    await agentWrites((value) => {
      ;(blockIn(value, 'processes') as ContributionBlock).width = 'half'
    })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Width' })).toHaveTextContent('half'))
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
  })

  it('offers the person their width or the agents on the block they edit', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    opens('Width')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'half' }))
    await agentWrites((value) => {
      blockIn(value, 'processes').title = 'Climate change of widget, by stage'
    })
    expect(await screen.findByText('This block changed while you edited it')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Width' })).toHaveTextContent('half')
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Take the current one' }))
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
    expect(screen.getByRole('button', { name: 'Width' })).toHaveTextContent('full')
    expect(screen.getByLabelText('Caption')).toHaveValue('Climate change of widget, by stage')
  })

  it('applies the persons width at the seq the agent wrote when they keep theirs', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    opens('Width')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'half' }))
    await agentWrites((value) => {
      blockIn(value, 'processes').title = 'Climate change of widget, by stage'
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Keep mine' }))
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
    expect(screen.getByRole('button', { name: 'Width' })).toHaveTextContent('half')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    expect(api.replaceReportBlock).toHaveBeenCalledWith(id, 'processes', {
      actor: 'Carlos',
      base: next - 1,
      block: expect.objectContaining({ id: 'processes', kind: 'contribution', width: 'half' }),
    })
  })

  it('shows no notice for the version that holds the width the person applied', async () => {
    function holds(width: BlockWidth): number {
      const answer = structuredClone(held) as ReportAnswer
      answer.value.seq = next
      next += 1
      ;(blockIn(answer.value, 'processes') as ContributionBlock).width = width
      vi.mocked(api.report).mockResolvedValue(answer)
      return answer.value.seq
    }
    vi.mocked(api.replaceReportBlock).mockImplementation(async (_report, _block, body) => {
      const seq = holds((body.block as ContributionBlock).width)
      return { value: { group_id: section.id, block: body.block, check: null }, logged: entry(seq), view_url: null, hint: null }
    })
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    opens('Width')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'half' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Width' })).toHaveTextContent('half'))
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
  })

  it('places a block the agent removed again, under its own id where it stood', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    opens('Width')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'half' }))
    await agentWrites((value) => {
      numbered(value.document).blocks = numbered(value.document).blocks.filter((block) => block.id !== 'processes')
      value.sections[0].items = value.sections[0].items.filter((item) => item.id !== 'processes')
    })
    expect(await screen.findByText('This block was removed while you edited it')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Place mine again' }))
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(body).toMatchObject({ actor: 'Carlos', base: next - 1, group_id: section.id, position: 5 })
    expect(body.block).toMatchObject({ id: 'processes', kind: 'contribution', width: 'half' })
  })

  it('discards a block the agent removed and asks for nothing', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    opens('Width')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'half' }))
    await agentWrites((value) => {
      numbered(value.document).blocks = numbered(value.document).blocks.filter((block) => block.id !== 'processes')
      value.sections[0].items = value.sections[0].items.filter((item) => item.id !== 'processes')
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Discard' }))
    expect(await screen.findByText('Select a block, a section or the report to change it.')).toBeInTheDocument()
    expect(api.addReportBlock).not.toHaveBeenCalled()
  })

  it('offers only Discard when the section the removed block stood in is gone', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    fireEvent.click(await screen.findByText('Climate change of widget, by process'))
    opens('Width')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'half' }))
    await agentWrites((value) => {
      value.document.groups = []
      value.sections = []
    })
    expect(await screen.findByText('This block was removed while you edited it')).toBeInTheDocument()
    expect(await screen.findByText('Its section was removed')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Place mine again' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
    expect(api.addReportBlock).not.toHaveBeenCalled()
  })

  it('draws the gap and the engine reason open, with no Details to open', async () => {
    const gap = 'This figure has nothing to show.'
    const reason = 'the block answers no row'
    const item: SectionItem = {
      id: 'study',
      number: '2.1',
      label: 'figure',
      caption: 'Monte Carlo spread of widget',
      footnote: null,
      chart: null,
      table: false,
      width: 'full',
      gap,
      layout: null,
    }
    const block: HydratedTable = {
      form: 'table',
      kind: 'sensitivity',
      id: 'study',
      title: 'Monte Carlo spread of widget',
      state: 'unavailable',
      causes: ['no_rows'],
      reason,
      method_id: null,
      total: null,
      columns: [],
      rows: [],
      missing: [],
      notes: [],
      lead: [],
      listed: [],
      drawn: [],
      unprinted: [],
      separate: [],
    }
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        blocks: { ...held.value.blocks, study: block },
        sections: [{ id: 'uncertainty', number: '2', appendix: false, title: 'Uncertainty', description: '', items: [item] }],
        check: { ...held.value.check, passed: false },
      },
    })
    renderAt(address, <Screens />)
    const drawn = (await screen.findByText(gap)).closest('[data-block]') as HTMLElement
    expect(within(drawn).getByText(reason)).toBeInTheDocument()
    expect(within(drawn).queryByRole('button', { name: 'Details' })).toBeNull()
  })
})

function withoutOpening(): HydratedReport {
  const copy = structuredClone(held.value)
  copy.document.groups = copy.document.groups.filter((group) => group.place !== 'opening')
  copy.opening = null
  return copy
}

function awaitingPhoto(): HydratedReport {
  const copy = structuredClone(held.value)
  copy.blocks.photo = { ...(copy.blocks.photo as HydratedImage), awaiting: true, image: null }
  return copy
}

describe('the opening of a report being edited', () => {
  it('adds a headline, a model and an image to a report that holds no opening', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: withoutOpening() })
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByRole('button', { name: 'Add an opening' }))
    await waitFor(() => expect(api.addReportGroup).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportGroup).mock.calls[0]
    expect(body).toMatchObject({
      actor: 'Carlos',
      base: held.value.seq,
      group: { title: 'Opening', description: '', place: 'opening' },
    })
    expect(body.group.id).toMatch(/^g_/)
    expect(body.position).toBeUndefined()
    const blocks = body.group.blocks
    expect(blocks).toHaveLength(3)
    expect(blocks.map((block) => block.kind)).toEqual(['key_result', 'model_graph', 'product_image'])
    expect(blocks[0]).toMatchObject({ alias: 'widget', method_id: 'm_bff077f3bd', per: null, facts: [] })
    expect(blocks[1]).toMatchObject({ alias: 'widget', method_id: 'm_bff077f3bd' })
    expect(blocks[2]).toMatchObject({ alt: 'widget', credit: '' })
    for (const block of blocks) expect(block.id).toMatch(/^b_/)
  })

  it('reads the second of two sources where it alone holds the role reference', async () => {
    const report = withoutOpening()
    report.sources = [report.sources[0], report.sources[1]]
    report.sources[0].role = null
    report.sources[1].role = 'reference'
    vi.mocked(api.report).mockResolvedValue({ ...held, value: report })
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByRole('button', { name: 'Add an opening' }))
    await waitFor(() => expect(api.addReportGroup).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.addReportGroup).mock.calls[0]
    expect(body.group.blocks[0]).toMatchObject({ alias: 'lighter' })
    expect(body.group.blocks[1]).toMatchObject({ alias: 'lighter' })
    expect(body.group.blocks[2]).toMatchObject({ alt: 'lighter' })
  })

  it('offers no second opening to a report that holds one', async () => {
    renderAt(address, <Screens />)
    await screen.findByText('Editing ' + title)
    expect(screen.queryByRole('button', { name: 'Add an opening' })).toBeNull()
  })

  it('refuses an opening to a report that pins no source, naming why', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: { ...withoutOpening(), sources: [] } })
    renderAt(address, <Screens />)
    expect(await screen.findByRole('button', { name: 'Add an opening' })).toBeDisabled()
    expect(screen.getByText('The report pins no source.')).toBeInTheDocument()
    expect(api.addReportGroup).not.toHaveBeenCalled()
  })

  it('refuses an opening to a report that names no indicator, naming why', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: { ...withoutOpening(), methods: [] } })
    renderAt(address, <Screens />)
    expect(await screen.findByRole('button', { name: 'Add an opening' })).toBeDisabled()
    expect(screen.getByText('The report names no indicator.')).toBeInTheDocument()
  })

  it('offers the three opening kinds in the kind picker', async () => {
    renderAt(address, <Screens />)
    fireEvent.pointerDown((await screen.findAllByRole('button', { name: '+ add a block' }))[0], { button: 0, ctrlKey: false })
    const offered = (await screen.findAllByRole('menuitem')).map((item) => item.textContent)
    expect(offered).toEqual(expect.arrayContaining(['Headline result', 'Model by stage', 'Product image']))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Headline result' }))
    expect(await screen.findByText('New Headline result')).toBeInTheDocument()
  })

  it('starts a new headline on the first source with no method chosen', async () => {
    renderAt(address, <Screens />)
    fireEvent.pointerDown((await screen.findAllByRole('button', { name: '+ add a block' }))[0], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Headline result' }))
    expect(await screen.findByText('New Headline result')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('starts a new difference with the first source as base, no other source and no method', async () => {
    renderAt(address, <Screens />)
    fireEvent.pointerDown((await screen.findAllByRole('button', { name: '+ add a block' }))[0], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Difference — what separates two cases' }))
    expect(await screen.findByText('New Difference — what separates two cases')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Indicator' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Search the indicators'), { target: { value: 'climate' } })
    fireEvent.click(await within(dialog).findByRole('button', { name: /Climate change/ }))
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('stands the frame with Upload image while the block awaits one, naming what it takes', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: awaitingPhoto() })
    renderAt(address, <Screens />)
    expect(await screen.findByLabelText('Upload image')).toHaveAttribute('accept', 'image/png,image/jpeg')
    expect(screen.getByText('A PNG or a JPEG of at most 10 MB.')).toBeInTheDocument()
  })

  it('posts the image of a block with the base on screen', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: awaitingPhoto() })
    vi.mocked(api.uploadReportImage).mockResolvedValue(written(held.value.document, 2))
    renderAt(address, <Screens />)
    const file = new File(['a png'], 'widget.png', { type: 'image/png' })
    fireEvent.change(await screen.findByLabelText('Upload image'), { target: { files: [file] } })
    await waitFor(() =>
      expect(api.uploadReportImage).toHaveBeenCalledWith(id, 'photo', file, { base: held.value.seq, actor: 'Carlos' }),
    )
  })

  it('keeps the words the server refused an upload with beside it', async () => {
    vi.mocked(api.report).mockResolvedValue({ ...held, value: awaitingPhoto() })
    vi.mocked(api.uploadReportImage).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message: 'the image is not a PNG or a JPEG', details: {} }),
    )
    renderAt(address, <Screens />)
    const file = new File(['a gif'], 'widget.gif', { type: 'image/gif' })
    fireEvent.change(await screen.findByLabelText('Upload image'), { target: { files: [file] } })
    expect(await screen.findByRole('alert')).toHaveTextContent('the image is not a PNG or a JPEG')
  })

  it('opens the Look and cover panel from the edit bar and reads no word Template', async () => {
    renderAt(address, <Screens />)
    const button = await screen.findByRole('button', { name: 'Look and cover' })
    fireEvent.click(button)
    const panel = await screen.findByRole('region', { name: 'Look and cover' })
    expect(within(panel).getByText('Look and cover')).toBeInTheDocument()
    expect(await screen.findByLabelText('Look')).toBeInTheDocument()
    expect(screen.queryAllByText(/Template/)).toEqual([])
  })

  it('gives each report its own look and cover draft, with Apply off on the report opened', async () => {
    const otherId = 'other-report'
    const other: ReportAnswer = {
      ...held,
      value: {
        ...held.value,
        document: {
          ...held.value.document,
          id: otherId,
          title: 'Other study',
          cover: { ...held.value.document.cover, client: 'Other client' },
        },
      },
    }
    vi.mocked(api.report).mockImplementation(async (wanted) => (wanted === id ? held : other))
    renderAt(
      address,
      <>
        <Screens />
        <Link to={'/reports/' + id + '/edit'}>A</Link>
        <Link to={'/reports/' + otherId + '/edit'}>B</Link>
      </>,
    )
    fireEvent.click(await screen.findByRole('link', { name: 'B' }))
    await screen.findByText('Editing Other study')
    fireEvent.click(screen.getByRole('link', { name: 'A' }))
    await screen.findByText('Editing ' + title)
    fireEvent.click(await screen.findByRole('button', { name: 'Look and cover' }))
    fireEvent.change(await screen.findByLabelText('Client'), { target: { value: 'Typed on A' } })
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
    fireEvent.click(screen.getByRole('link', { name: 'B' }))
    await screen.findByText('Editing Other study')
    fireEvent.click(screen.getByRole('button', { name: 'Look and cover' }))
    expect(await screen.findByLabelText('Client')).toHaveValue('Other client')
    fireEvent.click(screen.getByRole('link', { name: 'A' }))
    await screen.findByText('Editing ' + title)
    fireEvent.click(screen.getByRole('button', { name: 'Look and cover' }))
    expect(await screen.findByLabelText('Client')).toHaveValue('')
  })

  it('offers Save as a template in the edit bar and opens its dialog', async () => {
    renderAt(address, <Screens />)
    fireEvent.click(await screen.findByRole('button', { name: 'Save as a template…' }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toBeInTheDocument()
  })

  it('gives Save as a template the control shape and marks the pressed edit bar button with dark text on accent', async () => {
    renderAt(address, <Screens />)
    const save = await screen.findByRole('button', { name: 'Save as a template…' })
    expect(save.className).toBe('rounded-sm border px-1.5 py-0.5 text-xs disabled:opacity-50')
    const sources = screen.getByRole('button', { name: /^Sources/ })
    const look = screen.getByRole('button', { name: 'Look and cover' })
    expect(sources).not.toHaveClass('text-accent-foreground')
    fireEvent.click(sources)
    expect(sources).toHaveClass('bg-accent', 'text-accent-foreground')
    expect(look).not.toHaveClass('text-accent-foreground')
    fireEvent.click(look)
    expect(look).toHaveClass('bg-accent', 'text-accent-foreground')
    expect(sources).not.toHaveClass('text-accent-foreground')
  })
})
