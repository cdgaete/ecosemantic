import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { renderInSlots } from './render'
import { layoutAnswer } from './placements'
import { api } from '@/api/client'
import type { Answer, Call, ContributionResult, ImpactResult, ProductSystem, Value } from '@/api/types'
import { colourOf } from '@/activity/agents'
import { GraphPage } from '@/editors/system/GraphPage'
import { formatAmount } from '@/lib/format'
import { useUi } from '@/store/ui'
import system from './fixtures/system.json'
import log from './fixtures/log.json'
import calculations from './fixtures/calculations.json'
import recordedImpact from './fixtures/impact.json'
import recordedSplit from './fixtures/contributions_stage.json'
import elementaryFlow from './fixtures/elementary_flow.json'
import agentSystem from './fixtures/agent_system.json'
import agentLog from './fixtures/agent_log.json'
import words from './fixtures/words.json'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      log: vi.fn(async () => log),
      system: vi.fn(async () => system),
      calculations: vi.fn(async () => ({ value: [] })),
      impact: vi.fn(async () => recordedImpact as unknown as Answer<ImpactResult>),
      contributions: vi.fn(async () => recordedSplit as unknown as ContributionResult),
      elementaryFlow: vi.fn(async () => elementaryFlow),
      layout: vi.fn(async () => layoutAnswer(system.value as ProductSystem, agentSystem.value as ProductSystem)),
      releaseCards: vi.fn(async () => layoutAnswer(system.value as ProductSystem)),
      validation: vi.fn(async () => {
        throw new original.ApiError(400, { error: 'invalid', message: "no process 'ghost' in 'widget'", details: {} })
      }),
    },
  }
})

const doc = system.value as ProductSystem
const recorded = calculations.value[0] as unknown as Call
const widgetPart = recordedSplit.value.stages![0].processes[0]
const framePart = recordedSplit.value.stages![0].processes[1]

