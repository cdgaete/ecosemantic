import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { App } from '@/App'
import { api } from '@/api/client'
import type { Answer, ContributionResult } from '@/api/types'
import { formatAmount, formatShare } from '@/lib/format'
import { DIRECT_LINE, DIRECT_SHARE, DIRECT_TOP_LINE } from '@/lib/shares'
import databases from './fixtures/databases.json'
import impact from './fixtures/impact.json'
import byProcess from './fixtures/contributions_process.json'
import system from './fixtures/system.json'
import systems from './fixtures/systems.json'
import validation from './fixtures/validation.json'
import { renderAt } from './render'
import { firstMethodOf } from './method'
vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      systems: vi.fn(async () => systems),
      databases: vi.fn(async () => databases),
      system: vi.fn(async () => system),
      validation: vi.fn(async () => validation),
      impact: vi.fn(async () => impact),
      contributions: vi.fn(async () => byProcess),
    },
  }
})

const recorded = byProcess as Answer<ContributionResult>
const search = `?impact_method=${encodeURIComponent(firstMethodOf(impact.value).impact_method)}`
const answered = (cut: ContributionResult['cut']): Answer<ContributionResult> => ({ ...recorded, value: { ...recorded.value, cut } })
const last = () => vi.mocked(api.contributions).mock.calls.at(-1)![1]

beforeEach(() => vi.mocked(api.contributions).mockClear())

it('sends what the process page keeps as a share of the total, and says what it left out', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.01, below: 2, below_burdens: 0.02, below_credits: 0, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/processes${search}`, <App router={false} />)
  await waitFor(() => expect(api.contributions).toHaveBeenCalled())
  expect(last()).toMatchObject({ by: 'process', cutoff: 0.01 })
  expect(await screen.findByText('2 processes under the 1.0 % cut-off are not shown, together 0.5 % of the total.')).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText(/Don't show/), { target: { value: '5' } })
  await waitFor(() => expect(last()).toMatchObject({ cutoff: 0.05 }))
})

it('sends the length the process page list is given, and names it in the note', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.01, below: 0, below_burdens: 0, below_credits: 0, unlisted: 3, unlisted_burdens: 0.6, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=8`, <App router={false} />)
  const field = await screen.findByLabelText('Max. number of processes')
  fireEvent.change(field, { target: { value: '120' } })
  await waitFor(() => expect(last()).toMatchObject({ top_n: 120 }))
  const total = recorded.value.total
  expect(
    await screen.findByText(`3 more processes reach the 1.0 % cut-off past the first 120, together ${formatShare(0.6 / total.value)} of the total.`),
  ).toBeInTheDocument()
})

it("keeps the list's length while its field holds no whole number of at least 1", async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.01, below: 0, below_burdens: 0, below_credits: 0, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 }))
  for (const [amount, typed] of [['9', ''], ['10', '0'], ['11', '2.5']] as const) {
    const { unmount } = renderAt(`/systems/${system.value.id}/results/processes${search}&amount=${amount}`, <App router={false} />)
    const field = await screen.findByLabelText('Max. number of processes')
    fireEvent.change(field, { target: { value: typed } })
    await waitFor(() => expect(api.contributions).toHaveBeenCalled())
    expect(last()).toMatchObject({ top_n: 50 })
    expect((field as HTMLInputElement).value).toBe(typed)
    unmount()
  }
})

it('says nothing when the process page list kept every item', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.01, below: 0, below_burdens: 0, below_credits: 0, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=2`, <App router={false} />)
  expect(await screen.findByText('Process contributions')).toBeInTheDocument()
  await waitFor(() => expect(api.contributions).toHaveBeenCalled())
  expect(screen.queryByText(/cut-off are not shown/)).toBeNull()
})

it('says what the process page list left past its end, beside what fell under the cut-off', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.01, below: 2, below_burdens: 0.02, below_credits: 0, unlisted: 3, unlisted_burdens: 0.6, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=3`, <App router={false} />)
  expect(
    await screen.findByText(
      '2 processes under the 1.0 % cut-off are not shown, together 0.5 % of the total. 3 more processes reach the 1.0 % cut-off past the first 50, together 14.4 % of the total.',
    ),
  ).toBeInTheDocument()
})

