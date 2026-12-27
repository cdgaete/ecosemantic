import type { ReactNode } from 'react'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { renderAt } from './render'
import { App } from '@/App'
import { useUi } from '@/store/ui'
import systems from './fixtures/systems.json'
import home from './fixtures/home.json'
import system from './fixtures/system.json'
import databases from './fixtures/databases.json'
import runs from './fixtures/runs.json'
import validation from './fixtures/validation.json'
import log from './fixtures/log.json'
import requests from './fixtures/requests.json'
import elementaryFlow from './fixtures/elementary_flow.json'
import agents from './fixtures/agents.json'
import impact from './fixtures/impact.json'
import contributions from './fixtures/contributions_path.json'
import { layoutAnswer } from './placements'
import type { ProductSystem } from '@/api/types'

const breaks = vi.hoisted(() => ({ process: false, dock: false }))

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      systems: vi.fn(async () => systems),
      home: vi.fn(async () => home),
      system: vi.fn(async () => system),
      version: vi.fn(async () => system.value),
      databases: vi.fn(async () => databases),
      validation: vi.fn(async () => validation),
      log: vi.fn(async () => log),
      requests: vi.fn(async () => requests),
      elementaryFlow: vi.fn(async () => elementaryFlow),
      agents: vi.fn(async () => agents),
      runs: vi.fn(async () => ({ ...runs, value: [{ ...runs.value[0], status: 'running', open: true }] })),
      layout: vi.fn(async () => layoutAnswer(system.value as ProductSystem)),
      releaseCards: vi.fn(async () => layoutAnswer(system.value as ProductSystem)),
      calculations: vi.fn(async () => ({ value: [] })),
      impact: vi.fn(async () => impact),
      contributions: vi.fn(async () => contributions),
    },
  }
})

vi.mock('@/editors/process/ProcessEditor', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/editors/process/ProcessEditor')>()
  return {
    ...original,
    ProcessEditor: () => {
      if (breaks.process) throw new Error('process broke')
      return original.ProcessEditor()
    },
  }
})

vi.mock('@/window/Dock', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/window/Dock')>()
  return {
    ...original,
    Dock: (props: { menus: ReactNode; view?: ReactNode }) => {
      if (breaks.dock) throw new Error('dock broke')
      return original.Dock(props)
    },
  }
})

const base = `/systems/${system.value.id}`

const nameIsland = () => screen.getAllByRole('banner').find((element) => element.dataset.clear === 'top')

describe('the window guards', () => {
  beforeEach(() => {
    breaks.process = false
    breaks.dock = false
    vi.spyOn(console, 'error').mockImplementation(() => {})
    useUi.setState({ pinned: [], details: null, lastDetails: null, canvasSystemId: null, inspector: 'open', inspectorWidth: null, resultWidth: null, timelineOpen: true, toolsOffset: null, origins: { explorer: null, results: null }, sheetOpen: false, navOpen: false })
  })

  afterEach(() => {
    breaks.process = false
    breaks.dock = false
    window.innerWidth = 1024
    vi.restoreAllMocks()
  })

  it('keeps the inspector closable and the graph drawn when the process details throw', async () => {
    breaks.process = true
    const view = renderAt(`${base}/processes/widget`, <App router={false} />)
    const inspector = screen.getByRole('complementary', { name: 'Inspector' })
    await waitFor(() => expect(within(inspector).getByRole('alert')).toHaveTextContent('The inspector could not be drawn'))
    expect(within(inspector).getByRole('alert')).toHaveTextContent('process broke')
    await waitFor(() => expect(view.container.querySelector('.react-flow')).not.toBeNull())
    fireEvent.click(within(inspector).getByRole('button', { name: 'Close the inspector' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Show the inspector' })).toBeInTheDocument())
  })

  it('keeps the name panel when the dock throws', async () => {
    breaks.dock = true
    renderAt(base, <App router={false} />)
    expect(screen.getByRole('alert')).toHaveTextContent('The dock could not be drawn')
    await waitFor(() => expect(nameIsland()).toBeDefined())
  })
})
