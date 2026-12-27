import { readFileSync } from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'

import { act, fireEvent, getDefaultNormalizer, screen, waitFor, within } from '@testing-library/react'
import { Screens } from '@/App'
import { ApiError, api } from '@/api/client'
import { useHeldStream } from '@/api/stream'
import { useUi } from '@/store/ui'
import type { Answer, Draft, DraftGroup, DraftNext, HydratedBlock, HydratedGate, HydratedHeadline, HydratedNarrative, HydratedSection, HydratedTable, ListedReport, NarrativeBlock, ReportAnswer, ReportBlock, SectionItem, TableLayout } from '@/api/types'
import { expectNoAxeViolations } from './axe'
import { FakeSource } from './fakeSource'
import report from './fixtures/report.json'
import reports from './fixtures/reports.json'
import reportsDeleted from './fixtures/reports_deleted.json'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      reports: vi.fn(),
      report: vi.fn(),
      restoreReport: vi.fn(),
      deleteReport: vi.fn(),
      server: vi.fn(async () => server),
    },
  }
})

const held = report as unknown as ReportAnswer
const listed = reports as Answer<ListedReport[]>
const deletedListed = reportsDeleted as Answer<ListedReport[]>
const address = '/reports/' + held.value.document.id
const here = path.dirname(url.fileURLToPath(import.meta.url))
const BLOCKS = path.resolve(here, '../src/editors/reports/blocks.tsx')

function blockNamed(id: string): HTMLElement {
  const found = document.querySelector('[data-block="' + id + '"]')
  if (found === null) throw new Error('the page drew no block ' + id)
  return found as HTMLElement
}

const INDICATORS = ['Climate change', 'Ozone depletion', 'Ionising radiation', 'Photochemical ozone', 'Particulate matter', 'Acidification', 'Eutrophication', 'Water use']
const SOURCE_LABELS = ['Electromovilidad', '(market-based)', 'Hidrógeno verde', 'Diésel', 'Gas natural', 'Carbón', 'Fotovoltaica', 'Eólica']

function comparison(sources: number, indicators: number): HydratedTable {
  const columns = INDICATORS.slice(0, indicators).map((short_label, at) => ({ key: 'm' + at, label: 'ef v3.1 > ' + short_label, short_label, unit: 'kg CO2-Eq', separate: false }))
  const rows = SOURCE_LABELS.slice(0, sources).map((label, at) => ({
    key: 's' + at,
    label,
    cells: INDICATORS.slice(0, indicators).map((_, at2) => at + at2 / 10),
    printed: INDICATORS.slice(0, indicators).map((_, at2) => at + '.' + at2),
    terms: INDICATORS.slice(0, indicators).map((_, at2) => 'score:s' + at + ':m' + at2),
    unit: null,
    method_id: null,
    family: null,
    separate: false,
  }))
  return { form: 'table', kind: 'comparison_matrix', id: 'cases', title: 'Cases', state: 'ok', causes: [], reason: null, method_id: null, total: null, columns, rows, missing: [], notes: [], lead: [], listed: [], drawn: [], unprinted: [], separate: [] }
}

function layoutFor(table: HydratedTable): TableLayout {
  const transposed = table.kind === 'comparison_matrix' && table.columns.length >= 7 && table.rows.length < table.columns.length
  const values = transposed
    ? table.rows.map((_, at) => at)
    : table.columns.flatMap((column, at) => (column.unit === '%' ? [] : [at]))
  const wide = values.length >= 7
  const parts: number[][] = []
  if (values.length <= 12) {
    parts.push(values)
  } else {
    const comparisonMatrix = table.kind === 'comparison_matrix'
    parts.push(values.slice(0, 12))
    let at = 12
    while (at < values.length) {
      const chunk = values.slice(at, at + (comparisonMatrix ? 11 : 12))
      parts.push(comparisonMatrix ? [values[0], ...chunk] : chunk)
      at += chunk.length
    }
  }
  return { transposed, wide, parts }
}

function matrixTable(stages: number): HydratedTable {
  const columns = [
    { key: 'unit', label: 'Unit', short_label: 'Unit', unit: null, separate: false },
    ...Array.from({ length: stages }, (_, at) => ({ key: 'stage_' + at, label: 'Stage ' + at, short_label: 'Stage ' + at, unit: null, separate: false })),
    { key: 'total', label: 'Total', short_label: 'Total', unit: null, separate: false },
  ]
  return {
    form: 'table',
    kind: 'stage_matrix',
    id: 'matrix',
    title: 'Matrix',
    state: 'ok',
    causes: [],
    reason: null,
    method_id: null,
    total: null,
    columns,
    rows: [{
      key: 'm_1',
      label: 'Climate change',
      cells: ['kg CO2-Eq', ...Array.from({ length: stages }, (_, at) => (at + 1) / 100), 1.0],
      printed: ['kg CO2-Eq', ...Array.from({ length: stages }, (_, at) => ((at + 1) / 100).toFixed(2)), '1.00'],
      terms: [null, ...Array.from({ length: stages }, (_, at) => 'part:matrix:m_1:' + at), 'total:matrix:m_1'],
      unit: 'kg CO2-Eq',
      method_id: 'm_1',
      family: 'fixture, gwp',
      separate: false,
    }],
    missing: [],
    notes: [],
    lead: [],
    listed: [],
    drawn: [],
    unprinted: [],
    separate: [],
  }
}

function separateRowsTable(): HydratedTable {
  const columns = ['One', 'Two', 'Three', 'Four'].map((label, at) => ({
    key: 'r' + at,
    label,
    short_label: label,
    unit: null,
    separate: false,
  }))
  const labels = ['Counted A', 'Counted B', 'Separate A', 'Separate B']
  const rows = labels.map((label, at) => ({
    key: 'row' + at,
    label,
    cells: [at + 1, at + 2, at + 3, at + 4],
    printed: [at + 1, at + 2, at + 3, at + 4].map(String),
    terms: [null, null, null, null],
    unit: null,
    method_id: null,
    family: null,
    separate: at >= 2,
  }))
  return {
    form: 'table',
    kind: 'contribution',
    id: 'rowsHand',
    title: 'Rows',
    state: 'ok',
    causes: [],
    reason: null,
    method_id: null,
    total: null,
    columns,
    rows,
    missing: [],
    notes: [],
    lead: [],
    listed: [],
    drawn: [],
    unprinted: [],
    separate: ['Separate A', 'Separate B'],
  }
}