it('says what the process page list left past its end when nothing fell under the cut-off', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.01, below: 0, below_burdens: 0, below_credits: 0, unlisted: 1, unlisted_burdens: 0.08, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=4`, <App router={false} />)
  expect(await screen.findByText('1 more process reaches the 1.0 % cut-off past the first 50, together 1.9 % of the total.')).toBeInTheDocument()
})

it('shows the total and what the process page list left out, so its rows add to the total', async () => {
  const listed = (recorded.value.processes ?? []).slice(0, 2)
  const total = recorded.value.total
  const rest = total.value - listed.reduce((sum, h) => sum + h.score, 0)
  vi.mocked(api.contributions).mockResolvedValue({
    ...recorded,
    value: {
      ...recorded.value,
      processes: listed,
      cut: { cutoff: 0.01, below: 1, below_burdens: rest, below_credits: 0, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 },
    },
  })
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=5`, <App router={false} />)
  const totalRow = (await screen.findByText('Total')).closest('tr')
  expect(totalRow).toHaveTextContent(formatAmount(total.value))
  expect([...screen.getByRole('columnheader', { name: /Result/ }).children].map((child) => child.textContent)).toEqual(['Result', total.unit])
  const restRow = screen.getByText('Rest').closest('tr')
  expect(restRow).toHaveTextContent(formatAmount(rest))
  expect(restRow).toHaveTextContent(formatShare(rest / total.value))
})

it("the rest row equals the two notes' net shares added", async () => {
  vi.mocked(api.contributions).mockResolvedValue(
    answered({ cutoff: 0.01, below: 2, below_burdens: 0.3, below_credits: -0.1, unlisted: 3, unlisted_burdens: 0.2, unlisted_credits: -0.05 }),
  )
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=7`, <App router={false} />)
  expect(
    await screen.findByText(
      '2 processes under the 1.0 % cut-off are not shown, net 4.8 % of the total: 7.2 % burdens and -2.4 % credits. 3 more processes reach the 1.0 % cut-off past the first 50, net 3.6 % of the total: 4.8 % burdens and -1.2 % credits.',
    ),
  ).toBeInTheDocument()
  const total = recorded.value.total
  const restRow = screen.getByText('Rest').closest('tr')
  expect(restRow).toHaveTextContent(formatAmount(0.35))
  expect(restRow).toHaveTextContent(formatShare(0.35 / total.value))
})

it('reads the total and the rest as no share where the total is 0', async () => {
  const shown = (recorded.value.processes ?? []).slice(0, 2)
  vi.mocked(api.contributions).mockResolvedValue({
    ...recorded,
    value: {
      ...recorded.value,
      total: { ...recorded.value.total, value: 0 },
      processes: shown,
      cut: { cutoff: 0.01, below: 1, below_burdens: 0, below_credits: -1, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 },
    },
  })
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=6`, <App router={false} />)
  const totalRow = (await screen.findByText('Total')).closest('tr')
  expect(totalRow).toHaveTextContent('–')
  const restRow = screen.getByText('Rest').closest('tr')
  expect(restRow).toHaveTextContent('–')
})

it('folds the columns the panel cannot hold under each process, rest and total rows alike', async () => {
  renderAt(`/systems/${system.value.id}/results/processes${search}`, <App router={false} />)
  const table = await waitFor(() => screen.getByRole('table'))
  for (const name of ['Location', 'Reference product']) expect(within(table).getByRole('columnheader', { name })).toHaveClass('hidden', '@lg:table-cell')
  for (const name of [DIRECT_SHARE, 'Process']) expect(within(table).getByRole('columnheader', { name })).not.toHaveClass('hidden')
  const result = within(table).getByRole('columnheader', { name: /Result/ })
  expect(result).not.toHaveClass('hidden')
  expect([...result.children].map((child) => child.textContent)).toEqual(['Result', recorded.value.total.unit])
  const row = within(table).getAllByRole('row')[1]
  const cells = within(row).getAllByRole('cell')
  expect(cells[2]).toHaveClass('hidden', '@lg:table-cell')
  expect(cells[3]).toHaveClass('hidden', '@lg:table-cell')
  const folded = [...cells[0].children].filter((el) => el.className.includes('@lg:hidden'))
  const hot = recorded.value.processes![0]
  expect(folded.map((el) => el.textContent?.trim())).toEqual([`Location: ${hot.location}`, `Reference product: ${hot.reference_product}`])
  const total = within(table).getByText('Total').closest('tr')!
  expect([...total.querySelectorAll('td')[0].children].filter((el) => el.className.includes('@lg:hidden'))).toHaveLength(2)
})

