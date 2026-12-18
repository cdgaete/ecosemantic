import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from 'react-router-dom'
import { renderAt, renderInSlots } from './render'
import { layoutAnswer } from './placements'
import { resizePage } from './setup'
import { api } from '@/api/client'
import type { Answer, Call, ImpactArguments, ImpactResult, Method, ProductSystem, Score, Value, VariantScores } from '@/api/types'
import { ranBy } from '@/editors/results/calculations'
import { ResultBand } from '@/editors/results/ResultBand'
import { GraphPage } from '@/editors/system/GraphPage'
import { formatAmount, formatAgo, shortHash } from '@/lib/format'
import { useUi } from '@/store/ui'
import system from './fixtures/system.json'
import log from './fixtures/log.json'
import calculations from './fixtures/calculations.json'
import recordedImpact from './fixtures/impact.json'
import recordedSplit from './fixtures/contributions_stage.json'

const doc = system.value as ProductSystem
const recorded = calculations.value[0] as unknown as Call
const base = recordedImpact as unknown as Answer<ImpactResult>
const split = recordedSplit as unknown as Awaited<ReturnType<typeof api.contributions>>

const water: Method = {
  caveat: null,
  direction: null,
  id: 'm_second',
  tuple: ['fixture', 'aware', 'water use', 'AWARE'],
  spec: 'fixture > aware > water use > AWARE',
  unit: 'm3 eq',
  impact_method: 'aware',
  impact_category: 'water use',
  indicator: 'AWARE',
}

function answer(body: ImpactArguments): Answer<ImpactResult> {
  const family = typeof body.impact_method === 'string'
  const methods = family ? [base.value.methods[0], water] : base.value.methods
  const scores: Score[] = family ? [base.value.scores[0], { method_id: water.id, unit: water.unit, value: 0.42 }] : base.value.scores
  const variants: VariantScores[] = (body.variants ?? []).map((name) => ({
    name,
    scores: scores.map((score) => ({ ...score, value: name === 'heavy' ? (score.method_id === water.id ? 0.6 : 5.548) : score.value })),
    deltas: scores.map(() => 0),
    totals: [],
    total_deltas: [],
    credit_loops: [],
    linked_credit_loops: [],
    treatments_run_backwards: [],
    uncertainty: null,
    paired_deltas: null,
  }))
  return { ...base, value: { ...base.value, methods, scores, variants } }
}

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      log: vi.fn(async () => log),
      layout: vi.fn(async () => layoutAnswer(doc)),
      releaseCards: vi.fn(async () => layoutAnswer(doc)),
      system: vi.fn(async () => system),
      calculations: vi.fn(async () => ({ value: [recorded] }) as Value<Call[]>),
      impact: vi.fn(async (_id: string, body: ImpactArguments) => answer(body)),
      contributions: vi.fn(async () => split),
    },
  }
})

function Place() {
  const location = useLocation()
  return <output data-testid="place">{`${location.pathname}${location.search}`}</output>
}

const nodes = (view: { container: HTMLElement }) => view.container.querySelectorAll('.react-flow__node').length
const place = () => screen.getByTestId('place').textContent ?? ''
const search = () => new URLSearchParams(place().split('?')[1] ?? '')
const impactBodies = () => vi.mocked(api.impact).mock.calls.map(([, body]) => body)
const splitBodies = () => vi.mocked(api.contributions).mock.calls.map(([, body]) => body)

async function open(calls: Call[] = [recorded]) {
  vi.mocked(api.calculations).mockResolvedValue({ value: calls } as Value<Call[]>)
  const view = renderInSlots(
    `/systems/${doc.id}`,
    <>
      <GraphPage view={{ id: doc.id, system: doc, openRequests: 0, version: null, state: null }} />
      <Place />
    </>,
  )
  await waitFor(() => expect(nodes(view)).toBeGreaterThan(0))
  return view
}

const band = () => within(screen.getByRole('group', { name: 'Result band' }))
const chip = () => band().getByRole('button', { name: /, calculation summary$/ })
const method = 'gwp > climate change > GWP100'
const summary = (name: string, score: string, unit: string) => `${name} · ${score} ${unit}`