describe('graph page', () => {
  beforeEach(() => useUi.setState({ canvasSystemId: null, canvasVariant: null }))

  it('draws the graph of a system validation cannot answer for', async () => {
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    expect(screen.queryByText(/validate a base process/)).not.toBeInTheDocument()
  })

  it('floats the band, the state, Fit and More on the canvas toolbar', async () => {
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    const bar = within(screen.getByRole('toolbar', { name: 'Canvas' }))
    expect(within(bar.getByRole('group', { name: 'Result band' })).getByRole('button', { name: 'New calculation…' })).toBeInTheDocument()
    expect(bar.getByLabelText('State')).toBeInTheDocument()
    fireEvent.click(bar.getByRole('button', { name: 'Fit the graph' }))
    fireEvent.keyDown(bar.getByRole('button', { name: 'More canvas options' }), { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: /Focus the reference process/ }))
  })

  it('offers reorganising the graph and resetting what was placed under More, and releases on reset', async () => {
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    const more = screen.getByRole('button', { name: 'More canvas options' })
    fireEvent.keyDown(more, { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: /Reorganise the graph/ }))
    fireEvent.keyDown(more, { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: 'Reset layout' }))
    await waitFor(() => expect(api.releaseCards).toHaveBeenCalledWith(doc.id, null, []))
  })

  it('releases the arrangement under the case the canvas shows', async () => {
    useUi.setState({ canvasSystemId: doc.id, canvasVariant: 'heavy' })
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    const more = screen.getByRole('button', { name: 'More canvas options' })
    fireEvent.keyDown(more, { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: 'Reset layout' }))
    await waitFor(() => expect(api.releaseCards).toHaveBeenCalledWith(doc.id, 'heavy', []))
  })

  it('follows the build again once the layout is reset, so the reset arrangement is fitted', async () => {
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    const more = screen.getByRole('button', { name: 'More canvas options' })
    fireEvent.keyDown(more, { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: /Focus the reference process/ }))
    await waitFor(() => expect(screen.getByRole('button', { name: /Follow the build/ })).toBeInTheDocument())
    fireEvent.keyDown(more, { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: 'Reset layout' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: /Follow the build/ })).not.toBeInTheDocument())
  })

  it('keeps More canvas options out of the wrapping group, on the first row, with and without Follow the build', async () => {
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    const bar = screen.getByRole('toolbar', { name: 'Canvas' })
    const more = screen.getByRole('button', { name: 'More canvas options' })
    const group = bar.querySelector('[data-wrap]')
    expect(group).not.toBeNull()
    expect(group?.contains(screen.getByLabelText('State'))).toBe(true)
    expect(group?.contains(more)).toBe(false)
    expect(bar.lastElementChild?.contains(more)).toBe(true)
    fireEvent.keyDown(more, { key: 'Enter' })
    fireEvent.click(screen.getByRole('menuitem', { name: /Focus the reference process/ }))
    const follow = await screen.findByRole('button', { name: /Follow the build/ })
    expect(group?.contains(follow)).toBe(true)
    expect(group?.contains(more)).toBe(false)
    expect(bar.lastElementChild?.contains(more)).toBe(true)
  })

  it('offers no calculation on the toolbar of a version that is not the latest', async () => {
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: 'abc', state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    const bar = within(screen.getByRole('toolbar', { name: 'Canvas' }))
    expect(bar.queryByRole('button', { name: 'New calculation…' })).not.toBeInTheDocument()
    expect(bar.getByRole('button', { name: 'Fit the graph' })).toBeInTheDocument()
  })

  it("outlines the cards of the latest entry in its agent's colour", async () => {
    useUi.setState({ chosenEntry: null })
    vi.mocked(api.log).mockResolvedValue(agentLog as Awaited<ReturnType<typeof api.log>>)
    const built = agentSystem.value as ProductSystem
    const bottle = built.processes[0]
    useUi.setState({ chosenProcess: bottle.id })
    const view = renderInSlots('/', <GraphPage view={{ id: built.id, system: built, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelector<HTMLElement>('.react-flow__node > div')?.style.getPropertyValue('--outline')).toBe(colourOf('fixture-agent')))
    const card = view.container.querySelector<HTMLElement>(`.react-flow__node[data-id="${bottle.code}"] [data-chosen]`)
    expect(card).not.toBeNull()
    expect(card?.style.getPropertyValue('--outline')).toBe(colourOf('fixture-agent'))
    expect(view.container.querySelector(`.react-flow__node[data-id="${bottle.code}"] [data-selection]`)).not.toBeNull()
    useUi.setState({ chosenProcess: null })
  })

  it("the graph shows each card's own part of the band's result", async () => {
    vi.mocked(api.calculations).mockResolvedValue({ value: [recorded] } as Value<Call[]>)
    vi.mocked(api.contributions).mockClear()
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelector('.react-flow__node[data-id="widget"]')).not.toBeNull())
    const widget = within(view.container.querySelector('.react-flow__node[data-id="widget"]') as HTMLElement)
    await waitFor(() => expect(widget.getByText(`own ${formatAmount(widgetPart.score)}`)).toBeInTheDocument())
    const frame = within(view.container.querySelector('.react-flow__node[data-id="frame"]') as HTMLElement)
    expect(frame.getByText(`own ${formatAmount(framePart.score)}`)).toBeInTheDocument()
    expect(vi.mocked(api.contributions).mock.calls.map(([, body]) => body)).toContainEqual(expect.objectContaining({ by: 'stage' }))
  })

  it('a version shows no part', async () => {
    vi.mocked(api.calculations).mockResolvedValue({ value: [recorded] } as Value<Call[]>)
    vi.mocked(api.contributions).mockClear()
    const view = renderInSlots('/', <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: 'abc', state: null }} />)
    await waitFor(() => expect(view.container.querySelectorAll('.react-flow__node').length).toBeGreaterThan(0))
    expect(view.container.querySelectorAll('[data-own]')).toHaveLength(0)
    expect(vi.mocked(api.contributions).mock.calls.map(([, body]) => body).some((body) => body.by === 'stage')).toBe(false)
  })

  it('tags each row with its word on the card and keeps a waste row with its supplier arrow', async () => {
    const worded = words.value as ProductSystem
    const widget = worded.processes.find((p) => p.code === 'widget')!
    const waste = widget.exchanges.find((e) => e.type === 'waste' && !e.avoided && e.input?.kind === 'foreground')!
    vi.mocked(api.layout).mockResolvedValueOnce(layoutAnswer(worded))
    const view = renderInSlots('/', <GraphPage view={{ id: worded.id, system: worded, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelector('.react-flow__node[data-id="widget"]')).not.toBeNull())
    const card = view.container.querySelector('.react-flow__node[data-id="widget"]') as HTMLElement
    const row = within(card).getByText(waste.name).closest('[data-zero]') as HTMLElement
    expect(row.textContent).toContain('Waste')
    const inputs = within(card).getByText('›› Input flows')
    const outputs = within(card).getByText('Output flows ››')
    expect(inputs.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(row.compareDocumentPosition(outputs) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(card).getByText('Avoided product')).toBeInTheDocument()
    expect(within(card).getByText('Avoided waste')).toBeInTheDocument()
  })

  it('shows the treats waste tag on a treatment card and on a linked card that treats waste', async () => {
    const worded = words.value as ProductSystem
    const sink = worded.processes.find((p) => p.code === 'sink')!
    vi.mocked(api.layout).mockResolvedValueOnce(layoutAnswer(worded))
    const view = renderInSlots('/', <GraphPage view={{ id: worded.id, system: worded, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelector('.react-flow__node[data-id="sink"]')).not.toBeNull())
    const card = view.container.querySelector('.react-flow__node[data-id="sink"]') as HTMLElement
    expect(within(card).getByText(sink.reference_product)).toBeInTheDocument()
    expect(within(card).getByText('Treats waste')).toBeInTheDocument()
    expect(within(card).getByText('Treats waste').closest('[class*="row-start-2"]')).not.toBeNull()
  })

  it('writes the compact word in the card row with its full word read and titled, keeping the name a third of the row', async () => {
    const worded = words.value as ProductSystem
    vi.mocked(api.layout).mockResolvedValueOnce(layoutAnswer(worded))
    const view = renderInSlots('/', <GraphPage view={{ id: worded.id, system: worded, openRequests: 0, version: null, state: null }} />)
    await waitFor(() => expect(view.container.querySelector('.react-flow__node[data-id="widget"]')).not.toBeNull())
    const card = view.container.querySelector('.react-flow__node[data-id="widget"]') as HTMLElement
    const avoided = within(card).getByText('steel, avoided').closest('[data-zero]') as HTMLElement
    const short = within(avoided).getByText('avoided')
    expect(short).toHaveAttribute('aria-hidden', 'true')
    expect(short.parentElement).toHaveAttribute('title', 'Avoided product')
    expect(short.parentElement?.className).toContain('text-muted-foreground')
    expect(short.parentElement?.className).not.toContain('border')
    expect(short.parentElement?.className).not.toContain('px-')
    expect(within(avoided).getByText('Avoided product')).toHaveClass('sr-only')
    const waste = within(card).getByText('scrap').closest('[data-zero]') as HTMLElement
    expect(within(waste).getByText('waste').parentElement).toHaveAttribute('title', 'Waste')
    const avoidedWaste = within(card).getByText('scrap, avoided').closest('[data-zero]') as HTMLElement
    expect(within(avoidedWaste).getByText('avoided waste').parentElement).toHaveAttribute('title', 'Avoided waste')
    expect(within(avoidedWaste).getByText('Avoided waste')).toHaveClass('sr-only')
    expect(within(avoided).getByText('steel, avoided')).toHaveClass('min-w-[33%]')
  })
})