function separateColumnsMatrix(): HydratedTable {
  const columns = [
    { key: 'unit', label: 'Unit', short_label: 'Unit', unit: null, separate: false },
    { key: 'c1', label: 'Counted one', short_label: 'Counted one', unit: null, separate: false },
    { key: 'c2', label: 'Counted two', short_label: 'Counted two', unit: null, separate: false },
    { key: 'total', label: 'Total', short_label: 'Total', unit: null, separate: false },
    { key: 's1', label: 'Separate one (reported separately)', short_label: 'Separate one', unit: null, separate: true },
    { key: 's2', label: 'Separate two (reported separately)', short_label: 'Separate two', unit: null, separate: true },
  ]
  const rows = ['Climate change', 'Water use'].map((label, at) => ({
    key: 'm_' + at,
    label,
    cells: ['kg CO2-Eq', 1, 2, 3, -1, -0.5],
    printed: ['kg CO2-Eq', '1.00', '2.00', '3.00', '-1.00', '-0.50'],
    terms: [null, 'part:matrix:m_' + at + ':c1', 'part:matrix:m_' + at + ':c2', 'total:matrix:m_' + at, 'part:matrix:m_' + at + ':s1', 'part:matrix:m_' + at + ':s2'],
    unit: 'kg CO2-Eq',
    method_id: 'm_' + at,
    family: 'fixture, gwp',
    separate: false,
  }))
  return {
    form: 'table',
    kind: 'stage_matrix',
    id: 'matrixHand',
    title: 'Matrix',
    state: 'ok',
    causes: [],
    reason: null,
    method_id: null,
    total: null,
    columns,
    rows,
    missing: [],
    notes: [],
    lead: [],
    listed: [],
    drawn: [],
    unprinted: [],
    separate: ['Separate one', 'Separate two'],
  }
}

function drawsMatrix(block: HydratedBlock) {
  if (block.form !== 'table') throw new Error('a matrix is a table')
  const item: SectionItem = { id: 'matrix', number: '2.1', label: 'table', caption: block.title, footnote: null, chart: null, table: true, width: 'full', gap: null, layout: layoutFor(block) }
  vi.mocked(api.report).mockResolvedValue({
    ...held,
    value: {
      ...held.value,
      blocks: { ...held.value.blocks, matrix: block },
      sections: [{ id: 'matrix', number: '2', appendix: false, title: 'Matrix', description: '', items: [item] }],
    },
  })
}

function drawsHandTable(block: HydratedTable) {
  const item: SectionItem = { id: block.id, number: '2.1', label: 'table', caption: block.title, footnote: null, chart: null, table: true, width: 'full', gap: null, layout: layoutFor(block) }
  vi.mocked(api.report).mockResolvedValue({
    ...held,
    value: {
      ...held.value,
      blocks: { ...held.value.blocks, [block.id]: block },
      sections: [{ id: 'hand', number: '2', appendix: false, title: 'Hand', description: '', items: [item] }],
    },
  })
}

function drawsComparison(block: HydratedBlock) {
  if (block.form !== 'table') throw new Error('a comparison is a table')
  const item: SectionItem = { id: 'cases', number: '2.1', label: 'table', caption: block.title, footnote: null, chart: null, table: true, width: 'full', gap: null, layout: layoutFor(block) }
  vi.mocked(api.report).mockResolvedValue({
    ...held,
    value: {
      ...held.value,
      blocks: { ...held.value.blocks, cases: block },
      sections: [{ id: 'cases', number: '2', appendix: false, title: 'Cases', description: '', items: [item] }],
    },
  })
}

const GAP = 'The uncertainty simulation this figure reads is not held by the engine.'
const REASON = 'the store lists no run 10848e6d-f719-4ad2-bb01-75e880b002b2'
const PROMPT = 'Write what the footprint is made of.'