async function openSummary() {
  fireEvent.keyDown(chip(), { key: 'Enter' })
  return within(await screen.findByRole('menu'))
}

async function closeSummary() {
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
  await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument())
}

const provenance = (menu: ReturnType<typeof within>, who: string) =>
  menu.getByText((_content: string, element: Element | null) => element?.tagName === 'P' && (element.textContent ?? '').startsWith(`Ran by ${who}`))

function loneBand(width: number, calls: Call[]) {
  resizePage(width)
  vi.mocked(api.calculations).mockResolvedValue({ value: calls } as Value<Call[]>)
  return renderAt(
    `/systems/${doc.id}`,
    <>
      <ResultBand systemId={doc.id} />
      <Place />
    </>,
  )
}
const label = (name: string, score: number, unit: string) => `${name} ${formatAmount(score)} ${unit}`
const runAgain = 'Run again: gwp > climate change > GWP100 · base values'
const hashNotice = `Recorded on ${shortHash(recorded.at_hash)}; computed here on the current model, ${shortHash(doc.hash)}.`
const heavyCall = { ...recorded, arguments: { ...recorded.arguments, variants: ['heavy'] } }

beforeEach(() => {
  useUi.setState({ canvasSystemId: doc.id, canvasVariant: null, chosenEntry: null, resultCategories: {}, startedImpact: null })
  vi.mocked(api.impact).mockClear()
  vi.mocked(api.contributions).mockClear()
})

afterEach(() => resizePage(1024))

