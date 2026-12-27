import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Screens } from '@/App'
import { api } from '@/api/client'
import type { Answer, ListedDatabase, SystemRow } from '@/api/types'
import { copyOrigin } from '@/lib/copies'
import { shortHash } from '@/lib/format'
import { useUi } from '@/store/ui'
import databases from './fixtures/databases.json'
import home from './fixtures/home.json'
import sources from './fixtures/sources.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      home: vi.fn(async () => home),
      databases: vi.fn(async () => databases),
      sources: vi.fn(async () => sources),
      systems: vi.fn(),
      system: vi.fn(),
      log: vi.fn(),
      validation: vi.fn(),
    },
  }
})

const rows = home.value as SystemRow[]
const answer = home as unknown as Answer<SystemRow[]>
const none: Answer<SystemRow[]> = { value: [], hint: null, view_url: null }
const installed = databases as unknown as Answer<ListedDatabase[]>
const noDatabases = none as unknown as Answer<ListedDatabase[]>

const longDescription =
  'Reproduce one kilogram of the dataset market for copper cathode with a description long enough to need an ellipsis in a closed row'
const validHash = 'a15e917754d84a373d3576e6cd5da2c1559930e73f87bdaf236049959c1d47a8'

function servedRows(): SystemRow[] {
  const base = rows[0]
  const copied: SystemRow = {
    ...base,
    system: {
      ...base.system,
      id: 'row-copied',
      name: 'Beta copied',
      database: 'beta',
      description: 'A copied system with its own short description',
      hash: rows[1].system.hash,
      copied_from: { place: 'cloud', source: 'kimel-tech', id: 'b7f31920-33c5-4e54-bfa5-c05a2479dc66', hash: rows[1].system.hash },
    },
    validation: { ...rows[1].validation!, errors: [] },
    unvalidated: null,
  }
  const issues: SystemRow = {
    ...rows[0],
    system: { ...rows[0].system, id: 'row-issues', name: 'Beta issues', database: 'beta', description: 'A system with an issue', copied_from: null },
    unvalidated: null,
  }
  const valid: SystemRow = {
    ...rows[1],
    system: { ...rows[1].system, id: 'row-valid', name: 'Alpha valid', database: 'alpha', description: longDescription, hash: validHash, copied_from: null },
    validation: { ...rows[1].validation!, errors: [] },
    unvalidated: null,
  }
  const unvalidatedRow: SystemRow = {
    ...rows[2],
    system: { ...rows[2].system, id: 'row-unvalidated', name: 'Alpha unvalidated', database: 'alpha', description: 'A system with no validation', copied_from: null },
    validation: null,
    unvalidated: null,
  }
  return [copied, issues, valid, unvalidatedRow]
}

function rowOf(table: HTMLElement, name: string): HTMLElement {
  return within(table).getByText(name).closest('tr') as HTMLElement
}

it('lists each stored system with its database, its processes, its last change and its validation', async () => {
  renderAt('/', <Screens />)
  const table = await screen.findByRole('table')
  for (const row of rows) expect(await within(table).findByText(row.system.name)).toBeInTheDocument()
  expect(within(table).getAllByText(rows[0].system.database).length).toBeGreaterThan(0)
  for (const row of rows) expect(within(table).getAllByText(String(row.processes)).length).toBeGreaterThan(0)
  for (const row of rows) expect(within(table).getAllByText(new RegExp(`#${row.last.seq}`)).length).toBeGreaterThan(0)
  await waitFor(() => expect(within(table).getAllByRole('link', { name: /Valid|issue/ }).length).toBe(rows.length))
  expect(api.system).not.toHaveBeenCalled()
  expect(api.log).not.toHaveBeenCalled()
  expect(api.validation).not.toHaveBeenCalled()
})