it('heads each process share as direct and says what it counts', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0, below: 0, below_burdens: 0, below_credits: 0, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=12`, <App router={false} />)
  const table = await waitFor(() => screen.getByRole('table'))
  expect(within(table).getByRole('columnheader', { name: DIRECT_SHARE })).toBeInTheDocument()
  expect(await screen.findByText(DIRECT_LINE)).toBeInTheDocument()
  cleanup()
  renderAt(`/systems/${system.value.id}/results/general${search}&amount=13`, <App router={false} />)
  await waitFor(() => expect(screen.getByText('Top 5 direct contributions to impact category results - overview')).toBeInTheDocument())
  const general = await waitFor(() => screen.getByRole('table'))
  expect(within(general).getByRole('columnheader', { name: DIRECT_SHARE })).toBeInTheDocument()
  expect(await screen.findByText(DIRECT_TOP_LINE)).toBeInTheDocument()
})

it('says what the general page left out of its top five', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.001, below: 3, below_burdens: 0.011, below_credits: 0, unlisted: 2, unlisted_burdens: 0.02, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/general${search}`, <App router={false} />)
  expect(await screen.findByText('Top 5 direct contributions to impact category results - overview')).toBeInTheDocument()
  expect(await screen.findByText('3 processes under the 0.1 % cut-off are not shown, together 0.3 % of the total. 2 more processes reach the 0.1 % cut-off past the first 5, together 0.5 % of the total.')).toBeInTheDocument()
})

it('sends what the impact page keeps as a share of the total, and says what it left out', async () => {
  vi.mocked(api.contributions).mockResolvedValue(answered({ cutoff: 0.01, below: 1, below_burdens: 0.008, below_credits: 0, unlisted: 1, unlisted_burdens: 0.008, unlisted_credits: 0 }))
  renderAt(`/systems/${system.value.id}/results/impact${search}`, <App router={false} />)
  await waitFor(() => expect(screen.getByText('Sub-group by:')).toBeInTheDocument())
  fireEvent.click(screen.getAllByRole('button', { name: 'Expand' })[0])
  await waitFor(() => expect(api.contributions).toHaveBeenCalled())
  expect(last()).toMatchObject({ cutoff: 0.01 })
  expect(await screen.findByText('1 process under the 1.0 % cut-off is not shown, together 0.2 % of the total. 1 more process reaches the 1.0 % cut-off past the first 20, together 0.2 % of the total.')).toBeInTheDocument()
  fireEvent.change(screen.getByRole('spinbutton'), { target: { value: '2' } })
  await waitFor(() => expect(last()).toMatchObject({ cutoff: 0.02 }))
  fireEvent.click(screen.getAllByRole('radio')[1])
  await waitFor(() => expect(last()).toMatchObject({ by: 'flow', cutoff: 0.02 }))
  expect(await screen.findByText(/1 more flow reaches the 1.0 % cut-off past the first 20, together 0.2 % of the total\./)).toBeInTheDocument()
})

it('pins its controls with the section title', async () => {
  renderAt(`/systems/${system.value.id}/results/processes${search}&amount=14`, <App router={false} />)
  await waitFor(() => expect(document.getElementById('processes-cutoff')).not.toBeNull())
  for (const id of ['processes-cutoff', 'processes-top']) {
    const field = document.getElementById(id)!
    const header = field.closest('.sticky')
    expect(header).not.toBeNull()
    expect(header!.closest('section')).toBe(field.closest('section'))
    expect(within(header as HTMLElement).getByRole('button', { name: /Process contributions/ })).toBeInTheDocument()
  }
})

it('pins the headings of the hand-drawn tables', async () => {
  renderAt(`/systems/${system.value.id}/results/impact${search}&amount=15`, <App router={false} />)
  const table = (await screen.findByRole('columnheader', { name: 'Impact assessment result' })).closest('table')!
  const heads = within(table).getAllByRole('columnheader')
  expect(heads.length).toBeGreaterThan(0)
  for (const head of heads) expect(head).toHaveClass('sticky')
})
