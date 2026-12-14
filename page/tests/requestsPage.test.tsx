import { fireEvent, screen, waitFor } from '@testing-library/react'
import { renderAt } from './render'
import { api } from '@/api/client'
import type { ProductSystem, Request } from '@/api/types'
import { RequestsPage } from '@/editors/system/RequestsPage'
import type { SystemView } from '@/editors/system/SystemEditor'
import { useUi } from '@/store/ui'
import requests from './fixtures/requests.json'
import system from './fixtures/system.json'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return { ...original, api: { ...original.api, requests: vi.fn() } }
})

const recorded = requests.value as Request[]
const open = recorded.find((r) => r.open)!
const resolved = recorded.find((r) => !r.open)!
const settled: Request[] = [
  resolved,
  {
    ...resolved,
    id: 'resolved-second',
    seq: recorded.length + 1,
    message: 'switch the lorry to rail',
    outcome: { ...resolved.outcome!, resolution: 'accepted', message: 'the route is now rail' },
  },
]

function viewOf(id: string): SystemView {
  return { id, system: system.value as ProductSystem, openRequests: 0, version: null, state: null }
}

function answerWith(held: Request[]) {
  vi.mocked(api.requests).mockResolvedValue({ value: held, hint: null, view_url: null })
}

beforeEach(() => {
  useUi.setState({ collapsed: {} })
})

describe('requests page', () => {
  it('shows the open request and folds the resolved ones under a closed heading', async () => {
    answerWith([open, ...settled])
    renderAt('/', <RequestsPage view={viewOf('s1')} />)
    await waitFor(() => expect(screen.getByText(open.message)).toBeInTheDocument())
    const heading = screen.getByRole('button', { name: 'Resolved (2)' })
    expect(heading).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText(resolved.message)).toBeNull()
    expect(screen.queryByText(settled[1].message)).toBeNull()
    fireEvent.click(heading)
    expect(await screen.findByText(resolved.message)).toBeInTheDocument()
    expect(screen.getByText(settled[1].message)).toBeInTheDocument()
    expect(screen.getByText('overridden')).toBeInTheDocument()
    expect(screen.getByText('accepted')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Resolved (2)' })).toHaveAttribute('aria-expanded', 'true')
  })

  it('says there is no open request above the folded heading', async () => {
    answerWith(settled)
    renderAt('/', <RequestsPage view={viewOf('s1')} />)
    const heading = await screen.findByRole('button', { name: 'Resolved (2)' })
    expect(screen.getByText('No open request.')).toBeInTheDocument()
    expect(heading).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText(resolved.message)).toBeNull()
  })

  it('remembers the fold for one product system and not for another', async () => {
    answerWith(settled)
    const first = renderAt('/', <RequestsPage view={viewOf('s1')} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Resolved (2)' }))
    expect(await screen.findByText(resolved.message)).toBeInTheDocument()
    first.unmount()
    renderAt('/', <RequestsPage view={viewOf('s1')} />)
    expect(await screen.findByRole('button', { name: 'Resolved (2)' })).toHaveAttribute('aria-expanded', 'true')
  })

  it('opens another product system with its resolved requests closed', async () => {
    answerWith(settled)
    const first = renderAt('/', <RequestsPage view={viewOf('s1')} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Resolved (2)' }))
    expect(await screen.findByText(resolved.message)).toBeInTheDocument()
    first.unmount()
    renderAt('/', <RequestsPage view={viewOf('s2')} />)
    expect(await screen.findByRole('button', { name: 'Resolved (2)' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText(resolved.message)).toBeNull()
  })
})
