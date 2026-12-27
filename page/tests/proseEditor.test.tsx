import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Screens } from '@/App'
import { ApiError, api } from '@/api/client'
import { useHeldStream } from '@/api/stream'
import type {
  Answer,
  HydratedNarrative,
  HydratedReport,
  ListedReport,
  MethodListing,
  NarrativeBlock,
  NamedGroup,
  ReportDocument,
  ReportLogEntry,
  ReportWritten,
  SystemCard,
  SystemRead,
  ReportAnswer,
} from '@/api/types'
import { useUi } from '@/store/ui'
import { expectNoAxeViolations } from './axe'
import { FakeSource } from './fakeSource'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import reportsDeleted from './fixtures/reports_deleted.json'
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
    },
  }
})

const held = report as unknown as ReportAnswer
const listed = reports as Answer<ListedReport[]>
const deletedListed = reportsDeleted as Answer<ListedReport[]>
const id = held.value.document.id
const address = '/reports/' + id + '/edit'
const section = held.value.sections[0]
const openingSlots = held.value.opening === null ? 0 : held.value.opening.items.length + 1
const prose = held.value.blocks.read as HydratedNarrative
function numbered(document: ReportDocument): NamedGroup {
  const found = document.groups.find((group) => group.place === 'section')
  if (found === undefined) throw new Error('the recorded report holds no numbered group')
  return found
}

const written = numbered(held.value.document).blocks[0] as NarrativeBlock
const BODY_OF = 'Body of ' + prose.title
const PROMPT = 'Write what the footprint is made of.'

function prompted(): ReportAnswer {
  const answer = structuredClone(held) as ReportAnswer
  const documentBlock = numbered(answer.value.document).blocks.find((one) => one.id === 'read') as NarrativeBlock
  documentBlock.body = ''
  documentBlock.prompt = PROMPT
  documentBlock.declared_ranks = []
  documentBlock.declared_signs = []
  documentBlock.pinned = {}
  documentBlock.pinned_hashes = {}
  documentBlock.pinned_sources = {}
  const block = answer.value.blocks.read as HydratedNarrative
  block.prompt = PROMPT
  block.runs = null
  block.parts = []
  block.moved = []
  block.check = {
    ...block.check,
    rendered: null,
    terms: {},
    missing: ['the text is still to be written: ' + PROMPT],
    causes: ['prompt_unanswered'],
    bare_numbers: [],
    claim_errors: [],
    staleness: 'none',
    moved: [],
    moved_sources: [],
    open_points: ['the text is still to be written: ' + PROMPT],
  }
  return answer
}

function entry(seq: number): ReportLogEntry {
  return { seq, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'wrote the report' }
}

function writtenBlock(body: ReportDocument, seq: number): ReportWritten<ReportDocument> {
  return { value: body, logged: entry(seq), view_url: null, hint: null }
}

function done(): HTMLElement {
  return within(screen.getByRole('toolbar', { name: 'Edit view' })).getByRole('link', { name: 'Done' })
}

function caretIn(node: Node, offset: number): void {
  const range = document.createRange()
  range.setStart(node, offset)
  range.collapse(true)
  const selection = window.getSelection()
  if (selection === null) throw new Error('the page holds no selection')
  selection.removeAllRanges()
  selection.addRange(range)
}

function leaves(element: HTMLElement): void {
  fireEvent.blur(element, { relatedTarget: done() })
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reports).mockImplementation(async (deleted = false) => (deleted ? deletedListed : listed))
  vi.mocked(api.report).mockResolvedValue(held)
  vi.mocked(api.searchMethods).mockResolvedValue(searchMethods as unknown as MethodListing)
  vi.mocked(api.system).mockResolvedValue(system as unknown as SystemRead)
  vi.mocked(api.systems).mockResolvedValue(systems as unknown as Answer<SystemCard[]>)
  vi.mocked(api.updateReport).mockResolvedValue(writtenBlock(held.value.document, 2))
  vi.mocked(api.changeReportGroup).mockResolvedValue(writtenBlock(held.value.document, 2))
  vi.mocked(api.removeReportGroup).mockResolvedValue(writtenBlock(held.value.document, 2))
  vi.mocked(api.removeReportBlock).mockResolvedValue(writtenBlock(held.value.document, 2))
  vi.mocked(api.replaceReportBlock).mockImplementation(async (_report, _block, sent) => ({
    value: { group_id: section.id, block: sent.block, check: { ...prose.check, open_points: [] } },
    logged: entry(2),
    view_url: null,
    hint: null,
  }))
  vi.mocked(api.addReportBlock).mockImplementation(async (_report, sent) => ({
    value: { group_id: sent.group_id, block: sent.block, check: { ...prose.check, open_points: [] } },
    logged: entry(2),
    view_url: null,
    hint: null,
  }))
})

