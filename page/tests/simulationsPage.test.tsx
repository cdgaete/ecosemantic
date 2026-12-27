import { screen, within } from '@testing-library/react'
import { api } from '@/api/client'
import type { ProductSystem } from '@/api/types'
import { App } from '@/App'
import { SimulationsPage } from '@/editors/system/SimulationsPage'
import { formatAgo } from '@/lib/format'
import databases from './fixtures/databases.json'
import run from './fixtures/run.json'
import system from './fixtures/system.json'
import systems from './fixtures/systems.json'
import validation from './fixtures/validation.json'
import { renderAt } from './render'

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
      runs: vi.fn(async () => ({ value: [], hint: null, view_url: null })),
    },
  }
})

const doc = system.value as ProductSystem
const view = { id: doc.id, system: doc, openRequests: 0, version: null, state: null }

it('sends a system with no simulation to the Monte Carlo setup', async () => {
  renderAt(`/systems/${doc.id}/simulations`, <App router={false} />)
  const empty = await screen.findByText(/No simulation yet/)
  const start = within(empty).getByRole('link', { name: 'Monte Carlo simulation…' })
  expect(start.getAttribute('href')).toContain(`/systems/${doc.id}/results/setup?kind=simulation`)
})

it('formats posted and finished timestamps as relative times with ISO tooltips', async () => {
  vi.mocked(api.runs).mockResolvedValueOnce({ value: [run.value], hint: null, view_url: null } as unknown as Awaited<ReturnType<typeof api.runs>>)
  renderAt(`/systems/${doc.id}/simulations`, <SimulationsPage view={view} />)
  const posted = await screen.findByTitle(run.value.posted_at)
  expect(posted.tagName).toBe('TIME')
  expect(posted.textContent).toBe(formatAgo(run.value.posted_at))
  const finished = screen.getByTitle(run.value.finished_at)
  expect(finished.tagName).toBe('TIME')
  expect(finished.textContent).toBe(formatAgo(run.value.finished_at))
})

it('names what a simulation leaves out in its method cell only where it leaves some', async () => {
  const listed = (separate: { avoided_products: boolean; stages: string[] }) => ({
    value: [{ ...run.value, separate }],
    hint: null,
    view_url: null,
  })
  vi.mocked(api.runs).mockResolvedValueOnce(
    listed({ avoided_products: false, stages: [] }) as unknown as Awaited<ReturnType<typeof api.runs>>,
  )
  const rendered = renderAt(`/systems/${doc.id}/simulations`, <SimulationsPage view={view} />)
  expect(await screen.findByText('gwp')).toBeInTheDocument()
  rendered.unmount()
  vi.mocked(api.runs).mockResolvedValueOnce(
    listed({ avoided_products: false, stages: ['use', 'end of life'] }) as unknown as Awaited<ReturnType<typeof api.runs>>,
  )
  const stages = renderAt(`/systems/${doc.id}/simulations`, <SimulationsPage view={view} />)
  expect(await screen.findByText('gwp, without use, end of life')).toBeInTheDocument()
  stages.unmount()
  vi.mocked(api.runs).mockResolvedValueOnce(
    listed({ avoided_products: true, stages: [] }) as unknown as Awaited<ReturnType<typeof api.runs>>,
  )
  const avoided = renderAt(`/systems/${doc.id}/simulations`, <SimulationsPage view={view} />)
  expect(await screen.findByText('gwp, without avoided products')).toBeInTheDocument()
  avoided.unmount()
  vi.mocked(api.runs).mockResolvedValueOnce(
    listed({ avoided_products: true, stages: ['use'] }) as unknown as Awaited<ReturnType<typeof api.runs>>,
  )
  renderAt(`/systems/${doc.id}/simulations`, <SimulationsPage view={view} />)
  expect(await screen.findByText('gwp, without use, avoided products')).toBeInTheDocument()
})