/** The report with one block that draws nothing: its item holds the reader's line and the block the engine's reason. */
function unanswered(): { item: SectionItem; section: HydratedSection } {
  const block: HydratedTable = {
    form: 'table',
    kind: 'sensitivity',
    id: 'study',
    title: 'Monte Carlo spread of widget',
    state: 'unavailable',
    causes: ['run_missing'],
    reason: REASON,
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
  const item: SectionItem = {
    id: 'study',
    number: null,
    label: null,
    caption: 'Monte Carlo spread of widget',
    footnote: null,
    chart: null,
    table: false,
    width: 'full',
    gap: GAP,
    layout: null,
  }
  const section: HydratedSection = { id: 'uncertainty', number: '1', appendix: false, title: 'Uncertainty', description: '', items: [item] }
  const incomplete = [{ block_id: 'study', kind: 'sensitivity' as const, state: 'unavailable' as const, causes: ['run_missing' as const], reason: REASON }]
  const name = section.number + ' ' + section.title + ' — ' + item.caption
  const draft = {
    heading: 'Draft · incomplete',
    lines: [{ section_id: section.id, block_id: block.id, text: name + ': ' + item.gap }],
    groups: [{ text: GAP, count: '1 part', parts: [{ section_id: section.id, block_id: block.id, name, reason: REASON }] }],
    next: 'sources' as const,
  }
  vi.mocked(api.report).mockResolvedValue({
    ...held,
    value: {
      ...held.value,
      blocks: { ...held.value.blocks, study: block },
      sections: [section],
      check: { ...held.value.check, passed: false, incomplete },
      draft,
    },
  })
  return { item, section }
}

function prompted(): void {
  const answer = structuredClone(held) as ReportAnswer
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
  const documentBlock = answer.value.document.groups.flatMap((group) => group.blocks).find((one) => one.id === 'read') as NarrativeBlock
  documentBlock.body = ''
  documentBlock.prompt = PROMPT
  const item = answer.value.sections.flatMap((section) => section.items).find((one) => one.id === 'read')
  if (item === undefined) throw new Error('the fixture holds no read item')
  item.gap = 'This text is not written yet.'
  vi.mocked(api.report).mockResolvedValue(answer)
}

function drafted(groups: DraftGroup[], next: DraftNext = 'review'): void {
  const draft: Draft = { heading: 'Draft · incomplete', lines: [], groups, next }
  vi.mocked(api.report).mockResolvedValue({
    ...held,
    value: { ...held.value, draft },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reports).mockImplementation(async (deleted = false) => (deleted ? deletedListed : listed))
  vi.mocked(api.report).mockResolvedValue(held)
})

describe('reading a report', () => {
  it('keeps the opening out of the contents rail and passes axe with the opening drawn', async () => {
    const view = renderAt(address, <Screens />)
    await screen.findByRole('heading', { level: 1, name: held.value.document.title })
    expect(document.getElementById('section-opening')).toBeInTheDocument()
    const rail = screen.getByRole('navigation', { name: 'Contents' })
    expect(within(rail).getAllByRole('link').map((link) => link.textContent)).toEqual(['1 Findings'])
    await expectNoAxeViolations(view.container)
  })

  it('links a draft part to the unnumbered opening and shows the gap there', async () => {
    const { item, section } = unanswered()
    const name = 'Opening — ' + item.caption
    const incomplete = await api.report(held.value.document.id)
    const opening = { ...section, id: 'opening', title: 'Opening', number: null }
    const draft = {
      heading: 'Draft · incomplete',
      lines: [{ section_id: opening.id, block_id: item.id, text: name + ': ' + item.gap }],
      groups: [{ text: GAP, count: '1 part', parts: [{ section_id: opening.id, block_id: item.id, name, reason: REASON }] }],
      next: 'sources' as const,
    }
    vi.mocked(api.report).mockResolvedValue({
      ...incomplete,
      value: { ...incomplete.value, opening, sections: held.value.sections, draft },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByRole('link', { name })).toHaveAttribute('href', address + '#section-opening')
    const openingSection = document.getElementById('section-opening') as HTMLElement
    expect(within(openingSection).getByText(GAP)).toBeInTheDocument()
  })

  it('reads an earlier version with its own image rather than the current one', async () => {
    const earlier = structuredClone(held)
    const photo = earlier.value.blocks.photo
    if (photo.form !== 'image' || photo.image === null) throw new Error('the fixture needs a held image')
    const sha = 'a'.repeat(64)
    photo.image.sha256 = sha
    earlier.value.document.images.photo.sha256 = sha
    earlier.value.seq = 1
    vi.mocked(api.report).mockImplementation(async (_, seq) => seq === 1 ? earlier : held)
    renderAt(address + '/versions/1', <Screens />)
    expect(await screen.findByRole('img', { name: photo.alt })).toHaveAttribute('src', '/api' + address + '/images/' + sha)
  })

  it('opens the report as a document with its contents and status', async () => {
    renderAt(address, <Screens />)
    expect(await screen.findByRole('heading', { level: 1, name: held.value.document.title })).toBeInTheDocument()
    expect(screen.getByText(/fixture · gwp · 4 sources/)).toBeInTheDocument()
    expect(screen.getByText(/last written by Carlos/)).toBeInTheDocument()
    expect(screen.getByText(held.value.document.description)).toBeInTheDocument()
    const rail = screen.getByRole('navigation', { name: 'Contents' })
    expect(within(rail).getByRole('link', { name: '1 Findings' })).toHaveAttribute('href', address + '#section-findings')
    const source = held.value.sources[0]
    expect(within(rail).getByText(source.label + ' · ' + source.short_hash)).toBeInTheDocument()
    expect(screen.getByText('passes')).toBeInTheDocument()
    expect(screen.getByText('4 of 4 sources at their current version')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add the source' })).toBeNull()
  })

  it('names in the source list what a source leaves out', async () => {
    const withBoundary = structuredClone(held)
    withBoundary.value.sources[0].stages_out = ['C4']
    withBoundary.value.sources[0].avoided_label = 'Avoided products'
    withBoundary.value.sources[0].counted = ['A1-A3']
    withBoundary.value.sources[0].unit = 'kg'
    withBoundary.value.sources = [withBoundary.value.sources[0]]
    vi.mocked(api.report).mockResolvedValue(withBoundary)
    renderAt(address, <Screens />)
    await screen.findByRole('heading', { level: 1, name: held.value.document.title })
    const rail = screen.getByRole('navigation', { name: 'Contents' })
    const source = withBoundary.value.sources[0]
    expect(
      within(rail).getByText(source.label + ' · ' + source.short_hash + ' · without C4, Avoided products'),
    ).toBeInTheDocument()
  })

  it('shows the open points a report carries in its status bar', async () => {
    const open = [{ alias: 'a', block_id: null, text: 'a counts every stage and nobody decided it: A, B. Say which stand outside its total, or that every one counts.' }]
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: { ...held.value, check: { ...held.value.check, open } },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByText('Open points')).toBeInTheDocument()
    expect(screen.getByText(open[0].text)).toBeInTheDocument()
  })

  it('shows a headline s taken line under the separate line', async () => {
    const separate = 'Outside the total: D (−2.00 kg CO2-Eq).'
    const taken = 'This total counts amounts below zero: E (−4.00 kg CO2-Eq).'
    const result = held.value.blocks.result as HydratedHeadline
    const withApart = { ...result, separate, taken }
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: { ...held.value, blocks: { ...held.value.blocks, result: withApart } },
    })
    renderAt(address, <Screens />)
    const separateNode = await screen.findByText(separate)
    const takenNode = screen.getByText(taken)
    expect(separateNode.compareDocumentPosition(takenNode) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('shows a headline s taken line in the place of an absent separate line', async () => {
    const taken = 'This total counts amounts below zero: E (−4.00 kg CO2-Eq).'
    const result = held.value.blocks.result as HydratedHeadline
    const withoutApart = { ...result, separate: '', taken }
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: { ...held.value, blocks: { ...held.value.blocks, result: withoutApart } },
    })
    renderAt(address, <Screens />)
    const takenNode = await screen.findByText(taken)
    expect(takenNode.previousElementSibling?.textContent).toBe(result.per)
  })

  it('draws a table s notes under its caption', async () => {
    const note = 'Each row is a share of the total; the rows add up to the total.'
    drawsComparison({ ...comparison(2, 2), notes: [note] })
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const block = blockNamed('cases')
    const caption = within(block).getByText(/Cases/)
    const printed = within(block).getByText(note)
    expect(caption.compareDocumentPosition(printed) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('says when a report names a look the server holds not', async () => {
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        look: {
          name: 'sepia',
          held: false,
          under: 'plain',
          looks: ['declaration', 'plain', 'technical'],
          settings: held.value.look.settings,
        },
      },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByText('look sepia is not held')).toBeInTheDocument()
    expect(screen.queryByText('look plain is not held')).toBeNull()
  })

  it('numbers and captions each figure and table, and prints the server cells', async () => {
    renderAt(address, <Screens />)
    await screen.findByText('Figure 1.5')
    const figure = blockNamed('processes')
    expect(within(figure).getByText('Climate change of widget, by process')).toBeInTheDocument()
    const processes = held.value.blocks.processes as HydratedTable
    const bars = processes.drawn[0]
    if (bars.form !== 'bars') throw new Error('the process block draws bars')
    const name = bars.panels.map((panel) => panel.bars.map((bar) => bar.label + ': ' + [bar.printed, bar.share].filter((part) => part !== '').join(', ')).join('; ')).join('; ') + '; ' + held.value.words.total + ': ' + bars.total
    expect(within(figure).getByRole('img', { name })).toBeInTheDocument()
    expect(within(figure).getByText('3.20')).toBeInTheDocument()
    expect(
      within(figure).getByText('77.0\u202f%', {
        normalizer: getDefaultNormalizer({ collapseWhitespace: false }),
      })
    ).toBeInTheDocument()
    expect(within(figure).getByText('Total 4.16 kg CO2-Eq · gwp: Climate change · fixture')).toBeInTheDocument()
    expect(screen.getByText('Table 1.1')).toBeInTheDocument()
    expect(screen.getByText('Table 1.2')).toBeInTheDocument()
    const scores = blockNamed('scores')
    expect(within(scores).getByText('Scores of each source')).toBeInTheDocument()
    const header = within(scores).getByRole('columnheader', { name: /Climate change/ })
    expect(header).toHaveAttribute('title', 'gwp > climate change > GWP100')
    expect(within(header).getByText('kg CO2-Eq')).toBeInTheDocument()
    expect(within(scores).getByRole('cell', { name: '4.16' })).toBeInTheDocument()
    expect(within(scores).queryAllByRole('img')).toHaveLength(0)
    const sources = blockNamed('sources')
    expect(within(sources).getByText('Sources')).toBeInTheDocument()
    expect(within(sources).getAllByText(held.value.sources[0].content_hash).length).toBeGreaterThan(0)
    expect(within(sources).getAllByRole('cell', { name: 'widget' })[0]).not.toHaveClass('whitespace-nowrap')
    expect(within(sources).getByRole('cell', { name: '1' })).toHaveClass('whitespace-nowrap')
  })

  it('draws the lead, the table and the listed fields of a source table', async () => {
    const base = held.value.blocks.sources as HydratedTable
    const block: HydratedTable = {
      ...base,
      lead: [
        { text: 'The 2 sources read ', style: 'plain' },
        { text: 'Cátodo de cobre', style: 'strong' },
        { text: ' on fixture, for 1 kilogram, at the hash ', style: 'plain' },
        { text: held.value.sources[0].content_hash, style: 'code' },
        { text: '. All are read and current.', style: 'plain' },
      ],
      listed: [
        { number: 1, label: 'Caso base', fields: [{ key: 'declared unit', value: 'un kilogramo de cátodo' }] },
      ],
      columns: [
        { key: 'number', label: '', short_label: '', unit: null, separate: false },
        { key: 'label', label: 'Source', short_label: 'Source', unit: null, separate: false },
        { key: 'role', label: 'Role', short_label: 'Role', unit: null, separate: false },
      ],
      rows: [
        { key: 'a', label: 'Caso base', cells: [1.0, 'Caso base', 'baseline'], printed: ['1', 'Caso base', 'baseline'], terms: [null, null, null], unit: null, method_id: null, family: null, separate: false },
        { key: 'b', label: 'PPA solar 60%', cells: [2.0, 'PPA solar 60%', 'scenario'], printed: ['2', 'PPA solar 60%', 'scenario'], terms: [null, null, null], unit: null, method_id: null, family: null, separate: false },
      ],
    }
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: { ...held.value, blocks: { ...held.value.blocks, sources: block } },
    })
    renderAt(address, <Screens />)
    await screen.findByText('Table 1.1')
    const drawn = blockNamed('sources')
    const strong = within(drawn).getByText('Cátodo de cobre')
    expect(strong.tagName).toBe('STRONG')
    const code = within(drawn).getByText(held.value.sources[0].content_hash)
    expect(code.tagName).toBe('CODE')
    const table = within(drawn).getByRole('table')
    expect(within(drawn).getByText('1 Caso base')).toBeInTheDocument()
    expect(within(drawn).getByText('declared unit')).toBeInTheDocument()
    expect(within(drawn).getByText('un kilogramo de cátodo')).toBeInTheDocument()
    const caption = within(drawn).getByText('Table 1.1')
    expect(strong.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(table.compareDocumentPosition(caption) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('captions a Spanish report in Spanish', async () => {
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: { ...held.value, words: { ...held.value.words, table: 'Tabla', figure: 'Figura' } },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByText('Figura 1.5')).toBeInTheDocument()
    expect(screen.getByText('Tabla 1.1')).toBeInTheDocument()
    expect(screen.getByText('Tabla 1.2')).toBeInTheDocument()
    expect(screen.queryByText(/^(Table|Figure) /)).toBeNull()
  })

  it('names a gate finding by the label the core gives it', async () => {
    const gate = held.value.blocks.gate as HydratedGate
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        blocks: {
          ...held.value.blocks,
          gate: {
            ...gate,
            findings: gate.findings.map((finding) => ({
              ...finding,
              check_label: finding.check === 'hash_currency' ? 'Moneda del hash' : 'Estado de las fuentes',
            })),
          },
        },
      },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByText('Moneda del hash')).toBeInTheDocument()
    expect(screen.getByText('Estado de las fuentes')).toBeInTheDocument()
    expect(screen.queryByText('hash_currency')).toBeNull()
    expect(screen.queryByText('source_states')).toBeNull()
  })

  it('keeps the contents rail in view', async () => {
    renderAt(address, <Screens />)
    const rail = await screen.findByRole('navigation', { name: 'Contents' })
    expect(rail).toHaveClass('sticky')
    expect(rail).toHaveClass('top-0')
    expect(rail).toHaveClass('max-h-screen')
    expect(rail).toHaveClass('overflow-y-auto')
  })

  it('shows where a cited figure came from', async () => {
    renderAt(address, <Screens />)
    const mark = await screen.findByText('97.6\u202f%', {
      normalizer: getDefaultNormalizer({ collapseWhitespace: false }),
    })
    fireEvent.focus(mark)
    expect(
      await screen.findByText(
        /^sum of share of electricity production \[GLO\] 77.0\u202f% and share of steel production/,
        { normalizer: getDefaultNormalizer({ collapseWhitespace: false }) }
      )
    ).toBeInTheDocument()
    expect(await screen.findAllByText('block Climate change of widget, by process')).toHaveLength(2)
    expect(screen.getAllByText('source widget at ' + held.value.sources[0].short_hash)).toHaveLength(2)
  })

  it('draws the gap of a block that answers nothing, and no table', async () => {
    unanswered()
    renderAt(address, <Screens />)
    await screen.findByText('Draft · incomplete')
    const drawn = blockNamed('study')
    expect(within(drawn).queryByRole('table')).toBeNull()
    expect(within(drawn).queryByText(/^(Table|Figure) /)).toBeNull()
    expect(within(drawn).queryByText(REASON)).toBeNull()
  })

  it('draws the gap in place of a missing figure and folds the engine reason under Details', async () => {
    unanswered()
    renderAt(address, <Screens />)
    await screen.findByText('Draft · incomplete')
    const drawn = blockNamed('study')
    expect(within(drawn).getByText(GAP)).toBeInTheDocument()
    expect(within(drawn).queryByText(REASON)).toBeNull()
    fireEvent.click(within(drawn).getByRole('button', { name: 'Details' }))
    expect(await within(drawn).findByText(REASON)).toBeInTheDocument()
  })

  it('draws the gap line of a prompt and not the prompt', async () => {
    prompted()
    renderAt(address, <Screens />)
    const drawn = (await screen.findByText('This text is not written yet.')).closest('[data-block]') as HTMLElement
    expect(within(drawn).queryByText(PROMPT)).toBeNull()
    expect(within(drawn).queryByText(/the text is still to be written/)).toBeNull()
    expect(within(drawn).queryByRole('button', { name: 'Details' })).toBeNull()
  })

  it('opens a report that does not pass with the draft banner, each item linked to its section', async () => {
    const { item, section } = unanswered()
    renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const name = section.number + ' ' + section.title + ' — ' + item.caption
    expect(screen.getByRole('link', { name })).toHaveAttribute('href', address + '#section-' + section.id)
  })

  it('draws three groups as three closed details named by their sentence and count', async () => {
    drafted([
      {
        text: 'EcoSemantic does not compute this kind of figure.',
        count: '2 parts',
        parts: [
          { section_id: 'findings', block_id: 'one', name: '1 Findings — One', reason: 'first reason' },
          { section_id: 'findings', block_id: 'two', name: '1 Findings — Two', reason: 'second reason' },
        ],
      },
      {
        text: 'This text is not written yet.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'read', name: '1 Findings — Text', reason: 'still to be written' }],
      },
      {
        text: 'A check this report runs fails.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'gate', name: '1 Findings — gate', reason: null }],
      },
    ])
    renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const box = screen.getByText('Draft · incomplete').parentElement as HTMLElement
    expect(box.querySelectorAll('details')).toHaveLength(3)
    for (const [sentence, count] of [
      ['EcoSemantic does not compute this kind of figure.', '2 parts'],
      ['This text is not written yet.', '1 part'],
      ['A check this report runs fails.', '1 part'],
    ]) {
      const summary = screen.getByText(sentence, { selector: 'summary' })
      const details = summary.closest('details') as HTMLDetailsElement
      expect(details).not.toBeNull()
      expect(details.tagName).toBe('DETAILS')
      expect(details.open).toBe(false)
      expect(details).not.toHaveAttribute('aria-label')
      expect(summary.textContent).toBe(sentence + ' ' + count)
      expect(summary.querySelector('span')).toHaveClass('font-normal')
    }
  })

  it('stands a lone group open', async () => {
    drafted([
      {
        text: 'This text is not written yet.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'read', name: '1 Findings — Text', reason: 'still to be written' }],
      },
    ])
    renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const summary = screen.getByText('This text is not written yet.', { selector: 'summary' })
    const details = summary.closest('details') as HTMLDetailsElement
    expect(summary.textContent).toBe('This text is not written yet. 1 part')
    expect(details.open).toBe(true)
  })

  it('opens a closed group by clicking its summary, showing its links and reasons', async () => {
    drafted([
      {
        text: 'This text is not written yet.',
        count: '2 parts',
        parts: [
          { section_id: 'findings', block_id: 'read', name: '1 Findings — Text', reason: 'the text is still to be written: Write this.' },
          { section_id: 'uncertainty', block_id: 'study', name: '1 Uncertainty — Monte Carlo spread of widget', reason: 'the store lists no run r' },
        ],
      },
      {
        text: 'A check this report runs fails.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'gate', name: '1 Findings — gate', reason: null }],
      },
    ])
    renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const summary = screen.getByText('This text is not written yet.', { selector: 'summary' })
    const details = summary.closest('details') as HTMLDetailsElement
    expect(summary.textContent).toBe('This text is not written yet. 2 parts')
    expect(details.open).toBe(false)
    fireEvent.click(summary)
    expect(details.open).toBe(true)
    expect(within(details).getByRole('link', { name: '1 Findings — Text' })).toHaveAttribute('href', address + '#section-findings')
    expect(within(details).getByRole('link', { name: '1 Uncertainty — Monte Carlo spread of widget' })).toHaveAttribute('href', address + '#section-uncertainty')
    expect(within(details).getByText('the text is still to be written: Write this.')).toBeInTheDocument()
    expect(within(details).getByText('the store lists no run r')).toBeInTheDocument()
  })

  it('prints no reason for a part whose reason is absent', async () => {
    drafted([
      {
        text: 'A check this report runs fails.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'gate', name: '1 Findings — gate', reason: null }],
      },
    ])
    renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const summary = screen.getByText('A check this report runs fails.', { selector: 'summary' })
    const details = summary.closest('details') as HTMLDetailsElement
    expect(summary.textContent).toBe('A check this report runs fails. 1 part')
    const item = within(details).getByRole('listitem')
    expect(item.textContent).toBe('1 Findings — gate')
    expect(within(details).queryByText('null')).toBeNull()
  })

  it('draws a gate standing in two groups', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {})
    drafted([
      {
        text: 'The title of this block is not shown: it cites a figure the report does not hold or cannot work out.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'gate', name: '1 Findings — gate', reason: 'total:parts: the report holds no value for total:parts' }],
      },
      {
        text: 'A check this report runs fails.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'gate', name: '1 Findings — gate', reason: null }],
      },
    ])
    renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const box = screen.getByText('Draft · incomplete').parentElement as HTMLElement
    expect(box.querySelectorAll('details')).toHaveLength(2)
    const titledSummary = screen.getByText(
      'The title of this block is not shown: it cites a figure the report does not hold or cannot work out.',
      { selector: 'summary' },
    )
    const titled = titledSummary.closest('details') as HTMLDetailsElement
    const failedSummary = screen.getByText('A check this report runs fails.', { selector: 'summary' })
    const failed = failedSummary.closest('details') as HTMLDetailsElement
    expect(titledSummary.textContent).toBe(
      'The title of this block is not shown: it cites a figure the report does not hold or cannot work out. 1 part',
    )
    expect(failedSummary.textContent).toBe('A check this report runs fails. 1 part')
    expect(within(titled).getByRole('link', { name: '1 Findings — gate' })).toHaveAttribute('href', address + '#section-findings')
    expect(within(failed).getByRole('link', { name: '1 Findings — gate' })).toHaveAttribute('href', address + '#section-findings')
    expect(within(titled).getByText('total:parts: the report holds no value for total:parts')).toBeInTheDocument()
    expect(error.mock.calls.some((call) => String(call[0]).includes('same key'))).toBe(false)
    error.mockRestore()
  })

  it('prints a name and reason holding markup as text', async () => {
    const payload = '<img src=x onerror=alert(1)>'
    const name = '1 Findings — ' + payload
    drafted([
      {
        text: 'This text is not written yet.',
        count: '1 part',
        parts: [{ section_id: 'findings', block_id: 'read', name, reason: payload }],
      },
    ])
    renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const box = screen.getByText('Draft · incomplete').parentElement as HTMLElement
    expect(within(box).getByRole('link', { name })).toBeInTheDocument()
    expect(within(box).getByText(payload)).toBeInTheDocument()
    expect(box.querySelector('img')).toBeNull()
  })

  it('passes axe over the draft box with groups', async () => {
    drafted([
      {
        text: 'This text is not written yet.',
        count: '2 parts',
        parts: [
          { section_id: 'findings', block_id: 'read', name: '1 Findings — Text', reason: 'the text is still to be written: Write this.' },
          { section_id: 'findings', block_id: 'gate', name: '1 Findings — gate', reason: null },
        ],
      },
    ])
    const view = renderAt(address, <Screens />)
    expect(await screen.findByText('Draft · incomplete')).toBeInTheDocument()
    const box = screen.getByText('Draft · incomplete').parentElement as HTMLElement
    await expectNoAxeViolations(box)
    expect(view.container).toContainElement(box)
  })

  it('shows passes for a report with no gate whose blocks all draw', async () => {
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: { ...held.value, check: { ...held.value.check, gates: [], passed: true } },
    })
    renderAt(address, <Screens />)
    expect(await screen.findByText('passes')).toBeInTheDocument()
    expect(screen.queryByText('fails')).toBeNull()
  })

  it('goes to the edit view, History and the exports', async () => {
    renderAt(address, <Screens />)
    expect(await screen.findByRole('link', { name: 'Edit' })).toHaveAttribute('href', address + '/edit')
    expect(screen.getByRole('link', { name: 'History' })).toHaveAttribute('href', address + '/history')
    expect(screen.getByRole('link', { name: 'Reports ›' })).toHaveAttribute('href', '/reports')
    fireEvent.keyDown(screen.getByRole('button', { name: 'Export' }), { key: 'Enter' })
    const exported = await screen.findByRole('menuitem', { name: 'PDF' })
    expect(exported).toHaveAttribute('href', '/api/reports/' + held.value.document.id + '/export?format=pdf')
    expect(screen.getByRole('menuitem', { name: 'Excel' })).toHaveAttribute('href', '/api/reports/' + held.value.document.id + '/export?format=xlsx')
    expect(screen.getByRole('menuitem', { name: 'JSON' })).toHaveAttribute('href', '/api/reports/' + held.value.document.id + '/export?format=json')
    expect(screen.queryByRole('menuitem', { name: 'HTML' })).toBeNull()
    expect(screen.queryByRole('menuitem', { name: 'View report' })).toBeNull()
  })

  it('stands two half-width items to a row from 64rem, and gives a table of seven columns the whole width', async () => {
    const half: ReportBlock = { kind: 'source_table', id: 'half', title: 'Half', width: 'half' }
    const full: ReportBlock = { kind: 'source_table', id: 'full', title: 'Full', width: 'half' }
    const sourceTable = held.value.blocks.sources as HydratedTable
    const columns = Array.from({ length: 7 }, (_, at) => ({ key: 'c' + at, label: 'c' + at, short_label: 'c' + at, unit: null, separate: false }))
    const wide: HydratedTable = {
      ...sourceTable,
      id: 'full',
      columns,
      rows: sourceTable.rows.map((row) => ({
        ...row,
        cells: columns.map(() => 'held'),
        printed: columns.map(() => 'held'),
        terms: columns.map(() => null),
      })),
    }
    const items: SectionItem[] = [
      { id: 'half', number: '1.1', label: 'table', caption: 'Half', footnote: null, chart: null, table: true, width: 'half', gap: null, layout: layoutFor(sourceTable) },
      { id: 'full', number: '1.2', label: 'table', caption: 'Full', footnote: null, chart: null, table: true, width: 'half', gap: null, layout: layoutFor(wide) },
    ]
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        opening: null,
        document: { ...held.value.document, groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', blocks: [half, full] }] },
        blocks: { half: { ...held.value.blocks.scores, id: 'half' }, full: wide },
        sections: [{ id: 'findings', number: '1', appendix: false, title: 'Findings', description: '', items }],
      },
    })
    renderAt(address, <Screens />)
    await screen.findByText('Table 1.1')
    expect(blockNamed('half').parentElement).toHaveClass('@container')
    expect(blockNamed('half').parentElement).not.toHaveClass('@5xl:col-span-2')
    expect(blockNamed('full').parentElement).toHaveClass('@5xl:col-span-2')
  })

  it('draws a study as an interval around its median, from the printed cells', async () => {
    const block: HydratedTable = {
      form: 'table',
      kind: 'sensitivity',
      id: 'study',
      title: 'Study',
      state: 'ok',
      causes: [],
      reason: null,
      method_id: 'm_bff077f3bd',
      total: null,
      columns: [
        { key: 'median', label: 'median', short_label: 'median', unit: 'kg CO2-Eq', separate: false },
        { key: 'p2_5', label: '2.5th percentile', short_label: '2.5th percentile', unit: 'kg CO2-Eq', separate: false },
        { key: 'p97_5', label: '97.5th percentile', short_label: '97.5th percentile', unit: 'kg CO2-Eq', separate: false },
        { key: 'n', label: 'draws', short_label: 'draws', unit: null, separate: false },
      ],
      rows: [
        {
          key: 'climate',
          label: 'Climate change',
          cells: [4.16, 3.02, 5.87, 400],
          printed: ['4.16', '3.02', '5.87', '400'],
          terms: [null, null, null, null],
          unit: 'kg CO2-Eq',
          method_id: 'm_bff077f3bd',
          family: 'ef v3.1, gwp',
          separate: false,
        },
      ],
      missing: [],
      notes: [],
      lead: [],
      listed: [],
      drawn: [
        {
          form: 'interval',
          scale: { low: 0, high: 6, zero: 0, ticks: [{ at: 0, printed: '0' }, { at: 0.5, printed: '3' }] },
          rows: [{ key: 'climate', label: 'Climate change', low: 0.1, mid: 0.4, high: 0.8, printed: ['4.16', '3.02', '5.87', '400'] }],
          heads: ['median', '2.5th percentile', '97.5th percentile', 'draws'],
          unit: 'kg CO2-Eq',
        },
      ],
      unprinted: [],
      separate: [],
    }
    const item: SectionItem = {
      id: 'study',
      number: '2.1',
      label: 'figure',
      caption: 'Monte Carlo spread of widget',
      footnote: null,
      chart: 'interval',
      table: false,
      width: 'full',
      gap: null,
      layout: layoutFor(block),
    }
    vi.mocked(api.report).mockResolvedValue({
      ...held,
      value: {
        ...held.value,
        blocks: { ...held.value.blocks, study: block },
        sections: [{ id: 'cases', number: '2', appendix: false, title: 'Cases', description: '', items: [item] }],
      },
    })
    renderAt(address, <Screens />)
    const drawn = (await screen.findByText('Figure 2.1')).closest('[data-block]') as HTMLElement
    expect(within(drawn).getByRole('img', { name: 'Climate change: median 4.16 kg CO2-Eq, 2.5th percentile 3.02, 97.5th percentile 5.87, draws 400' })).toBeInTheDocument()
    expect(within(drawn).getByText('4.16')).toBeInTheDocument()
    expect(within(drawn).getByText('3.02')).toBeInTheDocument()
    expect(within(drawn).getByText('5.87')).toBeInTheDocument()
    expect(within(drawn).getByText('median')).toBeInTheDocument()
    expect(within(drawn).getByText('2.5th percentile')).toBeInTheDocument()
    expect(within(drawn).getByText('97.5th percentile')).toBeInTheDocument()
    expect(within(drawn).getByText('kg CO2-Eq')).toBeInTheDocument()
    expect(within(drawn).getByText('draws')).toBeInTheDocument()
    expect(within(drawn).getByText('400')).toBeInTheDocument()
  })

  it('draws a comparison of three sources against eight indicators with the indicators as rows', async () => {
    drawsComparison(comparison(3, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const headers = within(drawn).getAllByRole('columnheader')
    expect(headers.map((header) => header.textContent)).toEqual(SOURCE_LABELS.slice(0, 3))
    const row = within(drawn).getByRole('rowheader', { name: /^Ozone depletion/ })
    expect(row).toHaveAttribute('title', 'ef v3.1 > Ozone depletion')
    expect(within(row).getByText('kg CO2-Eq')).toBeInTheDocument()
    expect(within(row.closest('tr') as HTMLElement).getByRole('cell', { name: '2.1' })).toHaveClass('whitespace-nowrap')
    expect(within(row.closest('tr') as HTMLElement).getByRole('cell', { name: '0.1' })).toBeInTheDocument()
  })

  it('never breaks a number and lets a text cell of a transposed table wrap', async () => {
    const block = comparison(3, 8)
    block.rows[1] = {
      ...block.rows[1],
      cells: block.rows[1].cells.map((cell, at) => (at === 2 ? 'sin dato' : cell)),
      printed: block.rows[1].printed.map((value, at) => (at === 2 ? 'sin dato' : value)),
    }
    drawsComparison(block)
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const row = within(drawn).getByRole('rowheader', { name: /^Ionising radiation/ }).closest('tr') as HTMLElement
    const cells = within(row).getAllByRole('cell')
    expect(cells[0]).toHaveClass('whitespace-nowrap')
    expect(cells[1]).not.toHaveClass('whitespace-nowrap')
  })

  it('keeps a comparison of eight sources and eight indicators as its indicators stand', async () => {
    drawsComparison(comparison(8, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const headers = within(drawn).getAllByRole('columnheader')
    expect(headers).toHaveLength(8)
    expect(within(headers[0]).getByText('Climate change')).toBeInTheDocument()
    const upright = within(drawn).getByRole('rowheader', { name: 'Electromovilidad' })
    expect(within(upright.closest('tr') as HTMLElement).getByRole('cell', { name: '0.3' })).toHaveClass('whitespace-nowrap')
  })

  it('stacks a transposed comparison of five sources as each indicator over its sources', async () => {
    drawsComparison(comparison(5, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const headings = within(drawn)
      .getAllByText('Ozone depletion')
      .filter((node) => node.tagName === 'P')
    expect(headings).toHaveLength(1)
    const stacked = headings[0].parentElement as HTMLElement
    expect(headings[0].nextElementSibling?.textContent).toBe('kg CO2-Eq')
    expect(within(stacked).getByText('Electromovilidad:')).toBeInTheDocument()
    expect(within(stacked).getByText('2.1')).toBeInTheDocument()
    expect(within(stacked).getByText('Hidrógeno verde:')).toBeInTheDocument()
  })

  it('draws a wide table whole inside a box that scrolls sideways', async () => {
    drawsComparison(comparison(11, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const table = within(drawn).getByRole('table')
    const box = table.parentElement as HTMLElement
    expect(box).toHaveClass('w-full', 'overflow-x-auto')
    expect(within(drawn).getAllByRole('columnheader')).toHaveLength(8)
    expect(Array.from(drawn.querySelectorAll('p')).some((node) => node.textContent === 'Ozone depletion')).toBe(false)
    expect(readFileSync(BLOCKS, 'utf8')).not.toContain('TRANSPOSE_FROM')
  })

  it('draws a matrix with its unit under the name and no unit column, inside a scrolling box', async () => {
    drawsMatrix(matrixTable(6))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('matrix')
    const table = within(drawn).getByRole('table')
    expect(table.parentElement).toHaveClass('w-full', 'overflow-x-auto')
    expect(table).not.toHaveClass('table-fixed')
    expect(within(drawn).queryByRole('columnheader', { name: 'Unit' })).toBeNull()
    const row = within(drawn).getByRole('rowheader', { name: /Climate change/ })
    expect(row).toHaveClass('sticky', 'left-0', 'bg-background', 'min-w-[7rem]', 'break-words')
    const unit = within(row).getByText('kg CO2-Eq')
    expect(unit).toHaveClass('block', 'text-[11px]', 'text-muted-foreground')
    const figure = within(drawn).getByRole('cell', { name: '1.00' })
    expect(figure).toHaveClass('text-right', 'whitespace-nowrap')
    const head = within(drawn).getByRole('columnheader', { name: 'Stage 5' })
    expect(head).toHaveClass('text-right')
    expect(head).not.toHaveClass('break-words')
  })

  it('right-aligns a stage matrix column that says not declared in every row', async () => {
    const block = matrixTable(2)
    block.columns = [
      block.columns[0],
      { key: 'missing', label: 'Missing', short_label: 'Missing', unit: null, separate: false },
      ...block.columns.slice(2),
    ]
    block.rows = block.rows.map((row) => ({
      ...row,
      cells: [row.cells[0], 'not declared', ...row.cells.slice(2)],
      printed: [row.printed[0], 'not declared', ...row.printed.slice(2)],
      terms: [row.terms[0], null, ...row.terms.slice(2)],
    }))
    drawsMatrix(block)
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('matrix')
    expect(within(drawn).getByRole('columnheader', { name: 'Missing' })).toHaveClass('text-right')
    expect(within(drawn).getByRole('cell', { name: 'not declared' })).toHaveClass('text-right', 'tabular-nums')
  })

  it('draws the rule beside the first column reported separately in a matrix and no other', async () => {
    drawsHandTable(separateColumnsMatrix())
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('matrixHand')
    const headers = within(drawn).getAllByRole('columnheader')
    expect(headers.map((head) => head.classList.contains('border-l-2'))).toEqual([
      false,
      false,
      false,
      true,
      false,
    ])
    const rows = Array.from(drawn.querySelectorAll('tbody tr'))
    expect(rows).toHaveLength(2)
    for (const row of rows) {
      const cells = Array.from(row.querySelectorAll('td'))
      expect(cells.map((cell) => cell.classList.contains('border-l-2'))).toEqual([
        false,
        false,
        false,
        true,
        false,
      ])
    }
  })

  it('draws the thick rule above the first row reported separately alone', async () => {
    drawsHandTable(separateRowsTable())
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const rows = Array.from(blockNamed('rowsHand').querySelectorAll('tbody tr'))
    expect(rows.map((row) => row.classList.contains('border-t-2'))).toEqual([
      false,
      false,
      true,
      false,
    ])
    expect(rows.map((row) => row.classList.contains('border-t'))).toEqual([
      true,
      true,
      false,
      true,
    ])
  })

  it('draws the thick rule above the first row reported separately alone in the narrow form', async () => {
    drawsHandTable(separateRowsTable())
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const narrow = Array.from(blockNamed('rowsHand').querySelectorAll('div')).filter((one) =>
      one.className.startsWith('flex flex-col gap-0.5 border-b'),
    )
    expect(narrow).toHaveLength(4)
    expect(narrow.map((row) => row.classList.contains('border-t-2'))).toEqual([
      false,
      false,
      true,
      false,
    ])
  })

  it('draws the recorded parameter table with its value right-aligned and its unit column', async () => {
    renderAt(address, <Screens />)
    await waitFor(() => blockNamed('parameters'))
    const drawn = blockNamed('parameters')
    expect(within(drawn).getAllByRole('columnheader').map((head) => head.textContent)).toEqual([
      'What it is',
      'Value',
      'Unit',
      'Spread',
      'Cases',
    ])
    expect(within(drawn).getByRole('columnheader', { name: 'Value' })).toHaveClass('text-right')
    expect(within(drawn).getByRole('columnheader', { name: 'Unit' })).toHaveClass('text-left')
    expect(within(drawn).getAllByRole('rowheader').map((row) => row.textContent)).toEqual([
      'frame_mass',
      'frame_steel',
    ])
    const row = within(drawn).getAllByRole('row')[1]
    expect(within(row).getByRole('cell', { name: 'frame per widget' })).toHaveClass('text-left')
    expect(within(row).getByRole('cell', { name: '0.250' })).toHaveClass('text-right')
    expect(within(row).getByRole('cell', { name: 'kilogram' })).toHaveClass('text-left')
    expect(within(row).getByRole('cell', { name: 'fixed' })).toHaveClass('whitespace-nowrap')
  })

  it('lets a wide table keep its width and scroll sideways', async () => {
    drawsComparison(comparison(11, 8))
    renderAt(address, <Screens />)
    await screen.findByText('Table 2.1')
    const drawn = blockNamed('cases')
    const table = within(drawn).getByRole('table')
    const box = table.parentElement as HTMLElement
    expect(table).toHaveClass('table-fixed', 'min-w-full')
    expect(table).not.toHaveClass('w-max')
    expect(table).toHaveStyle({ width: '68rem' })
    expect(box).toHaveClass('overflow-x-auto')
    expect(within(drawn).getByRole('rowheader', { name: /^Electromovilidad/ })).toHaveClass('w-[12rem]')
    expect(within(drawn).getAllByRole('columnheader')[0]).toHaveClass('w-[7rem]')
    for (const heading of Array.from(drawn.querySelectorAll('th'))) {
      expect(heading.className).not.toContain('overflow-wrap:anywhere')
      expect(heading).toHaveClass('break-words')
    }
  })

  it('breaks no heading inside a word', async () => {
    renderAt(address, <Screens />)
    await screen.findByText('Table 1.1')
    const headings = Array.from(document.querySelectorAll('table th'))
    expect(headings.length).toBeGreaterThan(0)
    for (const heading of headings) {
      expect(heading.className).not.toContain('overflow-wrap:anywhere')
      if (heading.closest('[data-block="matrix"]') !== null && heading.getAttribute('scope') === 'col') {
        expect(heading).toHaveClass('whitespace-normal')
        expect(heading).not.toHaveClass('break-words')
      } else {
        expect(heading).toHaveClass('break-words')
      }
    }
  })

  it('aligns text left and numbers right', async () => {
    renderAt(address, <Screens />)
    await screen.findByText('Table 1.1')
    const drawn = blockNamed('sources')
    expect(within(drawn).getAllByRole('cell', { name: 'widget' })[0]).toHaveClass('text-left')
    expect(within(drawn).getByRole('columnheader', { name: 'Case' })).toHaveClass('text-left')
    expect(within(drawn).getByRole('cell', { name: '1' })).toHaveClass('text-right')
  })

  it('folds the contents into a disclosure below 64rem', async () => {
    window.innerWidth = 700
    renderAt(address, <Screens />)
    expect(await screen.findByRole('button', { name: 'Contents' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Contents' })).toBeNull()
    window.innerWidth = 1024
  })
})

describe('a report deleted while it is read', () => {
  const gone: Answer<ListedReport[]> = {
    ...deletedListed,
    value: [{ ...deletedListed.value[0], id: held.value.document.id, title: held.value.document.title }],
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

  it('follows a deletion of the report it is open on', async () => {
    renderAt(
      address,
      <>
        <Screens />
        <Held />
      </>,
    )
    expect(await screen.findByRole('heading', { level: 1, name: held.value.document.title })).toBeInTheDocument()
    vi.mocked(api.report).mockRejectedValue(
      new ApiError(404, { error: 'not_found', message: 'report ' + held.value.document.id + ' is deleted; restore_report brings it back', details: {} }),
    )
    act(() => FakeSource.instances[0].emit('report', { kind: 'report', product_system_id: null, report_id: held.value.document.id }))
    await act(() => new Promise(requestAnimationFrame))
    expect(await screen.findByText('This report is deleted.')).toBeInTheDocument()
    vi.mocked(api.report).mockResolvedValue(held)
    vi.mocked(api.restoreReport).mockResolvedValue({ value: held.value.document, logged: held.value.log[0], view_url: null, hint: null })
    fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
    await waitFor(() => expect(api.restoreReport).toHaveBeenCalledWith(held.value.document.id, { actor: 'Carlos', base: 2 }))
    expect(await screen.findByRole('heading', { level: 1, name: held.value.document.title })).toBeInTheDocument()
  })
})
