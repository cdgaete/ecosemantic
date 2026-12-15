import { screen } from '@testing-library/react'
import { expectNoAxeViolations } from './axe'
import { layoutAnswer } from './placements'
import { renderAt } from './render'
import { resizePage } from './setup'
import type { ProductSystem } from '@/api/types'
import { App } from '@/App'
import { paths } from '@/lib/paths'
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

const base = `/systems/${system.value.id}`
const processes = (system.value as ProductSystem).processes

const ADDRESSES: Record<string, { at: string; shown: string }> = {
  home: { at: '/', shown: home.value[0].system.name },
  system: { at: `${base}/general`, shown: system.value.name },
  graph: { at: base, shown: processes[0].name },
  process: { at: paths.process(system.value.id, processes[0].code), shown: processes[1].name },
  results: { at: `${base}/results`, shown: system.value.name },
  result: { at: `${base}/results/impact?impact_method=gwp`, shown: `Impact analysis – ${system.value.name}` },
  databases: { at: '/databases', shown: databases.value[0].name },
  explorer: { at: `/databases/${databases.value[0].name}/datasets`, shown: databases.value[0].name },
}

const CASES = Object.keys(ADDRESSES).flatMap((name) => [1440, 700].map((width) => [name, width] as [string, number]))

describe('accessibility', () => {
  beforeEach(() => {
    useUi.setState({ pinned: [], details: null, lastDetails: null, canvasSystemId: null, inspector: 'open', inspectorWidth: null, resultWidth: null, timelineOpen: true, toolsOffset: null, origins: { explorer: null, results: null }, sheetOpen: false, navOpen: false })
  })

  afterEach(() => {
    window.innerWidth = 1024
  })

  it.each(CASES)('draws %s at %i px with no axe violation', async (name, width) => {
    resizePage(width)
    const address = ADDRESSES[name]
    const view = renderAt(address.at, <App router={false} />)
    await screen.findAllByText(address.shown)
    await expectNoAxeViolations(view.container)
  })
})