describe('a narrative typed where it stands', () => {
  it('sends no write when an unchanged body is left', async () => {
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    leaves(element)
    await waitFor(() => expect(api.report).toHaveBeenCalled())
    expect(api.replaceReportBlock).not.toHaveBeenCalled()
  })

  it('writes a newline typed into the body as a line break', async () => {
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    const tail = element.lastChild
    if (tail === null) throw new Error('the body holds no last child')
    caretIn(tail, 3)
    fireEvent.keyUp(element)
    fireEvent.keyDown(element, { key: 'Enter' })
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, , sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect((sent.block as NarrativeBlock).body).toBe(
      'Electricity and steel make {{sum(share:processes:4a018168_2ca8_56de_a7f7_c7ce8f6a5040_81c36885_6d13_58e3_ba9a_869123a0f84c,share:processes:4f4cd935_e76c_526e_ab03_7655288e357a_492f207c_0a66_5f26_acf9_c12ac5accb4c)}} of\n the footprint.',
    )
  })

  it('writes a figure picked from the picker at the caret and shows the check it answered', async () => {
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    const tail = element.lastChild
    if (tail === null) throw new Error('the body holds no last child')
    caretIn(tail, 3)
    fireEvent.keyUp(element)
    fireEvent.click(screen.getByRole('button', { name: 'Insert a figure…' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: /widget, Climate change/ }))
    expect(element.querySelector('[data-placeholder="{{score:widget:m_bff077f3bd}}"]')).toBeInTheDocument()
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, blockId, sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect(blockId).toBe('read')
    expect(sent).toMatchObject({ actor: 'Carlos', base: held.value.seq })
    expect((sent.block as NarrativeBlock).body).toBe(
      'Electricity and steel make {{sum(share:processes:4a018168_2ca8_56de_a7f7_c7ce8f6a5040_81c36885_6d13_58e3_ba9a_869123a0f84c,share:processes:4f4cd935_e76c_526e_ab03_7655288e357a_492f207c_0a66_5f26_acf9_c12ac5accb4c)}} of{{score:widget:m_bff077f3bd}} the footprint.',
    )
    expect(await screen.findByText('✓ every figure resolves')).toBeInTheDocument()
  })

  it('inserts the figure of a comparison cell clicked while the body is edited', async () => {
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    const tail = element.lastChild
    if (tail === null) throw new Error('the body holds no last child')
    caretIn(tail, tail.textContent?.length ?? 0)
    fireEvent.keyUp(element)
    const cell = within(document.querySelector('[data-block="scores"]') as HTMLElement).getByRole('button', { name: '4.16' })
    fireEvent.mouseDown(cell)
    fireEvent.click(cell)
    expect(element.querySelector('[data-placeholder="{{score:widget:m_bff077f3bd}}"]')).toBeInTheDocument()
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, , sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect((sent.block as NarrativeBlock).body).toBe(
      'Electricity and steel make {{sum(share:processes:4a018168_2ca8_56de_a7f7_c7ce8f6a5040_81c36885_6d13_58e3_ba9a_869123a0f84c,share:processes:4f4cd935_e76c_526e_ab03_7655288e357a_492f207c_0a66_5f26_acf9_c12ac5accb4c)}} of the footprint.{{score:widget:m_bff077f3bd}}',
    )
  })

  it('inserts the figure of a run table cell clicked while the body is edited', async () => {
    const shown = structuredClone(held)
    const spread = shown.value.sections[0].items.find((item) => item.id === 'spread')
    if (spread === undefined) throw new Error('the recorded report holds no spread block')
    spread.table = true
    vi.mocked(api.report).mockResolvedValue(shown)
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    const tail = element.lastChild
    if (tail === null) throw new Error('the body holds no last child')
    caretIn(tail, tail.textContent?.length ?? 0)
    fireEvent.keyUp(element)
    const cell = within(document.querySelector('[data-block="spread"]') as HTMLElement).getByRole('button', { name: '4.14' })
    fireEvent.mouseDown(cell)
    fireEvent.click(cell)
    expect(element.querySelector('[data-placeholder="{{run:spread:m_bff077f3bd:median}}"]')).toBeInTheDocument()
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, , sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect((sent.block as NarrativeBlock).body).toBe(
      'Electricity and steel make {{sum(share:processes:4a018168_2ca8_56de_a7f7_c7ce8f6a5040_81c36885_6d13_58e3_ba9a_869123a0f84c,share:processes:4f4cd935_e76c_526e_ab03_7655288e357a_492f207c_0a66_5f26_acf9_c12ac5accb4c)}} of the footprint.{{run:spread:m_bff077f3bd:median}}',
    )
  })

  it.each([
    ['a parameter value', 'parameters', '0.250', '{{param:widget:frame_mass}}'],
    ['a matrix cell', 'matrix', '1.67', '{{part:matrix:m_bff077f3bd:frame_production}}'],
    ['a matrix total', 'matrix', '4.16', '{{total:matrix:m_bff077f3bd}}'],
  ])('inserts the figure of %s clicked while the body is edited', async (_named, block, cellName, placeholder) => {
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    const tail = element.lastChild
    if (tail === null) throw new Error('the body holds no last child')
    caretIn(tail, tail.textContent?.length ?? 0)
    fireEvent.keyUp(element)
    const cell = within(document.querySelector('[data-block="' + block + '"]') as HTMLElement).getByRole('button', { name: cellName })
    fireEvent.mouseDown(cell)
    fireEvent.click(cell)
    expect(element.querySelector('[data-placeholder="' + placeholder + '"]')).toBeInTheDocument()
  })

  it('keeps the text a refused write was made of', async () => {
    vi.mocked(api.replaceReportBlock).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message: 'score:widget:m_0000000000: the report holds no value', details: {} }),
    )
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    element.append(document.createTextNode(' Water is scored too.'))
    leaves(element)
    expect(await screen.findByText('score:widget:m_0000000000: the report holds no value')).toBeInTheDocument()
    expect(element).toHaveTextContent('Water is scored too.')
  })

  it('shows the refusal of prose holding Markdown at the narrative', async () => {
    const message =
      'line 1, column 5: an asterisk. A narrative is plain text: no Markdown, one paragraph per line, a blank line between paragraphs.'
    vi.mocked(api.replaceReportBlock).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message, details: {} }),
    )
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    element.append(document.createTextNode(' **bold**'))
    leaves(element)
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(element).toHaveTextContent('**bold**')
  })

  it('lists what moved and accepts the current figures of a stale narrative', async () => {
    const stale = structuredClone(held) as ReportAnswer
    const block = stale.value.blocks.read as HydratedNarrative
    block.check.staleness = 'review'
    block.check.moved = [{ key: 'score:widget:m_bff077f3bd', pinned: 3.9, current: 4.16, unit: 'kg CO2-Eq', grade: 'review' }]
    block.moved = ['score:widget:m_bff077f3bd 3.90 kg CO2-Eq → 4.16 kg CO2-Eq']
    vi.mocked(api.report).mockResolvedValue(stale)
    renderAt(address, <Screens />)
    expect(await screen.findByText('score:widget:m_bff077f3bd 3.90 kg CO2-Eq → 4.16 kg CO2-Eq')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Accept the current figures' }))
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, blockId, sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect(blockId).toBe('read')
    expect(sent).toEqual({ actor: 'Carlos', base: held.value.seq, block: written })
  })

  it('places no text block left empty where + was pressed', async () => {
    renderAt(address, <Screens />)
    const slots = await screen.findAllByRole('button', { name: '+ add a block' })
    fireEvent.pointerDown(slots[openingSlots], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Text — prose with live figures' }))
    const element = await screen.findByRole('textbox', { name: 'Prose' })
    leaves(element)
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Prose' })).toBeNull())
    expect(api.addReportBlock).not.toHaveBeenCalled()
  })

  it('places a text block holding a sentence at the place it was pressed', async () => {
    renderAt(address, <Screens />)
    const slots = await screen.findAllByRole('button', { name: '+ add a block' })
    fireEvent.pointerDown(slots[openingSlots], { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Text — prose with live figures' }))
    const element = await screen.findByRole('textbox', { name: 'Prose' })
    element.textContent = 'A sentence about the study.'
    leaves(element)
    await waitFor(() => expect(api.addReportBlock).toHaveBeenCalledTimes(1))
    const [, sent] = vi.mocked(api.addReportBlock).mock.calls[0]
    expect(sent).toMatchObject({
      actor: 'Carlos',
      base: held.value.seq,
      group_id: section.id,
      position: 0,
      block: { kind: 'narrative', body: 'A sentence about the study.', prompt: '' },
    })
    expect(sent.block.id).toMatch(/^b_/)
  })
})

describe('a prompt where prose will stand', () => {
  it('shows the prompt in grey, describes the editable, leaves on typing and returns when emptied', async () => {
    vi.mocked(api.report).mockResolvedValue(prompted())
    const view = renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    expect(element).toHaveTextContent('')
    expect(screen.getByText(PROMPT)).toHaveClass('text-muted-foreground')
    const label = screen.getByText('Still to be written')
    expect(label).toBeInTheDocument()
    expect(label.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(element).toHaveAccessibleDescription(PROMPT)
    await expectNoAxeViolations(view.container)
    fireEvent.focus(element)
    element.append(document.createTextNode('W'))
    fireEvent.input(element)
    expect(screen.queryByText(PROMPT)).toBeNull()
    expect(screen.queryByText('Still to be written')).toBeNull()
    element.textContent = ''
    fireEvent.input(element)
    expect(screen.getByText(PROMPT)).toBeInTheDocument()
    expect(screen.getByText('Still to be written')).toBeInTheDocument()
  })

  it('leaves an empty prompt body without writing', async () => {
    vi.mocked(api.report).mockResolvedValue(prompted())
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    leaves(element)
    await waitFor(() => expect(api.report).toHaveBeenCalled())
    expect(api.replaceReportBlock).not.toHaveBeenCalled()
  })

  it('writes the typed body with an empty prompt and Undo restores the prompt', async () => {
    vi.mocked(api.report).mockResolvedValue(prompted())
    vi.mocked(api.restoreReport).mockResolvedValue(writtenBlock(held.value.document, 2))
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    element.append(document.createTextNode('The footprint is mostly electricity.'))
    fireEvent.input(element)
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, blockId, sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect(blockId).toBe('read')
    expect((sent.block as NarrativeBlock).body).toBe('The footprint is mostly electricity.')
    expect((sent.block as NarrativeBlock).prompt).toBe('')
    expect(await screen.findByText('Wrote the text')).toBeInTheDocument()
    const bar = screen.getByRole('toolbar', { name: 'Edit view' })
    await waitFor(() => expect(within(bar).getByRole('button', { name: 'Undo' })).toBeEnabled())
    fireEvent.click(within(bar).getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(id, { actor: 'Carlos', base: 2, seq: 1 }))
  })

  it('empties a body already written without showing a prompt', async () => {
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    element.textContent = ''
    fireEvent.input(element)
    expect(screen.queryByText('Still to be written')).toBeNull()
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, blockId, sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect(blockId).toBe('read')
    expect((sent.block as NarrativeBlock).body).toBe('')
    expect((sent.block as NarrativeBlock).prompt).toBe('')
  })

  it('offers no Undo for a change of prose that answered no prompt', async () => {
    renderAt(address, <Screens />)
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    element.append(document.createTextNode(' More.'))
    fireEvent.input(element)
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const bar = screen.getByRole('toolbar', { name: 'Edit view' })
    expect(within(bar).getByRole('button', { name: 'Undo' })).toBeDisabled()
    expect(screen.queryByText('Wrote the text')).toBeNull()
    expect(screen.queryByText('Changed the prose')).toBeNull()
  })
})

describe('a write an agent makes while the prose is typed', () => {
  let next = held.value.seq + 1

  function Held() {
    useHeldStream()
    return null
  }

  function rewritesBody(value: HydratedReport, body: string): void {
    ;(numbered(value.document).blocks[0] as NarrativeBlock).body = body
    ;(value.blocks.read as HydratedNarrative).parts = [{ kind: 'text', text: body }]
  }

  async function agentWrites(body: string): Promise<void> {
    const answer = structuredClone(held) as ReportAnswer
    answer.value.seq = next
    next += 1
    rewritesBody(answer.value, body)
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

  it('keeps the text the person typed and offers the agents, writing theirs at the new seq', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    element.append(document.createTextNode(' Water is scored too.'))
    fireEvent.input(element)
    await agentWrites('A different sentence.')
    expect(await screen.findByText('This block changed while you edited it')).toBeInTheDocument()
    expect(element).toHaveTextContent('Water is scored too.')
    leaves(element)
    expect(api.replaceReportBlock).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Keep mine' }))
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
    leaves(element)
    await waitFor(() => expect(api.replaceReportBlock).toHaveBeenCalledTimes(1))
    const [, blockId, sent] = vi.mocked(api.replaceReportBlock).mock.calls[0]
    expect(blockId).toBe('read')
    expect(sent).toMatchObject({ actor: 'Carlos', base: next - 1 })
    expect((sent.block as NarrativeBlock).body).toContain('Water is scored too.')
  })

  it('takes the body the agent wrote when the person chooses it', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    element.append(document.createTextNode(' Water is scored too.'))
    fireEvent.input(element)
    await agentWrites('A different sentence.')
    fireEvent.click(await screen.findByRole('button', { name: 'Take the current one' }))
    expect(element).toHaveTextContent('A different sentence.')
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
  })

  it('follows the agent into a body the person has not typed into', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    await agentWrites('A different sentence.')
    await waitFor(() => expect(element).toHaveTextContent('A different sentence.'))
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
  })
})

describe('the body the person writes and leaves', () => {
  let next = held.value.seq + 1

  function Held() {
    useHeldStream()
    return null
  }

  function holds(body: string): number {
    const answer = structuredClone(held) as ReportAnswer
    answer.value.seq = next
    ;(numbered(answer.value.document).blocks[0] as NarrativeBlock).body = body
    ;(answer.value.blocks.read as HydratedNarrative).parts = [{ kind: 'text', text: body }]
    vi.mocked(api.report).mockResolvedValue(answer)
    next += 1
    return next - 1
  }

  async function readsAgain(): Promise<void> {
    act(() => FakeSource.instances[0].emit('report', { kind: 'report', product_system_id: null, report_id: id }))
    await act(() => new Promise(requestAnimationFrame))
  }

  beforeEach(() => {
    FakeSource.instances = []
    vi.stubGlobal('EventSource', FakeSource)
    next = held.value.seq + 1
    vi.mocked(api.replaceReportBlock).mockImplementation(async (_report, _block, sent) => {
      const seq = holds((sent.block as NarrativeBlock).body)
      return {
        value: { group_id: section.id, block: sent.block, check: { ...prose.check, open_points: [] } },
        logged: entry(seq),
        view_url: null,
        hint: null,
      }
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('shows no notice for the version that holds its own write, and offers it once another write lands', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    const element = await screen.findByRole('textbox', { name: BODY_OF })
    fireEvent.focus(element)
    element.append(document.createTextNode(' Water is scored too.'))
    fireEvent.input(element)
    leaves(element)
    expect(await screen.findByText('✓ every figure resolves')).toBeInTheDocument()
    expect(element).toHaveTextContent('Water is scored too.')
    expect(screen.queryByText('This block changed while you edited it')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Keep mine' })).toBeNull()
    fireEvent.focus(element)
    element.append(document.createTextNode(' Water is the whole of it.'))
    fireEvent.input(element)
    holds('A different sentence.')
    await readsAgain()
    expect(await screen.findByRole('button', { name: 'Keep mine' })).toBeInTheDocument()
    expect(element).toHaveTextContent('Water is the whole of it.')
  })
})