it('without a calculation the band offers calculate', async () => {
  await open([])
  await waitFor(() => expect(screen.getByRole('group', { name: 'Result band' })).toBeInTheDocument())
  expect(band().getByRole('button', { name: 'New calculation…' })).toBeInTheDocument()
  expect(band().queryByRole('button', { name: 'Open result' })).not.toBeInTheDocument()
  expect(band().queryByRole('button', { name: /, calculation summary$/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('menu')).not.toBeInTheDocument()
})

it('offers only a new calculation below 768 px while no call succeeded', async () => {
  loneBand(700, [])
  await waitFor(() => expect(band().getByRole('button', { name: 'New calculation…' })).toBeInTheDocument())
  expect(band().getByRole('button', { name: 'New calculation…' })).toHaveTextContent('New calculation…')
  expect(band().queryByRole('button', { name: 'More calculation actions' })).not.toBeInTheDocument()
  expect(band().queryByRole('button', { name: 'Open result' })).not.toBeInTheDocument()
})

it('shows one compact chip naming the method and the active score', async () => {
  await open()
  await screen.findByRole('button', { name: /, calculation summary$/ })
  expect(chip()).toHaveTextContent(summary(method, formatAmount(4.158), 'kg CO2-Eq'))
  expect(band().queryByRole('group', { name: 'Case shown' })).not.toBeInTheDocument()
  expect(band().queryByRole('button', { name: runAgain })).not.toBeInTheDocument()
  expect(band().queryByRole('button', { name: 'New calculation…' })).not.toBeInTheDocument()
})

it('names the calculation chip by the text it shows, then what it is', async () => {
  await open()
  await screen.findByRole('button', { name: /, calculation summary$/ })
  expect(chip()).toHaveAccessibleName(`${chip().textContent!.trim()}, calculation summary`)
})

it('opens the popover on the method, its single category and the cases it scored', async () => {
  await open()
  const menu = await openSummary()
  expect(menu.getByTitle(method)).toBeInTheDocument()
  expect(menu.getByText('climate change · GWP100')).toBeInTheDocument()
  expect(menu.queryByLabelText('Category')).not.toBeInTheDocument()
  const shown = menu.getByRole('group', { name: 'Case shown' })
  const baseCase = within(shown).getByRole('button', { name: label('Base values', 4.158, 'kg CO2-Eq') })
  expect(baseCase).toHaveAttribute('aria-pressed', 'true')
  await closeSummary()
})

it('names who ran the calculation, from the person, their id, the page or the agent', () => {
  expect(ranBy({ ...recorded, person: { id: 'p-1', name: 'Ada Lovelace' } })).toBe('Ada Lovelace')
  expect(ranBy({ ...recorded, person: { id: 'p-1', name: null } })).toBe('p-1')
  expect(ranBy({ ...recorded, origin: 'view', person: undefined })).toBe('page')
  expect(ranBy({ ...recorded, person: undefined })).toBe('fixture-agent')
})

it('the popover names the agent that ran the calculation and when', async () => {
  await open()
  const menu = await openSummary()
  const line = provenance(menu, 'fixture-agent')
  const time = line.querySelector('time')
  expect(time).toHaveAttribute('dateTime', recorded.started_at)
  expect(time).toHaveAttribute('title', recorded.started_at)
  expect(time).toHaveTextContent(formatAgo(recorded.started_at))
})

it('the popover names the person who ran the calculation', async () => {
  await open([{ ...recorded, person: { id: 'p-1', name: 'Ada Lovelace' } }])
  const menu = await openSummary()
  expect(provenance(menu, 'Ada Lovelace')).toBeInTheDocument()
})

it('the popover names the page as the runner of a calculation the page started', async () => {
  await open([{ ...recorded, origin: 'view', person: undefined }])
  const menu = await openSummary()
  expect(provenance(menu, 'page')).toBeInTheDocument()
})

it('a family switches category inside the popover', async () => {
  await open([{ ...recorded, arguments: { product_system_id: doc.id, impact_method: 'IPCC 2021' } }])
  const menu = await openSummary()
  const select = menu.getByLabelText('Category')
  expect(within(select).getAllByRole('option')).toHaveLength(2)
  fireEvent.change(select, { target: { value: water.id } })
  await waitFor(() =>
    expect(within(menu.getByRole('group', { name: 'Case shown' })).getByRole('button', { name: label('Base values', 0.42, 'm3 eq') })).toBeInTheDocument(),
  )
  await waitFor(() => expect(splitBodies()).toContainEqual(expect.objectContaining({ by: 'stage', method_id: water.id })))
  expect(splitBodies().some((body) => 'impact_method' in body)).toBe(false)
  await closeSummary()
  await waitFor(() => expect(chip()).toHaveTextContent(summary('water use · AWARE', formatAmount(0.42), 'm3 eq')))
})

it('a case chosen in the popover is the canvas state', async () => {
  await open([heavyCall])
  const menu = await openSummary()
  const shown = menu.getByRole('group', { name: 'Case shown' })
  const heavy = await within(shown).findByRole('button', { name: label('heavy', 5.548, 'kg CO2-Eq') })
  fireEvent.click(heavy)
  expect(useUi.getState().canvasVariant).toBe('heavy')
  await waitFor(() => expect(heavy).toHaveAttribute('aria-pressed', 'true'))
  expect(screen.getByLabelText('State')).toHaveValue('heavy')
  await closeSummary()
  await waitFor(() => expect(chip()).toHaveTextContent(summary(method, formatAmount(5.548), 'kg CO2-Eq')))
})

it('the State selector names each scored state beside its score', async () => {
  await open([heavyCall])
  const select = await screen.findByLabelText('State')
  await waitFor(() =>
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual([
      `base values — ${formatAmount(4.158)} kg CO2-Eq`,
      `case heavy — ${formatAmount(5.548)} kg CO2-Eq`,
      'scenario lighter',
    ]),
  )
})

it('a state the calculation did not score offers to calculate with it inside the popover', async () => {
  await open([heavyCall])
  fireEvent.change(await screen.findByLabelText('State'), { target: { value: 'lighter' } })
  await waitFor(() => expect(chip()).toHaveTextContent('not scored'))
  const menu = await openSummary()
  expect(menu.getByRole('status')).toHaveTextContent('scenario lighter: not in this calculation')
  fireEvent.click(menu.getByRole('button', { name: 'Calculate with it' }))
  expect(place().startsWith(`/systems/${doc.id}/results/impact?`)).toBe(true)
  expect(search().getAll('variants')).toEqual(['heavy', 'lighter'])
})

it('a case the system no longer holds is shown and not scored', async () => {
  await open([{ ...recorded, arguments: { ...recorded.arguments, variants: ['heavy', 'gone'] } }])
  const menu = await openSummary()
  const shown = menu.getByRole('group', { name: 'Case shown' })
  await waitFor(() => expect(within(shown).getByRole('button', { name: /^gone/ })).toBeInTheDocument())
  const gone = within(shown).getByRole('button', { name: /^gone/ })
  expect(gone).toBeDisabled()
  expect(gone).toHaveTextContent('not in the system')
  expect(impactBodies().some((body) => (body.variants ?? []).includes('gone'))).toBe(false)
  expect(impactBodies()).toContainEqual(expect.objectContaining({ variants: ['heavy'] }))
})

it('a calculation on another hash names both inside the popover', async () => {
  await open()
  const menu = await openSummary()
  await waitFor(() => expect(menu.getByRole('status')).toHaveTextContent(hashNotice))
})

it('repeats the latest call inside the popover', async () => {
  await open()
  const menu = await openSummary()
  const again = menu.getByRole('menuitem', { name: runAgain })
  expect(again).toHaveTextContent('Run again')
  expect(again).toHaveAttribute('title', runAgain)
  fireEvent.click(again)
  expect(useUi.getState().startedImpact).toBe(doc.id)
  expect(place()).toBe(`/systems/${doc.id}/results/impact?call=${recorded.id}`)
})

it('starts another calculation inside the popover', async () => {
  await open()
  const menu = await openSummary()
  fireEvent.click(menu.getByRole('menuitem', { name: 'New calculation…' }))
  expect(place()).toBe(`/systems/${doc.id}/results/setup`)
})

it('opens the result of the band beside the chip without starting a run', async () => {
  resizePage(1440)
  await open([heavyCall])
  const opened = await band().findByRole('button', { name: 'Open result' })
  expect(opened).toHaveTextContent('Open result')
  fireEvent.click(opened)
  expect(place()).toBe(`/systems/${doc.id}/results/impact?call=${recorded.id}`)
  expect(useUi.getState().startedImpact).toBeNull()
  fireEvent.change(screen.getByLabelText('State'), { target: { value: 'heavy' } })
  await waitFor(() => expect(screen.getByLabelText('State')).toHaveValue('heavy'))
  fireEvent.click(band().getByRole('button', { name: 'Open result' }))
  expect(search().get('variant')).toBe('heavy')
  expect(search().get('call')).toBe(recorded.id)
})

it('keeps Open result in words from 1280 px and as an icon below', async () => {
  resizePage(1024)
  await open()
  const icon = await band().findByRole('button', { name: 'Open result' })
  expect(icon.textContent).toBe('')
  expect(band().getByRole('button', { name: /, calculation summary$/ })).toBeInTheDocument()
})

it('keeps previously scored cases in the State selector after a narrower calculation on the same method', async () => {
  const narrow: Call = { ...recorded, id: 'narrow', arguments: { ...recorded.arguments, variants: ['lighter'] } }
  await open([narrow, heavyCall])
  const select = await screen.findByLabelText('State')
  await waitFor(() =>
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual([
      `base values — ${formatAmount(4.158)} kg CO2-Eq`,
      `case heavy — ${formatAmount(5.548)} kg CO2-Eq`,
      `scenario lighter — ${formatAmount(4.158)} kg CO2-Eq`,
    ]),
  )
})

it('keeps the chip and an Open result icon in the lone band below 768 px', async () => {
  loneBand(700, [recorded])
  await waitFor(() => expect(chip()).toBeInTheDocument())
  expect(band().getByRole('button', { name: 'Open result' }).textContent).toBe('')
  expect(band().queryByRole('button', { name: 'More calculation actions' })).not.toBeInTheDocument()
})