it('says it is loading until the product systems are read', async () => {
  vi.mocked(api.home).mockImplementation(() => new Promise<never>(() => undefined))
  renderAt('/', <Screens />)
  const loading = await screen.findByRole('status')
  expect(loading).toHaveTextContent('Loading the product systems…')
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('marks the row of a system whose validation cannot run, with the message as its title', async () => {
  const [kept, refused] = rows
  const failed: SystemRow = { ...refused, validation: null, unvalidated: { error: 'not_found', message: 'no database nowhere', details: {} } }
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: [kept, failed] })
  renderAt('/', <Screens />)
  const table = await screen.findByRole('table')
  const mark = await within(table).findByRole('link', { name: '⚠ Not validated' })
  expect(mark).toHaveAttribute('title', 'no database nowhere')
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('offers the sources when no database is installed', async () => {
  vi.mocked(api.home).mockResolvedValue(none)
  vi.mocked(api.databases).mockResolvedValue(noDatabases)
  renderAt('/', <Screens />)
  for (const source of sources.value) expect(await screen.findByRole('button', { name: new RegExp(source.name) })).toBeInTheDocument()
  expect(screen.queryByText(/Ask your chatbot/)).not.toBeInTheDocument()
  vi.mocked(api.home).mockResolvedValue(answer)
  vi.mocked(api.databases).mockResolvedValue(installed)
})

it('says to ask the chatbot when a database holds no system', async () => {
  vi.mocked(api.home).mockResolvedValue(none)
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/', <Screens />)
  expect(await screen.findByText(/On fixture, model one bicycle frame of 2 kg of low-alloyed steel/)).toBeInTheDocument()
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('holds the narrow columns of the home table on one line and gives the name the rest', async () => {
  vi.mocked(api.home).mockResolvedValue(answer)
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/', <Screens />)
  const table = await screen.findByRole('table')
  await waitFor(() => expect(table.querySelectorAll('td[data-label="Name"]')).toHaveLength(rows.length))
  for (const header of ['Database', 'Processes', 'Last change', 'Validation', 'Requests']) {
    const cells = [...table.querySelectorAll(`td[data-label="${header}"]`)]
    expect(cells).toHaveLength(rows.length)
    for (const cell of cells) expect(cell.className).toContain('whitespace-nowrap')
  }
  for (const cell of table.querySelectorAll('td[data-label="Name"]')) {
    expect(cell.className).not.toContain('whitespace-nowrap')
    expect(cell.className).toContain('w-full')
  }
})

it('shows a short id beside a name two systems share, and marks the one on the canvas', async () => {
  const name = 'Cátodo de cobre — Chile (ruta pirometalúrgica)'
  const renamed = (row: SystemRow, id: string, named: string): SystemRow => ({ ...row, system: { ...row.system, id, name: named } })
  const one = renamed(rows[0], 'cc344688-1f2a-4c3d-9e4f-5a6b7c8d9e0f', name)
  const two = renamed(rows[1], '4b0d7d27-2a3b-4c5d-8e9f-0a1b2c3d4e5f', name)
  const only = renamed(rows[2], '5c1e8f30-3b4c-5d6e-9f0a-1b2c3d4e5f60', 'widget')
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: [one, two, only] })
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/', <Screens />)
  const table = await screen.findByRole('table')
  await waitFor(() => expect(table.querySelectorAll('td[data-label="Name"]')).toHaveLength(3))
  useUi.getState().setCanvasSystem(one.system.id)
  const [first, second, third] = [...table.querySelectorAll('td[data-label="Name"]')] as HTMLElement[]
  await waitFor(() => expect(within(first).getByText(shortHash(one.system.id))).toBeInTheDocument())
  expect(within(second).getByText(shortHash(two.system.id))).toBeInTheDocument()
  expect(within(third).queryByText(shortHash(only.system.id))).toBeNull()
  expect(within(first).getByRole('link')).toHaveAttribute('aria-current', 'true')
  expect(within(first).getByText('on the canvas')).toBeInTheDocument()
  expect(within(second).getByRole('link')).not.toHaveAttribute('aria-current')
  expect(within(second).queryByText('on the canvas')).toBeNull()
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('shows where a copy came from on its card, and nothing for a system that records none', async () => {
  const copied: SystemRow = {
    ...rows[0],
    system: {
      ...rows[0].system,
      copied_from: { place: 'cloud', source: 'kimel-tech', id: 'b7f31920-33c5-4e54-bfa5-c05a2479dc66', hash: rows[0].system.hash },
    },
  }
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: [copied, rows[1]] })
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/', <Screens />)
  const table = await screen.findByRole('table')
  await waitFor(() => expect(table.querySelectorAll('td[data-label="Name"]')).toHaveLength(2))
  const [origin, plain] = [...table.querySelectorAll('td[data-label="Name"]')] as HTMLElement[]
  const said = copyOrigin(copied.system.copied_from)
  expect(said).not.toBeNull()
  fireEvent.click(within(origin).getByRole('button', { name: 'Open the row' }))
  if (said !== null) expect(within(origin).getByText(said)).toBeInTheDocument()
  expect(within(plain).queryByText(/Copied from/)).toBeNull()
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('filters by name, database and validation and counts what it shows', async () => {
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: servedRows() })
  vi.mocked(api.databases).mockResolvedValue(installed)
  const byName = renderAt('/?q=copied', <Screens />)
  let table = await screen.findByRole('table')
  expect(within(table).getByText('Beta copied')).toBeInTheDocument()
  expect(within(table).queryByText('Alpha valid')).toBeNull()
  expect(within(table).queryByText('Beta issues')).toBeNull()
  expect(within(table).queryByText('Alpha unvalidated')).toBeNull()
  expect(screen.getByText('1 of 4')).toBeInTheDocument()
  byName.unmount()
  const byDatabase = renderAt('/?database=alpha', <Screens />)
  table = await screen.findByRole('table')
  expect(within(table).getByText('Alpha valid')).toBeInTheDocument()
  expect(within(table).getByText('Alpha unvalidated')).toBeInTheDocument()
  expect(within(table).queryByText('Beta copied')).toBeNull()
  expect(within(table).queryByText('Beta issues')).toBeNull()
  expect(screen.getByText('2 of 4')).toBeInTheDocument()
  byDatabase.unmount()
  renderAt('/?validation=valid', <Screens />)
  table = await screen.findByRole('table')
  expect(within(table).getByText('Alpha valid')).toBeInTheDocument()
  expect(within(table).getByText('Beta copied')).toBeInTheDocument()
  expect(within(table).queryByText('Beta issues')).toBeNull()
  expect(within(table).queryByText('Alpha unvalidated')).toBeNull()
  expect(screen.getByText('2 of 4')).toBeInTheDocument()
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('lists each database once, in name order', async () => {
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: servedRows() })
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/', <Screens />)
  await screen.findByRole('table')
  const select = screen.getByLabelText('Database')
  expect([...select.querySelectorAll('option')].map((option) => option.textContent)).toEqual(['any', 'alpha', 'beta'])
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('shows one line of description and opens a row to the whole description and the hash', async () => {
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: servedRows() })
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/', <Screens />)
  const table = await screen.findByRole('table')
  const row = rowOf(table, 'Alpha valid')
  expect(within(row).getByText(longDescription)).toHaveClass('truncate')
  expect(within(table).queryByText(`content hash ${shortHash(validHash)}`)).toBeNull()
  fireEvent.click(within(row).getByRole('button', { name: 'Open the row' }))
  const opened = rowOf(table, 'Alpha valid')
  expect(within(opened).getByText(longDescription)).not.toHaveClass('truncate')
  expect(within(opened).getByText(`content hash ${shortHash(validHash)}`)).toBeInTheDocument()
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('shows where a copy came from only when its row is open', async () => {
  const four = servedRows()
  const copied = four.find((row) => row.system.name === 'Beta copied')!
  const said = copyOrigin(copied.system.copied_from)
  expect(said).not.toBeNull()
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: four })
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/', <Screens />)
  const table = await screen.findByRole('table')
  expect(within(table).queryByText(said!)).toBeNull()
  const row = rowOf(table, 'Beta copied')
  fireEvent.click(within(row).getByRole('button', { name: 'Open the row' }))
  const opened = rowOf(table, 'Beta copied')
  expect(within(opened).getByText(said!)).toBeInTheDocument()
  expect(within(opened).queryByText(/^content hash /)).toBeNull()
  vi.mocked(api.home).mockResolvedValue(answer)
})

it('says so when no system matches', async () => {
  vi.mocked(api.home).mockResolvedValue({ ...answer, value: servedRows() })
  vi.mocked(api.databases).mockResolvedValue(installed)
  renderAt('/?q=nothingmatches', <Screens />)
  const table = await screen.findByRole('table')
  expect(within(table).getByText('No product system matches.')).toBeInTheDocument()
  expect(screen.getByText('0 of 4')).toBeInTheDocument()
  vi.mocked(api.home).mockResolvedValue(answer)
})

describe('when the page is hosted', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.mocked(api.home).mockResolvedValue(answer)
    vi.mocked(api.databases).mockResolvedValue(installed)
  })

  it('says there are no product systems yet in a host frame when a database holds none', async () => {
    vi.stubGlobal('name', 'ecosemantic-hosted')
    vi.stubGlobal('parent', { postMessage: vi.fn() })
    vi.mocked(api.home).mockResolvedValue(none)
    vi.mocked(api.databases).mockResolvedValue(installed)
    renderAt('/', <Screens />)
    expect(await screen.findByText('There are no product systems yet.')).toBeInTheDocument()
    expect(screen.queryByText(/On fixture, model one bicycle frame/)).not.toBeInTheDocument()
  })

  it('says to ask for a model outside a host frame when a database holds none', async () => {
    vi.mocked(api.home).mockResolvedValue(none)
    vi.mocked(api.databases).mockResolvedValue(installed)
    renderAt('/', <Screens />)
    expect(await screen.findByText(/On fixture, model one bicycle frame of 2 kg of low-alloyed steel/)).toBeInTheDocument()
    expect(screen.queryByText('There are no product systems yet.')).not.toBeInTheDocument()
  })
})
