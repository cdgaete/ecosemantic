/// <reference types="node" />
import { readFileSync } from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'

import { createElement } from 'react'
import { fireEvent, render, waitFor } from '@testing-library/react'

import type { BarsChart, Chart as ChartData, DistributionChart, HydratedNarrative, HydratedTable, IntervalChart, PointsChart, ReportAnswer, ReportWords, SectionItem, StepsChart, WaterfallChart } from '@/api/types'
import { Chart as ReportChart } from '@/editors/reports/Charts'

import panelComparison from './fixtures/panel_comparison.json'
import panelContributionAvoided from './fixtures/panel_contribution_avoided.json'
import panelContributionPath from './fixtures/panel_contribution_path.json'
import panelContributionStage from './fixtures/panel_contribution_stage.json'
import panelContribution from './fixtures/panel_contribution.json'
import panelImpact from './fixtures/panel_impact.json'
import panelImpactCases from './fixtures/panel_impact_cases.json'
import panelImpactOne from './fixtures/panel_impact_one.json'
import panelInventory from './fixtures/panel_inventory.json'
import panelInventoryMore from './fixtures/panel_inventory_more.json'
import panelReport from './fixtures/panel_report.json'
import panelReportDraft from './fixtures/panel_report_draft.json'
import { expectNoAxeViolations } from './axe'
import reportFixture from './fixtures/report.json'

type Render = (content: unknown, panel?: unknown) => void

type Sent = { jsonrpc: string; id?: number; method: string; params?: Record<string, unknown> }

type Reply = { result: unknown } | { error: { code: number; message: string } }

const REPORT = reportFixture as unknown as ReportAnswer
const PANEL_FIXTURES: Record<string, unknown> = {
  impact: panelImpact,
  contribution: panelContribution,
  comparison: panelComparison,
  inventory: panelInventory,
  report: { structuredContent: reportFixture, _meta: panelReport._meta },
}

type PanelRowInput = {
  key: string
  label: string
  under: string
  printed: string
  unit: string
  share: string
  level: number
  separate: boolean
  future?: string
}

type PanelBodyInput = {
  title: string
  headline: { printed: string; unit: string } | null
  facts: string[]
  charts: unknown[]
  words: Record<string, string>
  rows_heading: string
  rows_line: string
  rows: PanelRowInput[]
  notes: string[]
  warnings: string[]
  future?: string
}

type PanelInput = {
  place: string
  result: string | null
  reports: boolean
  body: PanelBodyInput | null
  again?: unknown
  future?: string
}

type PanelFixture = {
  structuredContent: { view_url: string | null; [key: string]: unknown }
  _meta: { 'ecosemantic/panel': PanelInput }
}

function fixtureOf(fixture: unknown): PanelFixture {
  return structuredClone(fixture) as unknown as PanelFixture
}

function rowOf(fields: Partial<PanelRowInput> = {}): PanelRowInput {
  return { key: 'k', label: 'Label', under: '', printed: '1.000', unit: 'kg', share: '', level: 0, separate: false, ...fields }
}

const here = path.dirname(url.fileURLToPath(import.meta.url))
const PANELS = path.resolve(here, '../../mcp/ecosemantic/mcp/panels')

function panelVersion(): string {
  const manifest = readFileSync(path.resolve(here, '../../mcp/pyproject.toml'), 'utf8')
  const stated = /^version = "(.+)"$/m.exec(manifest)
  if (stated === null) throw new Error('mcp/pyproject.toml states no version')
  return stated[1]
}

const VERSION = panelVersion()

const observers: ResizeObserverCallback[] = []

class RecordingResizeObserver implements ResizeObserver {
  constructor(callback: ResizeObserverCallback) {
    observers.push(callback)
  }
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

globalThis.ResizeObserver = RecordingResizeObserver

type Opened = { type: string; listener: EventListenerOrEventListenerObject }

let opened: Opened[] = []

function panelDocument(name: string): string {
  const style = readFileSync(path.join(PANELS, 'common.css'), 'utf8')
  const common = readFileSync(path.join(PANELS, 'common.js'), 'utf8')
  return readFileSync(path.join(PANELS, `${name}.html`), 'utf8')
    .replace('/* common style */', style)
    .replace('/* common */', common)
    .replace('__ECOSEMANTIC_VERSION__', VERSION)
}

/** Opens a panel with the message listener, the theme, the style properties and the fonts of the
 * panel opened before it removed, since one document serves every panel of a file. */
function openPanel(name: string): Render {
  for (const one of opened) window.removeEventListener(one.type, one.listener)
  opened = []
  document.documentElement.removeAttribute('data-theme')
  document.documentElement.removeAttribute('style')
  document.getElementById('host-fonts')?.remove()
  const source = panelDocument(name)
  const script = /<script>([\s\S]*)<\/script>/.exec(source)?.[1] ?? ''
  const body = /<body>([\s\S]*)<\/body>/.exec(source)?.[1] ?? ''
  document.body.innerHTML = body.replace(/<script>[\s\S]*<\/script>/, '')
  const adding = window.addEventListener
  const watched = function (type: string, listener: EventListenerOrEventListenerObject, options?: boolean | AddEventListenerOptions): void {
    opened.push({ type, listener })
    adding.call(window, type, listener, options)
  }
  window.addEventListener = watched as unknown as typeof window.addEventListener
  let panel: { render: Render }
  try {
    panel = new Function(`${script}\nreturn { render }`)() as { render: Render }
  } finally {
    window.addEventListener = adding
  }
  return (content, held = null) => panel.render(content, held)
}

/** Renders the report panel and, where its front is shown, presses the action that opens its
 * sections. */
function openReportSections(): Render {
  const render = openPanel('report')
  return (content, held = null) => {
    render(content, held)
    const sections = Array.from(document.querySelectorAll('#actions button')).find(
      (button) => button.textContent === 'Sections',
    )
    if (sections !== undefined) fireEvent.click(sections as HTMLButtonElement)
  }
}

function handPanel(fixture: unknown): void {
  window.dispatchEvent(new MessageEvent('message', { data: { jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: fixture } }))
}

function texts(selector: string): string[] {
  return Array.from(document.querySelectorAll(selector), (element) => element.textContent ?? '')
}

function count(selector: string): number {
  return document.querySelectorAll(selector).length
}

function panelCss(name: string): string {
  const source = panelDocument(name)
  const css = /<style>([\s\S]*?)<\/style>/.exec(source)?.[1]
  if (css === undefined) throw new Error(`the panel ${name} states no style`)
  return css
}

function declarationsOf(css: string, selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const found = new RegExp('(?:^|\\n)[ \\t]*' + escaped + '[ \\t]*\\{([^}]*)\\}').exec(css)
  if (found === null) throw new Error('the style sheet states no rule for ' + selector)
  return found[1]
}

function containerOf(css: string, query: string): string {
  const marker = '@container (' + query + ')'
  const at = css.indexOf(marker)
  if (at < 0) throw new Error('the style sheet states no ' + marker)
  const open = css.indexOf('{', at)
  let depth = 0
  for (let index = open; index < css.length; index++) {
    if (css[index] === '{') depth += 1
    if (css[index] === '}') {
      depth -= 1
      if (depth === 0) return css.slice(open + 1, index)
    }
  }
  throw new Error('the style sheet closes no ' + marker)
}

function installPanelStyle(name: string): void {
  document.getElementById('panel-style')?.remove()
  const style = document.createElement('style')
  style.id = 'panel-style'
  style.textContent = panelCss(name)
  document.head.append(style)
}

function linearChannel(value: number): number {
  const channel = value / 255
  return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
}

function luminanceOf(hex: string): number {
  const value = Number.parseInt(hex.slice(1), 16)
  return 0.2126 * linearChannel((value >> 16) & 255) + 0.7152 * linearChannel((value >> 8) & 255) + 0.0722 * linearChannel(value & 255)
}

function contrastOf(one: string, other: string): number {
  const [lighter, darker] = [luminanceOf(one), luminanceOf(other)].sort((a, b) => b - a)
  return (lighter + 0.05) / (darker + 0.05)
}

afterEach(() => {
  vi.restoreAllMocks()
  document.getElementById('panel-style')?.remove()
})

/** A host that records every message the panel posts and answers the tools it names, each entry a
 * reply or a function of the call that returns one; a tool with no entry stays waiting. */
function answering(replies: Record<string, Reply | (() => Reply)>): Sent[] {
  const sent: Sent[] = []
  vi.spyOn(window.parent, 'postMessage').mockImplementation((message: unknown) => {
    const one = message as Sent
    sent.push(one)
    if (one.method !== 'tools/call') return
    const held = replies[String(one.params?.name)]
    if (held === undefined) return
    const data = { jsonrpc: '2.0', id: one.id, ...(typeof held === 'function' ? held() : held) }
    queueMicrotask(() => window.dispatchEvent(new MessageEvent('message', { data })))
  })
  return sent
}

function calls(sent: Sent[]): Record<string, unknown>[] {
  return sent.filter((one) => one.method === 'tools/call').map((one) => one.params ?? {})
}

/** The replies a host gives to one tool, one per call, in the order the panel makes them. */
function inTurn(replies: Reply[]): () => Reply {
  let at = 0
  return () => {
    const held = replies[at]
    if (held === undefined) throw new Error('the panel called a tool the test answers ' + replies.length + ' times')
    at += 1
    return held
  }
}

function answerOf(content: unknown): Reply {
  return { result: { structuredContent: content } }
}

const REFUSED: Reply = {
  result: {
    isError: true,
    content: [{ type: 'text', text: '{"error":"invalid","message":"the report moved on","details":{}}' }],
  },
}
const HOST_REFUSED: Reply = { error: { code: -32000, message: 'the host refused the call' } }

function captionOf(item: SectionItem): string {
  if (item.number === null) return item.caption
  return (item.label === 'figure' ? 'Figure ' : 'Table ') + item.number + ' ' + item.caption
}

function proseBlock(answer: ReportAnswer, id: string): HydratedNarrative {
  const block = answer.value.blocks[id]
  if (block === undefined || block.form !== 'prose') throw new Error('the report holds no prose ' + id)
  return block
}

function tableBlock(answer: ReportAnswer, id: string): HydratedTable {
  const block = answer.value.blocks[id]
  if (block === undefined || block.form !== 'table') throw new Error('the report holds no table ' + id)
  return block
}

function cardOf(id: string): HTMLElement {
  const card = document.querySelector('[data-block="' + id + '"]')
  if (card === null) throw new Error('the panel drew no card ' + id)
  return card as HTMLElement
}

function answerItemIn(answer: ReportAnswer, id: string): SectionItem {
  const items = answer.value.sections.flatMap((section) => section.items)
  const item = items.find((held) => held.id === id)
  if (item === undefined) throw new Error('the report numbers no item ' + id)
  return item
}

function answerItem(id: string): SectionItem {
  return answerItemIn(REPORT, id)
}

function separateRowsTable(): HydratedTable {
  const columns = ['One', 'Two', 'Three', 'Four'].map((label, at) => ({ key: 'r' + at, label, short_label: label, unit: null, separate: false }))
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
  return { form: 'table', kind: 'contribution', id: 'rowsHand', title: 'Rows', state: 'ok', causes: [], reason: null, method_id: null, total: null, columns, rows, missing: [], notes: [], lead: [], listed: [], drawn: [], unprinted: [], separate: ['Separate A', 'Separate B'] }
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
  return { form: 'table', kind: 'stage_matrix', id: 'matrixHand', title: 'Matrix', state: 'ok', causes: [], reason: null, method_id: null, total: null, columns, rows, missing: [], notes: [], lead: [], listed: [], drawn: [], unprinted: [], separate: ['Separate one', 'Separate two'] }
}

function answerWithTable(table: HydratedTable, wide = false): ReportAnswer {
  const answer = structuredClone(REPORT)
  answer.value.blocks[table.id] = table
  const item: SectionItem = {
    id: table.id,
    number: '1.1',
    label: 'table',
    caption: table.title,
    footnote: null,
    chart: null,
    table: true,
    width: 'full',
    gap: null,
    layout: { transposed: false, wide, parts: [table.columns.map((_, at) => at)] },
  }
  answer.value.sections = [{ id: 'hand', number: '1', appendix: false, title: 'Hand', description: '', items: [item] }]
  return answer
}

it('draws a headline, its four facts and asks what makes the result when one category has no chart', () => {
  const fixture = fixtureOf(panelImpactOne)
  const sent = answering({})
  const render = openPanel('impact')
  render(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['widget'])
  expect(texts('.headline-number')).toEqual(['4.16'])
  expect(texts('.headline-unit')).toEqual(['kg CO2-Eq'])
  expect(texts('.headline-per')).toEqual(['per 1 unit widget'])
  expect(texts('.headline-method')).toEqual(['Base case\u00a0\u00b7 Method: gwp Climate change\u00a0\u00b7 Database: fixture'])
  expect(count('.chart')).toBe(0)
  expect(count('.warnings')).toBe(0)
  expect(count('table.rows')).toBe(0)
  expect(texts('#actions .primary')).toEqual(['See what makes it'])
  expect(texts('#actions .more summary')).toEqual(['More'])
  expect(texts('#actions .more button')).toEqual(['Add to a report'])
  expect(texts('#footer button')).toEqual([])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
  expect(sent.filter((one) => one.method === 'ui/message').map((one) => one.params)).toEqual([
    {
      role: 'user',
      content: [
        {
          type: 'text',
          text: 'What makes the impact of widget (product system bb309f67-e625-53b4-8e7c-3062610d2de0, hash 20932371f505abb567337dfdb3c5315bf2bbfeb17356636fd6ec8407e8ae90d9) by gwp > climate change > GWP100, case Base case? Show me the contribution by life-cycle stage, or by process where the model has no stages.',
        },
      ],
    },
  ])
  expect(calls(sent)).toEqual([])
})

it('wraps each fact after the first in an inline-block span with its separator at the end', () => {
  const fixture = fixtureOf(panelImpactOne)
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const spans = Array.from(document.querySelectorAll('.headline-method span'))
  expect(texts('.headline-per')).toEqual(['per 1 unit widget'])
  expect(Array.from(spans, (span) => span.textContent)).toEqual([
    'Base case\u00a0\u00b7',
    'Method: gwp Climate change\u00a0\u00b7',
    'Database: fixture',
  ])
  expect(texts('.headline-method')).toEqual(['Base case\u00a0\u00b7 Method: gwp Climate change\u00a0\u00b7 Database: fixture'])
  for (const span of spans) expect(span).toHaveStyle({ display: 'inline-block' })
})

it('wraps every fact of a line with no headline in its own inline-block span', () => {
  const fixture = fixtureOf(panelInventory)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.facts = ['Base case', 'IPCC 2021 (ISO 14067) - Fossil fuels', 'bafu-2026-v1']
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const spans = Array.from(document.querySelectorAll('.headline-method span'))
  expect(Array.from(spans, (span) => span.textContent)).toEqual([
    'Base case\u00a0\u00b7',
    'IPCC 2021 (ISO 14067) - Fossil fuels\u00a0\u00b7',
    'bafu-2026-v1',
  ])
  expect(texts('.headline-method')).toEqual(['Base case\u00a0\u00b7 IPCC 2021 (ISO 14067) - Fossil fuels\u00a0\u00b7 bafu-2026-v1'])
  for (const span of spans) expect(span).toHaveStyle({ display: 'inline-block' })
})

it('draws a table of rows with its caption, under, level, share and first separate row', () => {
  const fixture = fixtureOf(panelImpactOne)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.headline = null
  body.facts = ['per 1 unit widget', 'Base case', 'Method: gwp', 'Database: fixture']
  body.charts = []
  body.rows_heading = 'By category'
  body.rows = [
    rowOf({ key: 'a', label: 'Climate change', level: 0, printed: '4.16', unit: 'kg CO2-Eq', share: '92.5 %' }),
    rowOf({ key: 'b', label: 'Water use', under: 'cooling', level: 2, printed: '0.0021', unit: 'm3', share: '', separate: true }),
    rowOf({ key: 'c', label: 'Land use', level: 1, printed: '0.100', unit: 'm2', share: '2.5 %', separate: true }),
  ]
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('.headline-figure')).toEqual([])
  expect(texts('.headline-method')).toEqual(['per 1 unit widget\u00a0\u00b7 Base case\u00a0\u00b7 Method: gwp\u00a0\u00b7 Database: fixture'])
  expect(texts('#view table.rows caption')).toEqual(['By category'])
  const rows = Array.from(document.querySelectorAll('#view table.rows tr'))
  expect(rows).toHaveLength(3)
  expect(Array.from(rows, (row) => row.querySelector('th')?.firstChild?.textContent)).toEqual(['Climate change', 'Water use', 'Land use'])
  expect(texts('#view table.rows .under')).toEqual(['cooling'])
  expect(rows[1].querySelector('th')).toHaveStyle({ paddingLeft: '24px' })
  expect(rows[0]).not.toHaveClass('separate')
  expect(rows[1]).toHaveClass('separate')
  expect(rows[2]).not.toHaveClass('separate')
  expect(texts('#view table.rows td.num')).toEqual(['4.16 kg CO2-Eq', '0.0021 m3', '0.100 m2'])
  expect(texts('#view table.rows td.share')).toEqual(['92.5 %', '', '2.5 %'])
})

it('draws several categories as a row each with no number', () => {
  const fixture = fixtureOf(panelImpactOne)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.headline = null
  body.facts = ['per 1 unit widget', 'Base case', 'Method: gwp', 'Database: fixture']
  body.charts = []
  body.rows_heading = ''
  body.rows = [
    rowOf({ key: 'a', label: 'Climate change', printed: '4.16', unit: 'kg CO2-Eq' }),
    rowOf({ key: 'b', label: 'Water use', printed: '0.0021', unit: 'm3' }),
  ]
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('.headline-figure')).toEqual([])
  expect(texts('.headline-method')).toEqual(['per 1 unit widget\u00a0\u00b7 Base case\u00a0\u00b7 Method: gwp\u00a0\u00b7 Database: fixture'])
  expect(count('#view table.rows caption')).toBe(0)
  expect(texts('#view table.rows th[scope="row"]')).toEqual(['Climate change', 'Water use'])
  expect(texts('#view table.rows td.num')).toEqual(['4.16 kg CO2-Eq', '0.0021 m3'])
  expect(count('#view table.rows td.share')).toBe(0)
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#actions .more button')).toEqual(['Add to a report'])
})

it('draws the cases chart, no number, and opens the browser as the primary', () => {
  const fixture = fixtureOf(panelImpactCases)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('.headline-figure')).toEqual([])
  expect(count('.bars')).toBe(1)
  expect(texts('.bars .label')).toEqual(['Base case', 'heavy'])
  expect(texts('.bars .value')).toEqual(['4.16', '5.83'])
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#actions .more button')).toEqual(['Add to a report'])
  expect(texts('#footer button')).toEqual([])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('draws the distribution and its note for an impact with draws', () => {
  const fixture = fixtureOf(panelImpact)
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(count('.distribution')).toBe(1)
  expect(count('.bars')).toBe(1)
  expect(count('.warnings')).toBe(0)
  expect(texts('.note')).toContain('95\u202f% of 6 draws lie between 4.12 and 4.26 kg CO2-Eq')
})

it('keeps two long names that share a prefix in full', () => {
  const prefix = 'A process whose name is long enough to part only at the very last word'
  const fixture = fixtureOf(panelImpactOne)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.headline = null
  body.charts = []
  body.rows = [
    rowOf({ key: 'a', label: prefix + ' one', printed: '1.000', unit: 'kg' }),
    rowOf({ key: 'b', label: prefix + ' two', printed: '2.000', unit: 'kg' }),
  ]
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(Array.from(document.querySelectorAll('#view table.rows th'), (th) => th.firstChild?.textContent)).toEqual([
    prefix + ' one',
    prefix + ' two',
  ])
})

it('stands one, two and four warnings before any chart, with two in sight', () => {
  const fixture = fixtureOf(panelImpact)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  const cases: [string[], string[], string[], boolean][] = [
    [['one'], ['one'], [], false],
    [['one', 'two'], ['one', 'two'], [], false],
    [['one', 'two', 'three', 'four'], ['one', 'two'], ['three', 'four'], true],
  ]
  for (const [warnings, shown, hidden, folded] of cases) {
    body.warnings = warnings
    openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
    expect(document.querySelector('.warnings')?.getAttribute('role')).toBe('note')
    expect(texts('.warnings > p')).toEqual(shown)
    expect(count('.warnings details')).toBe(folded ? 1 : 0)
    if (folded) {
      expect(document.querySelector('.warnings details')?.hasAttribute('open')).toBe(false)
      expect(texts('.warnings details summary')).toEqual(['Details'])
      expect(texts('.warnings details p')).toEqual(hidden)
    }
    const children = Array.from(document.getElementById('view')?.children ?? [])
    const warningAt = children.findIndex((child) => child.classList.contains('warnings'))
    const chartAt = children.findIndex((child) => child.classList.contains('chart'))
    expect(warningAt).toBeGreaterThanOrEqual(0)
    expect(chartAt).toBeGreaterThan(warningAt)
  }
  const payload = '<img src=x onerror=alert(1)>'
  body.warnings = ['one', 'two', payload]
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('.warnings details p')).toEqual([payload])
  expect(count('.warnings img')).toBe(0)
})

it('draws no more than one primary action and keeps the foot place alone', () => {
  for (const source of [panelImpactOne, panelImpactCases, panelImpact]) {
    const fixture = fixtureOf(source)
    fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
    openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
    expect(count('#actions .primary')).toBeLessThanOrEqual(1)
    expect(count('#footer button')).toBe(0)
  }
})

it('makes add to a report primary when there is no page and draws no action when there is neither', () => {
  const fixture = fixtureOf(panelImpactCases)
  fixture.structuredContent.view_url = null
  fixture._meta['ecosemantic/panel'].reports = true
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#actions .primary')).toEqual(['Add to a report'])
  expect(count('#actions .more')).toBe(0)
  fixture._meta['ecosemantic/panel'].reports = false
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(count('#actions button')).toBe(0)
  expect(count('#actions details')).toBe(0)
  expect(document.getElementById('actions')?.innerHTML).toBe('')
})

it('says a result sends no drawing and offers the page alone when the panel or its body is absent', () => {
  const content = { ...fixtureOf(panelImpactOne).structuredContent, view_url: 'http://127.0.0.1:1/systems/widget/results' }
  const sent = answering({})
  openPanel('impact')(content, null)
  expect(texts('#view')).toEqual(['This server sends this panel no drawing'])
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(count('#actions button')).toBe(1)
  expect(texts('#footer button')).toEqual([])
  expect(texts('#footer .place')).toEqual(['This answer does not say where it comes from'])
  fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
  expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
    { url: 'http://127.0.0.1:1/systems/widget/results' },
  ])
  const fixture = fixtureOf(panelImpactOne)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  fixture._meta['ecosemantic/panel'].body = null
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#view')).toEqual(['This server sends this panel no drawing'])
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(count('#actions button')).toBe(1)
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  openPanel('impact')(content, { place: 'This computer', result: 'the impact of widget', reports: true })
  expect(texts('#view')).toEqual(['This server sends this panel no drawing'])
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  expect(texts('#actions button')).not.toContain('Add to a report')
})

it('draws as ever when the body, the panel and a row hold a field the panel does not know', () => {
  const fixture = fixtureOf(panelImpactOne)
  const panel = fixture._meta['ecosemantic/panel']
  panel.future = 'kept'
  const body = panel.body as PanelBodyInput
  body.future = 'kept'
  body.rows = [rowOf({ label: 'Climate change', printed: '4.16', unit: 'kg CO2-Eq', future: 'kept' })]
  openPanel('impact')(fixture.structuredContent, panel)
  expect(texts('#title')).toEqual(['widget'])
  expect(texts('.headline-number')).toEqual(['4.16'])
  expect(Array.from(document.querySelectorAll('#view table.rows th'), (th) => th.firstChild?.textContent)).toEqual(['Climate change'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('prints markup in a title, fact, unit, warning, label, under, note and place as text', () => {
  const payload = '"><img src=x onerror=alert(1)>'
  const fixture = fixtureOf(panelImpactOne)
  const panel = fixture._meta['ecosemantic/panel']
  panel.place = payload
  const body = panel.body as PanelBodyInput
  body.title = payload
  body.headline = { printed: payload, unit: payload }
  body.facts = [payload, payload]
  body.warnings = [payload]
  body.notes = [payload]
  body.rows_heading = payload
  body.rows = [rowOf({ label: payload, under: payload, printed: payload, unit: payload, share: payload })]
  openPanel('impact')(fixture.structuredContent, panel)
  expect(texts('#title')).toEqual([payload])
  expect(texts('.headline-number')).toEqual([payload])
  expect(texts('.headline-unit')).toEqual([payload])
  expect(texts('.headline-per')).toEqual([payload])
  expect(texts('.headline-method')).toEqual([payload])
  expect(texts('.warnings p')).toEqual([payload])
  expect(Array.from(document.querySelectorAll('#view table.rows th'), (th) => th.firstChild?.textContent)).toEqual([payload])
  expect(texts('#view table.rows .under')).toEqual([payload])
  expect(texts('#view table.rows caption')).toEqual([payload])
  expect(texts('#view table.rows td.num')).toEqual([payload + ' ' + payload])
  expect(texts('#view table.rows td.share')).toEqual([payload])
  expect(texts('.note')).toEqual([payload])
  expect(texts('#footer .place')).toEqual(['Calculated on: ' + payload])
  expect(count('img')).toBe(0)
  body.headline = null
  openPanel('impact')(fixture.structuredContent, panel)
  expect(texts('.headline-figure')).toEqual([])
  expect(texts('.headline-per')).toEqual([])
  expect(texts('.headline-method')).toEqual([payload + '\u00a0\u00b7 ' + payload])
  expect(count('img')).toBe(0)
})

it('prints a zero and keeps the zero line of a chart whose bars are all credits', () => {
  const payload = '"><img src=x onerror=alert(1)>'
  const fixture = fixtureOf(panelImpact)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.headline = { printed: '0.000', unit: 'kg CO2-Eq' }
  body.charts = [
    {
      form: 'bars',
      total: '',
      ring: null,
      panels: [
        {
          heading: 'Climate change (kg CO2-Eq)',
          scale: { low: 0, high: 2, zero: 0.5, ticks: [{ at: 0, printed: '0' }, { at: 0.5, printed: '1' }, { at: 1, printed: '2' }] },
          bars: [
            { key: 'a', label: payload, start: 0.5, end: 0.125, credit: true, printed: '\u22121.000', share: '' },
            { key: 'b', label: 'Avoided heat', start: 0.5, end: 0.25, credit: true, printed: '\u22122.000', share: '' },
          ],
          separate: [],
        },
      ],
    },
  ]
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('.headline-number')).toEqual(['0.000'])
  const fills = Array.from(document.querySelectorAll('.bars .fill'))
  expect(fills).toHaveLength(2)
  expect(fills[0]).toHaveClass('credit-mark')
  expect(fills[0]).toHaveStyle({ left: '12.5%', width: '37.5%' })
  expect(texts('.bars .label')).toEqual([payload, 'Avoided heat'])
  expect(count('img')).toBe(0)
  expect(count('.bars .zero-line')).toBeGreaterThan(0)
  expect(texts('#actions .primary')).toEqual(['Add to a report'])
  expect(texts('#actions button')).not.toContain('See what makes it')
})

it('raises when a body carries a chart whose form the four calculation panels do not draw', () => {
  const fixture = fixtureOf(panelImpactOne)
  ;(fixture._meta['ecosemantic/panel'].body as PanelBodyInput).charts = [{ form: 'pie' }]
  expect(() => openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])).toThrow(/draws no chart of form pie/)
})

it('draws twenty rows first and puts the rest under more', () => {
  const fixture = fixtureOf(panelImpactOne)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.headline = null
  body.charts = []
  body.rows = Array.from({ length: 22 }, (_, at) => rowOf({ key: 'k' + at, label: 'Row ' + at, printed: String(at), unit: 'kg' }))
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(count('#view table.rows tr')).toBe(20)
  expect(Array.from(document.querySelectorAll('#view table.rows th'), (th) => th.firstChild?.textContent)).toEqual(
    Array.from({ length: 20 }, (_, at) => 'Row ' + at),
  )
  expect(texts('#actions .more summary')).toEqual(['More'])
  expect(count('#actions .more table.rows tr')).toBe(2)
  expect(texts('#actions .more table.rows th[scope="row"]')).toEqual(['Row 20', 'Row 21'])
})

it('draws the headline, facts, warnings, charts, rows and notes in that order', () => {
  const fixture = fixtureOf(panelImpact)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.headline = { printed: '4.16', unit: 'kg CO2-Eq' }
  body.warnings = ['one']
  body.notes = ['a note']
  body.rows = [rowOf({ label: 'Climate change', printed: '4.16', unit: 'kg CO2-Eq' })]
  openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const classes = Array.from(document.getElementById('view')?.children ?? [], (child) => child.className)
  expect(classes).toEqual(['headline-figure', 'headline-per', 'headline-method', 'warnings', 'bars chart', 'distribution chart', 'rows', 'note'])
})

it('states the shared styles for the headline, warnings, rows, actions and focus ring', () => {
  const css = panelCss('impact')
  expect(declarationsOf(css, ':root')).toContain('--panel-amber: light-dark(#8a6100, #e3b341)')
  expect(declarationsOf(css, '.headline')).toContain('display: flex')
  expect(declarationsOf(css, '.headline-figure')).toContain('margin: 0')
  expect(declarationsOf(css, '.headline-number')).toContain('font-size: 28px')
  expect(declarationsOf(css, '.headline-unit')).toContain('font-size: 15px')
  expect(declarationsOf(css, '.headline-per')).toContain('font-size: 13px')
  expect(declarationsOf(css, '.headline-case, .headline-method')).toContain('color: var(--color-text-secondary, var(--panel-muted))')
  expect(declarationsOf(css, '.headline-separate')).toContain('font-size: 12px')
  expect(declarationsOf(css, '.warnings')).toContain('border-left: 2px solid var(--panel-amber)')
  expect(declarationsOf(css, '.warnings')).toContain('padding-left: 8px')
  expect(declarationsOf(css, '.warnings')).toContain('font-size: 12px')
  expect(declarationsOf(css, '.warnings')).toContain('color: var(--color-text-primary, var(--panel-ink))')
  expect(declarationsOf(css, '.warnings p')).toContain('margin: 0')
  expect(declarationsOf(css, '.warnings details')).toContain('color: var(--color-text-primary, var(--panel-ink))')
  expect(declarationsOf(css, '.rows')).toContain('font-size: 12px')
  expect(declarationsOf(css, '.rows th, .rows td')).not.toContain('border-bottom')
  expect(declarationsOf(css, '.rows tr.separate th, .rows tr.separate td')).toContain('border-top:')
  expect(declarationsOf(css, '.rows td.num')).toContain('text-align: right')
  expect(declarationsOf(css, '.rows td.num')).toContain('font-variant-numeric: tabular-nums')
  expect(declarationsOf(css, '.rows td.num')).toContain('white-space: nowrap')
  expect(declarationsOf(css, '.rows td.num')).not.toContain('max-width: 50%')
  expect(declarationsOf(css, '.rows td.num .figure')).toContain('white-space: nowrap')
  expect(declarationsOf(css, '.rows td.num .unit')).toContain('white-space: nowrap')
  expect(declarationsOf(css, '.rows td.num .unit.long')).toContain('display: inline-block; width: 12ch;')
  expect(declarationsOf(css, '.rows td.num .unit.long')).not.toContain('max-width: 12ch')
  expect(declarationsOf(css, '.rows td.num .unit.long')).toContain('white-space: normal')
  expect(declarationsOf(css, '.warnings p + p')).toContain('margin-top: 4px')
  expect(declarationsOf(css, '.rows th[scope="row"], .rows td')).toContain('overflow-wrap: anywhere')
  expect(declarationsOf(css, '.rows td.share')).toContain('color: var(--color-text-secondary, var(--panel-muted))')
  expect(declarationsOf(css, '.under')).toContain('display: block')
  expect(declarationsOf(css, '.under')).toContain('font-size: 11px')
  expect(declarationsOf(css, '.under')).toContain('color: var(--color-text-secondary, var(--panel-muted))')
  expect(declarationsOf(css, '.rows caption')).toContain('text-align: left')
  expect(declarationsOf(css, '.rows caption')).toContain('font-size: 11px')
  expect(declarationsOf(css, '.rows caption')).toContain('color: var(--color-text-secondary, var(--panel-muted))')
  expect(declarationsOf(css, '#actions')).toContain('display: flex')
  expect(declarationsOf(css, '#actions')).toContain('flex-direction: column')
  expect(declarationsOf(css, '#actions')).toContain('gap: 8px')
  expect(declarationsOf(css, '#actions')).toContain('margin-top: 10px')
  expect(declarationsOf(css, '.primary')).toContain('background: var(--panel-teal)')
  expect(declarationsOf(css, '.primary')).toContain('color: var(--color-background-primary, Canvas)')
  expect(declarationsOf(css, '.primary')).toContain('border-radius: 4px')
  expect(declarationsOf(css, '.primary')).toContain('padding: 4px 12px')
  expect(declarationsOf(css, '.primary')).toContain('font-size: 13px')
  expect(declarationsOf(css, '.more')).toContain('margin: 0')
  expect(declarationsOf(css, '.more summary')).toContain('cursor: pointer')
  expect(declarationsOf(css, '.more summary')).not.toMatch(/border|background/)
  expect(declarationsOf(css, '.more button')).toContain('padding: 2px 8px')
  expect(declarationsOf(css, '.more button')).toContain('border: 1px solid var(--color-border-primary, rgba(128,128,128,.4))')
  expect(declarationsOf(css, '.more button')).toContain('border-radius: 4px')
  expect(declarationsOf(css, '.more button')).toContain('background: transparent')
  expect(declarationsOf(css, '.bar .fill.credit-mark')).toContain('repeating-linear-gradient')
  expect(declarationsOf(css, 'button:focus-visible, summary:focus-visible')).toContain('outline:')
  expect(declarationsOf(css, '.parts')).toContain('gap: 8px')
  expect(declarationsOf(css, '.parts')).not.toContain('border')
})

it('wraps long names in the calculation panels through the shared style', () => {
  const css = panelCss('impact')
  for (const selector of [
    'h1',
    '.headline-per',
    '.headline-method',
    '.headline-method span',
    '.note',
    '.column',
    '.under',
    '.chart .label',
  ]) {
    expect(declarationsOf(css, selector)).toContain('overflow-wrap: anywhere')
  }
})

it('leaves the shared name wrapping to the common style in the report panel', () => {
  const css = panelCss('report')
  for (const selector of ['#head h1', '.steps-grid .label', '.points-grid .label']) {
    expect(declarationsOf(css, selector)).not.toContain('overflow-wrap')
  }
})

it('passes axe over each recorded impact panel and a body with warnings and rows', async () => {
  const several = fixtureOf(panelImpact)
  const body = several._meta['ecosemantic/panel'].body as PanelBodyInput
  body.headline = null
  body.charts = []
  body.warnings = ['one', 'two', 'three']
  body.rows = [rowOf({ label: 'Climate change', printed: '4.16', unit: 'kg CO2-Eq' })]
  for (const fixture of [fixtureOf(panelImpactOne), fixtureOf(panelImpactCases), fixtureOf(panelImpact), several]) {
    installPanelStyle('impact')
    openPanel('impact')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
    await expectNoAxeViolations(document.body)
  }
})

it('draws a contribution headline, its bars and puts every row under more closed', () => {
  const fixture = fixtureOf(panelContribution)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['widget'])
  expect(texts('.headline-number')).toEqual(['4.16'])
  expect(texts('.headline-unit')).toEqual(['kg CO2-Eq'])
  expect(texts('.headline-per')).toEqual(['per 1 unit widget'])
  expect(texts('.headline-method')).toEqual(['Base case\u00a0\u00b7 Method: gwp Climate change\u00a0\u00b7 Database: fixture'])
  expect(texts('.bars .label')).toEqual(['electricity production [Global]', 'steel production [Global]', 'widget assembly [Global]'])
  expect(texts('.bars .value')).toEqual(['3.20', '0.858', '0.100'])
  expect(texts('.bars .share')).toEqual(['76.96 %', '20.63 %', '2.41 %'])
  expect(count('#view table.rows')).toBe(0)
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(document.querySelector('#actions .more')?.hasAttribute('open')).toBe(false)
  expect(texts('#actions .more summary')).toEqual(['More'])
  expect(texts('#actions .more button')).toEqual(['Add to a report'])
  expect(texts('#actions .more table.rows caption')).toEqual(['By process'])
  expect(count('#actions .more table.rows tr')).toBe(3)
  expect(texts('#actions .more table.rows th[scope="row"]')).toEqual([
    'electricity production [Global]',
    'steel production [Global]',
    'widget assembly [Global]',
  ])
  expect(texts('#footer button')).toEqual([])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('wraps the buttons under More in a row of their own before what More holds', () => {
  const fixture = fixtureOf(panelContribution)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const actions = document.querySelector('#actions .more > .more-actions')
  expect(actions).not.toBeNull()
  expect(texts('#actions .more > .more-actions button')).toEqual(['Add to a report'])
  expect(actions?.nextElementSibling?.className).toBe('rows')
})

it('orders the primary action and the buttons under More for each calculation panel', () => {
  const inventory = fixtureOf(panelInventory)
  const rows = inventory._meta['ecosemantic/panel'].body as PanelBodyInput
  rows.rows = Array.from({ length: 45 }, (_, at) => rowOf({ key: 'f' + at, label: 'Flow ' + at, under: 'air · widget', printed: at + '.000', unit: 'kilogram' }))
  inventory._meta['ecosemantic/panel'].again = fixtureOf(panelInventoryMore)._meta['ecosemantic/panel'].again ?? null
  const cases: [string, PanelFixture, string, string[]][] = [
    ['impact', fixtureOf(panelImpactOne), 'See what makes it', ['Open in browser', 'Add to a report']],
    ['impact', fixtureOf(panelImpactCases), 'Open in browser', ['Add to a report']],
    ['contribution', fixtureOf(panelContribution), 'Open in browser', ['Add to a report']],
    ['comparison', fixtureOf(panelComparison), 'Add to a report', []],
    ['inventory', inventory, 'Open in browser', ['Show all', 'Next page']],
  ]
  for (const [name, fixture, primary, more] of cases) {
    fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
    fixture._meta['ecosemantic/panel'].reports = true
    openPanel(name)
    handPanel(fixture)
    expect(texts('#actions .primary')).toEqual([primary])
    expect(texts('#actions .more button')).toEqual(more)
    if (more.length === 0) expect(count('#actions .more')).toBe(0)
  }
})

it('draws the largest contribution bars and Rest from the body', () => {
  const fixture = fixtureOf(panelContribution)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  const chart = body.charts[0] as BarsChart
  chart.panels[0].bars.push({ key: 'rest', label: 'Rest', start: 0, end: 0.1, credit: false, printed: '0.2000', share: '4.81 %' })
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('.bars .label')).toEqual(['electricity production [Global]', 'steel production [Global]', 'widget assembly [Global]', 'Rest'])
  expect(texts('.bars .value')).toEqual(['3.20', '0.858', '0.100', '0.2000'])
  expect(texts('.bars .share')).toEqual(['76.96 %', '20.63 %', '2.41 %', '4.81 %'])
})

it('draws a stage contribution headline and its bars with shares', () => {
  const fixture = fixtureOf(panelContributionStage)
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['widget'])
  expect(texts('.headline-number')).toEqual(['4.16'])
  expect(texts('.bars .label')).toEqual(['Frame production', 'Assembly'])
  expect(texts('.bars .value')).toEqual(['1.67', '2.49'])
  expect(texts('.bars .share')).toEqual(['40.12 %', '59.88 %'])
  expect(texts('#actions .more table.rows caption')).toEqual(['By life-cycle stage'])
  expect(count('#actions .more table.rows tr')).toBe(2)
})

it('opens a path on what its steps take in, and holds the chain under more', () => {
  const fixture = fixtureOf(panelContributionPath)
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['widget'])
  expect(texts('.headline-number')).toEqual(['4.16'])
  expect(texts('#view .bars .label')).toEqual(['steel production [Global]', 'electricity production [Global]', 'Carbon dioxide, fossil [air]'])
  expect(texts('#view .bars .share')).toEqual(['73.54 %', '24.05 %', '2.41 %'])
  expect(count('#view table.rows')).toBe(0)
  expect(texts('#view .note')).toEqual([])
  expect(texts('#actions .more table.rows caption .heading')).toEqual(['Along the supply chain'])
  expect(texts('#actions .more table.rows caption .line')).toEqual(['Each row includes the rows indented under it, so the rows do not add up. The tree goes deeper than the levels shown.'])
  const rows = Array.from(document.querySelectorAll('#actions .more table.rows tr'))
  expect(rows).toHaveLength(14)
  // a guide for each level a row stands under, none on the row they all stand under
  const heads = rows.slice(0, 4).map((row) => row.querySelector('th') as HTMLElement)
  expect(heads.map((head) => head.style.paddingLeft)).toEqual(['0px', '12px', '24px', '36px'])
  expect(heads.map((head) => head.style.getPropertyValue('--level'))).toEqual(['0', '1', '2', '3'])
  expect(heads.map((head) => head.classList.contains('nested'))).toEqual([false, true, true, true])
})

it('draws the details of a long name lighter, every word of it kept', () => {
  const fixture = fixtureOf(panelContributionPath)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.charts = []
  const names = ['Polyethylene, HDPE; virgin resin; at plant [Northern America]', 'Electricity mix [Switzerland]', 'Widget', '[GLO]', 'Resin; <b>x</b>']
  body.rows = names.map((label, at) => rowOf({ key: 'n' + at, label, level: 0, printed: '1.00', unit: 'kg', share: '' }))
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const heads = Array.from(document.querySelectorAll('#view table.rows th'))
  expect(heads.map((head) => head.textContent)).toEqual(names)
  expect(heads.map((head) => head.querySelector('.detail')?.textContent ?? null)).toEqual(['; virgin resin; at plant [Northern America]', ' [Switzerland]', null, null, '; <b>x</b>'])
  expect(count('#view table.rows b')).toBe(0)
})

it('draws a chain with no step to open as twenty rows first and the others under more', () => {
  const fixture = fixtureOf(panelContributionPath)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.charts = []
  body.rows = Array.from({ length: 25 }, (_, at) => rowOf({ key: 'n' + at, label: 'Node ' + at, level: at % 3, printed: '1.00', unit: 'kg', share: '10.0 %' }))
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(count('#view .chart')).toBe(0)
  expect(count('#view table.rows tr')).toBe(20)
  expect(count('#actions .more table.rows tr')).toBe(5)
  expect(texts('#actions .more table.rows th[scope="row"]').slice(0, 1)).toEqual(['Node 20'])
})

it('draws avoided products after the total under its words, hatched below zero with no share', () => {
  const fixture = fixtureOf(panelContributionAvoided)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/words/results'
  openPanel('contribution')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['words'])
  expect(texts('.headline-number')).toEqual(['1.49'])
  expect(texts('.headline-unit')).toEqual(['kg CO2-Eq'])
  expect(texts('.bars .total-word')).toEqual(['Without avoided products'])
  expect(texts('.bars .total-value')).toEqual(['1.80'])
  expect(texts('.bars .label')).toEqual([
    'no stage',
    'steel production [Global], taken by widget assembly, in words',
    'scrap metal, to landfill [Global], taken by widget assembly, in words',
  ])
  expect(texts('.bars .value')).toEqual(['1.80', '\u22120.278', '\u22120.0280'])
  const grid = document.querySelector('.bars .bar-grid') as HTMLElement
  const children = Array.from(grid.children)
  const totalWord = children.findIndex((child) => child.classList.contains('total'))
  const firstSeparate = children.findIndex((child) => child.classList.contains('bar-separate-row'))
  expect(totalWord).toBeGreaterThan(0)
  expect(firstSeparate).toBeGreaterThan(totalWord)
  expect(count('.bars .bar-separate-row')).toBe(2)
  expect(count('.bars .bar-separate-row .fill.credit-mark')).toBe(2)
  expect(count('.bars .share')).toBe(0)
  const name = document.querySelector('.bars')?.getAttribute('aria-label') ?? ''
  expect(name).toContain('steel production [Global], taken by widget assembly, in words')
  expect(name).toContain('\u22120.278')
  expect(count('#actions .more table.rows .share')).toBe(0)
  expect(texts('#actions .more table.rows .under')).toEqual([
    'taken by widget assembly, in words',
    'taken by widget assembly, in words',
  ])
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#actions .more button')).toEqual(['Add to a report'])
})

it('draws a comparison with its bars, change from the base, notes and add to a report alone', () => {
  const fixture = fixtureOf(panelComparison)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.notes = ['heavy is unavailable: its process draws nothing']
  openPanel('comparison')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['Comparison of 2 cases'])
  expect(count('.headline-figure')).toBe(0)
  expect(texts('.headline-method')).toEqual(['against widget\u00a0\u00b7 per 1 unit widget\u00a0\u00b7 Method: gwp\u00a0\u00b7 Database: fixture'])
  expect(texts('.bars .label')).toEqual(['widget', 'heavy'])
  expect(texts('.bars .value')).toEqual(['4.16', '5.83'])
  expect(texts('.bars .share')).toEqual(['', '+40.1\u202f%'])
  expect(texts('.note')).toEqual(['heavy is unavailable: its process draws nothing'])
  expect(texts('#actions .primary')).toEqual(['Add to a report'])
  expect(count('#actions .more')).toBe(0)
  expect(texts('#footer button')).toEqual([])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('says no drawing and offers the page alone for contribution and comparison without a panel or body', () => {
  for (const [name, source] of [['contribution', panelContribution], ['comparison', panelComparison]] as const) {
    const fixture = fixtureOf(source)
    fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
    openPanel(name)(fixture.structuredContent, null)
    expect(texts('#view')).toEqual(['This server sends this panel no drawing'])
    expect(texts('#actions .primary')).toEqual(['Open in browser'])
    expect(texts('#footer button')).toEqual([])
    expect(texts('#footer .place')).toEqual(['This answer does not say where it comes from'])
    fixture._meta['ecosemantic/panel'].body = null
    openPanel(name)(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
    expect(texts('#view')).toEqual(['This server sends this panel no drawing'])
    expect(texts('#actions .primary')).toEqual(['Open in browser'])
    expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  }
})

it('draws contribution and comparison as ever with unknown panel, body and row fields', () => {
  const contribution = fixtureOf(panelContribution)
  const panel = contribution._meta['ecosemantic/panel']
  panel.future = 'kept'
  const body = panel.body as PanelBodyInput
  body.future = 'kept'
  body.rows[0].future = 'kept'
  openPanel('contribution')(contribution.structuredContent, panel)
  expect(texts('.headline-number')).toEqual(['4.16'])
  expect(texts('#actions .more table.rows caption')).toEqual(['By process'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  const comparison = fixtureOf(panelComparison)
  const other = comparison._meta['ecosemantic/panel']
  other.future = 'kept'
  const compared = other.body as PanelBodyInput
  compared.future = 'kept'
  openPanel('comparison')(comparison.structuredContent, other)
  expect(texts('.bars .label')).toEqual(['widget', 'heavy'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('prints markup in contribution and comparison bodies and places as text', () => {
  const payload = '"><img src=x onerror=alert(1)>'
  const contribution = fixtureOf(panelContribution)
  const panel = contribution._meta['ecosemantic/panel']
  panel.place = payload
  const body = panel.body as PanelBodyInput
  body.title = payload
  body.headline = { printed: payload, unit: payload }
  body.facts = [payload, payload]
  body.warnings = [payload]
  body.notes = [payload]
  body.rows_heading = payload
  body.rows = [rowOf({ label: payload, under: payload, printed: payload, unit: payload, share: payload })]
  ;(body.charts[0] as BarsChart).panels[0].bars[0].label = payload
  openPanel('contribution')(contribution.structuredContent, panel)
  expect(texts('#title')).toEqual([payload])
  expect(texts('.headline-number')).toEqual([payload])
  expect(texts('.headline-unit')).toEqual([payload])
  expect(texts('.headline-per')).toEqual([payload])
  expect(texts('.headline-method')).toEqual([payload])
  expect(texts('.warnings p')).toEqual([payload])
  expect(texts('.bars .label')[0]).toBe(payload)
  expect(texts('#actions .more table.rows caption')).toEqual([payload])
  expect(Array.from(document.querySelectorAll('#actions .more table.rows th'), (th) => th.firstChild?.textContent)).toEqual([payload])
  expect(texts('#actions .more table.rows .under')).toEqual([payload])
  expect(texts('#actions .more table.rows td.num')).toEqual([payload + ' ' + payload])
  expect(texts('#actions .more table.rows td.share')).toEqual([payload])
  expect(texts('#view .note')).toEqual([payload])
  expect(texts('#footer .place')).toEqual(['Calculated on: ' + payload])
  expect(document.querySelector('.bars')?.getAttribute('aria-label')).toContain(payload)
  expect(count('img')).toBe(0)
  const comparison = fixtureOf(panelComparison)
  const other = comparison._meta['ecosemantic/panel']
  other.place = payload
  const compared = other.body as PanelBodyInput
  compared.title = payload
  compared.facts = [payload, payload]
  compared.warnings = [payload]
  compared.notes = [payload]
  ;(compared.charts[0] as BarsChart).panels[0].bars[0].label = payload
  openPanel('comparison')(comparison.structuredContent, other)
  expect(texts('#title')).toEqual([payload])
  expect(texts('.headline-method')).toEqual([payload + '\u00a0\u00b7 ' + payload])
  expect(texts('.warnings p')).toEqual([payload])
  expect(texts('.bars .label')[0]).toBe(payload)
  expect(texts('#view .note')).toEqual([payload])
  expect(texts('#footer .place')).toEqual(['Calculated on: ' + payload])
  expect(document.querySelector('.bars')?.getAttribute('aria-label')).toContain(payload)
  expect(count('img')).toBe(0)
})

it('passes axe over each contribution fixture and the comparison', async () => {
  const fixtures: [string, unknown][] = [
    ['contribution', panelContribution],
    ['contribution', panelContributionStage],
    ['contribution', panelContributionPath],
    ['contribution', panelContributionAvoided],
    ['comparison', panelComparison],
  ]
  for (const [name, source] of fixtures) {
    installPanelStyle(name)
    const fixture = fixtureOf(source)
    const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
    body.warnings = ['one', 'two', 'three']
    openPanel(name)(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
    await expectNoAxeViolations(document.body)
  }
})

it('draws twenty rows then all forty-five after Show all, which then leaves', () => {
  const fixture = fixtureOf(panelInventory)
  const panel = fixture._meta['ecosemantic/panel']
  panel.again = fixtureOf(panelInventoryMore)._meta['ecosemantic/panel'].again ?? null
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  const body = panel.body as PanelBodyInput
  body.rows = Array.from({ length: 45 }, (_, at) => rowOf({ key: 'f' + at, label: 'Flow ' + at, under: 'air · widget', printed: at + '.000', unit: 'kilogram' }))
  openPanel('inventory')(fixture.structuredContent, panel)
  expect(count('#view table.rows tr')).toBe(20)
  const labels = () => Array.from(document.querySelectorAll('#view table.rows th[scope="row"]'), (th) => th.firstChild?.textContent)
  expect(labels()[0]).toBe('Flow 0')
  expect(labels()[19]).toBe('Flow 19')
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#actions .more button')).toEqual(['Show all', 'Next page'])
  expect(texts('#actions button')).not.toContain('Add to a report')
  expect(texts('#actions button')).not.toContain('Start a report from this result')
  const show = Array.from(document.querySelectorAll('#actions .more button')).find((button) => button.textContent === 'Show all') as HTMLButtonElement
  fireEvent.click(show)
  expect(count('#view table.rows tr')).toBe(45)
  expect(labels()[44]).toBe('Flow 44')
  expect(texts('#actions .more button')).toEqual(['Next page'])
  expect(texts('#actions button')).not.toContain('Show all')
  const added = document.querySelectorAll('#view table.rows th[scope="row"]')[20] as HTMLElement
  expect(document.activeElement).toBe(added)
  expect(added.getAttribute('tabindex')).toBe('-1')
})

it('reads two flows alike apart by their sub-compartment', () => {
  const fixture = fixtureOf(panelInventory)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.rows = [
    rowOf({ key: 'a', label: 'Carbon dioxide, fossil', under: 'air · urban air · widget', printed: '3.85', unit: 'kilogram' }),
    rowOf({ key: 'b', label: 'Carbon dioxide, fossil', under: 'air · rural air · widget', printed: '0.5000', unit: 'kilogram' }),
  ]
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const cells = Array.from(document.querySelectorAll('#view table.rows th[scope="row"]'))
  expect(Array.from(cells, (th) => th.firstChild?.textContent)).toEqual(['Carbon dioxide, fossil', 'Carbon dioxide, fossil'])
  expect(texts('#view table.rows .under')).toEqual(['air · urban air · widget', 'air · rural air · widget'])
  expect(cells[0].textContent).not.toBe(cells[1].textContent)
})

it('prints inventory amounts as the body prints them', () => {
  const fixture = fixtureOf(panelInventory)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.rows = [
    rowOf({ key: 'a', label: 'Carbon dioxide, fossil', under: 'air · widget', printed: '3.85', unit: 'kilogram' }),
    rowOf({ key: 'b', label: 'Carbon dioxide, fossil', under: 'air · widget', printed: '6.583 × 10⁻¹⁹', unit: 'kilogram' }),
  ]
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#view table.rows td.num')).toEqual(['3.85 kilogram', '6.583 × 10⁻¹⁹ kilogram'])
  expect(texts('#view table.rows td.num .figure')).toEqual(['3.85', '6.583 × 10⁻¹⁹'])
  expect(texts('#view table.rows td.num .unit')).toEqual(['kilogram', 'kilogram'])
})

it('keeps common units whole and wraps only a long unit in its box', () => {
  const fixture = fixtureOf(panelInventory)
  const body = fixture._meta['ecosemantic/panel'].body as PanelBodyInput
  body.rows = [
    rowOf({ key: 'a', label: 'Carbon dioxide, fossil', printed: '0.186', unit: 'kg CO2 eq' }),
    rowOf({ key: 'b', label: 'Steel', printed: '1.000', unit: 'kilogram' }),
    rowOf({ key: 'c', label: 'Water', printed: '2.000', unit: 'cubic meter' }),
    rowOf({ key: 'd', label: 'Land', printed: '3.000', unit: 'square meter-year' }),
  ]
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#view table.rows td.num')).toEqual([
    '0.186 kg CO2 eq',
    '1.000 kilogram',
    '2.000 cubic meter',
    '3.000 square meter-year',
  ])
  expect(texts('#view table.rows td.num .figure')).toEqual(['0.186', '1.000', '2.000', '3.000'])
  expect(texts('#view table.rows td.num .unit')).toEqual([
    'kg CO2 eq',
    'kilogram',
    'cubic meter',
    'square meter-year',
  ])
  expect(Array.from(document.querySelectorAll('#view table.rows td.num .unit'), (unit) => unit.className)).toEqual([
    'unit',
    'unit',
    'unit',
    'unit long',
  ])
})

it('asks the next page by the body s own call and draws the page it lands with', async () => {
  const fixture = fixtureOf(panelInventoryMore)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  const next = fixtureOf(panelInventory)
  const sent = answering({ calculate_inventory: { result: { structuredContent: next.structuredContent, _meta: next._meta } } })
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const button = document.querySelector('#actions .more button') as HTMLButtonElement
  expect(button.textContent).toBe('Next page')
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  expect(texts('#status')).toEqual(['Working…'])
  expect(calls(sent)).toEqual([
    { name: 'calculate_inventory', arguments: { cursor: '1', limit: 1, product_system_id: 'bb309f67-e625-53b4-8e7c-3062610d2de0' } },
  ])
  await waitFor(() => expect(Array.from(document.querySelectorAll('#view table.rows th[scope="row"]'), (th) => th.firstChild?.textContent)).toEqual(['Carbon dioxide, fossil', 'Methane, fossil']))
  const landed = document.querySelector('#view table.rows th[scope="row"]') as HTMLElement
  expect(document.activeElement).toBe(landed)
  expect(landed.getAttribute('tabindex')).toBe('-1')
  expect(texts('#status')).toEqual([''])
  expect(texts('#actions button')).not.toContain('Next page')
})

it('keeps the rows and frees Next page when the tool refuses', async () => {
  const fixture = fixtureOf(panelInventoryMore)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  const sent = answering({ calculate_inventory: REFUSED })
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const button = document.querySelector('#actions .more button') as HTMLButtonElement
  const row = document.querySelector('#view table.rows th[scope="row"]') as HTMLElement
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  await waitFor(() => expect(texts('#status')).toEqual(['the report moved on']))
  expect(button.disabled).toBe(false)
  expect(Array.from(document.querySelectorAll('#view table.rows th[scope="row"]'), (th) => th.firstChild?.textContent)).toEqual(['Carbon dioxide, fossil'])
  expect(document.querySelector('#view table.rows th[scope="row"]')).toBe(row)
  expect(calls(sent)).toHaveLength(1)
})

it('keeps the rows and frees Next page when the host refuses the call', async () => {
  const fixture = fixtureOf(panelInventoryMore)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  const sent = answering({ calculate_inventory: HOST_REFUSED })
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  const button = document.querySelector('#actions .more button') as HTMLButtonElement
  const row = document.querySelector('#view table.rows th[scope="row"]') as HTMLElement
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  await waitFor(() => expect(texts('#status')).toEqual(['the host refused the call']))
  expect(button.disabled).toBe(false)
  expect(Array.from(document.querySelectorAll('#view table.rows th[scope="row"]'), (th) => th.firstChild?.textContent)).toEqual(['Carbon dioxide, fossil'])
  expect(document.querySelector('#view table.rows th[scope="row"]')).toBe(row)
  expect(calls(sent)).toHaveLength(1)
})

it('keeps Next page disabled across Show all while its call is out', async () => {
  const fixture = fixtureOf(panelInventory)
  const panel = fixture._meta['ecosemantic/panel']
  panel.again = fixtureOf(panelInventoryMore)._meta['ecosemantic/panel'].again ?? null
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  const body = panel.body as PanelBodyInput
  body.rows = Array.from({ length: 45 }, (_, at) => rowOf({ key: 'f' + at, label: 'Flow ' + at, under: 'air · widget', printed: at + '.000', unit: 'kilogram' }))
  const sent = answering({})
  openPanel('inventory')(fixture.structuredContent, panel)
  const next = Array.from(document.querySelectorAll('#actions .more button')).find((button) => button.textContent === 'Next page') as HTMLButtonElement
  fireEvent.click(next)
  expect(calls(sent)).toHaveLength(1)
  const show = Array.from(document.querySelectorAll('#actions .more button')).find((button) => button.textContent === 'Show all') as HTMLButtonElement
  fireEvent.click(show)
  const nextAgain = Array.from(document.querySelectorAll('#actions .more button')).find((button) => button.textContent === 'Next page') as HTMLButtonElement
  expect(nextAgain.disabled).toBe(true)
  fireEvent.click(nextAgain)
  expect(calls(sent)).toHaveLength(1)
  const held = sent.find((one) => one.method === 'tools/call')
  const landed = fixtureOf(panelInventory)
  said({ id: held?.id, result: { structuredContent: landed.structuredContent, _meta: landed._meta } })
  await waitFor(() => expect(texts('#status')).toEqual(['']))
})

it('offers no sorting header or form in the inventory', () => {
  const fixture = fixtureOf(panelInventory)
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(count('input')).toBe(0)
  expect(count('select')).toBe(0)
  expect(count('form')).toBe(0)
  expect(count('#view table.rows thead')).toBe(0)
  expect(count('#view table.rows th[data-key]')).toBe(0)
  const before = texts('#view table.rows td.num')
  fireEvent.click(document.querySelector('#view table.rows th') as HTMLElement)
  expect(texts('#view table.rows td.num')).toEqual(before)
  expect(Array.from(document.querySelectorAll('#view table.rows th[scope="row"]'), (th) => th.firstChild?.textContent)).toEqual(['Carbon dioxide, fossil', 'Methane, fossil'])
})

it('says no drawing and offers the page alone for an inventory without a panel or body', () => {
  const fixture = fixtureOf(panelInventory)
  fixture.structuredContent.view_url = 'http://127.0.0.1:1/systems/widget/results'
  openPanel('inventory')(fixture.structuredContent, null)
  expect(texts('#view')).toEqual(['This server sends this panel no drawing'])
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#footer button')).toEqual([])
  expect(texts('#footer .place')).toEqual(['This answer does not say where it comes from'])
  fixture._meta['ecosemantic/panel'].body = null
  openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
  expect(texts('#view')).toEqual(['This server sends this panel no drawing'])
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('draws the inventory as ever with unknown panel, body and row fields', () => {
  const fixture = fixtureOf(panelInventory)
  const panel = fixture._meta['ecosemantic/panel']
  panel.future = 'kept'
  const body = panel.body as PanelBodyInput
  body.future = 'kept'
  body.rows[0].future = 'kept'
  openPanel('inventory')(fixture.structuredContent, panel)
  expect(Array.from(document.querySelectorAll('#view table.rows th[scope="row"]'), (th) => th.firstChild?.textContent)).toEqual(['Carbon dioxide, fossil', 'Methane, fossil'])
  expect(texts('.headline-method')).toEqual(['per 1 unit widget\u00a0\u00b7 Base case\u00a0\u00b7 Every elementary flow\u00a0\u00b7 by compartment, then name\u00a0\u00b7 Database: fixture'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('prints markup in the inventory body and place as text', () => {
  const payload = '"><img src=x onerror=alert(1)>'
  const fixture = fixtureOf(panelInventory)
  const panel = fixture._meta['ecosemantic/panel']
  panel.place = payload
  const body = panel.body as PanelBodyInput
  body.title = payload
  body.facts = [payload, payload]
  body.warnings = [payload]
  body.notes = [payload]
  body.rows = [rowOf({ label: payload, under: payload, printed: payload, unit: payload })]
  openPanel('inventory')(fixture.structuredContent, panel)
  expect(texts('#title')).toEqual([payload])
  expect(texts('.headline-method')).toEqual([payload + '\u00a0\u00b7 ' + payload])
  expect(texts('.warnings p')).toEqual([payload])
  expect(Array.from(document.querySelectorAll('#view table.rows th'), (th) => th.firstChild?.textContent)).toEqual([payload])
  expect(texts('#view table.rows .under')).toEqual([payload])
  expect(texts('#view table.rows td.num')).toEqual([payload + ' ' + payload])
  expect(texts('#view .note')).toEqual([payload])
  expect(texts('#footer .place')).toEqual(['Calculated on: ' + payload])
  expect(count('img')).toBe(0)
})

it('passes axe over the inventory fixtures and a body of forty-five rows', async () => {
  for (const source of [panelInventory, panelInventoryMore]) {
    installPanelStyle('inventory')
    const fixture = fixtureOf(source)
    openPanel('inventory')(fixture.structuredContent, fixture._meta['ecosemantic/panel'])
    await expectNoAxeViolations(document.body)
  }
  const many = fixtureOf(panelInventory)
  const body = many._meta['ecosemantic/panel'].body as PanelBodyInput
  body.rows = Array.from({ length: 45 }, (_, at) => rowOf({ key: 'f' + at, label: 'Flow ' + at, under: 'air · widget', printed: at + '.000', unit: 'kilogram' }))
  body.warnings = ['one', 'two', 'three']
  installPanelStyle('inventory')
  openPanel('inventory')(many.structuredContent, many._meta['ecosemantic/panel'])
  await expectNoAxeViolations(document.body)
})

it('hands each panel its recorded answer and says the place the server answered from', () => {
  for (const [name, fixture] of Object.entries(PANEL_FIXTURES)) {
    openPanel(name)
    handPanel(fixture)
    expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  }
})

it('offers opening the browser before adding to a report in the four calculation panels', () => {
  const impact = fixtureOf(panelImpact)
  openPanel('impact')
  handPanel({ ...impact, structuredContent: { ...impact.structuredContent, view_url: 'http://127.0.0.1:1/systems/abc/results' } })
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#actions .more button')).toEqual(['Add to a report'])
  handPanel({ ...impact, structuredContent: { ...impact.structuredContent, view_url: null } })
  expect(texts('#actions .primary')).toEqual(['Add to a report'])
  expect(count('#footer button')).toBe(0)
  const contribution = fixtureOf(panelContribution)
  openPanel('contribution')
  handPanel({ ...contribution, structuredContent: { ...contribution.structuredContent, view_url: 'http://127.0.0.1:1/systems/abc/results' } })
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(texts('#actions .more button')).toEqual(['Add to a report'])
  handPanel({ ...contribution, structuredContent: { ...contribution.structuredContent, view_url: null } })
  expect(texts('#actions .primary')).toEqual(['Add to a report'])
  expect(count('#footer button')).toBe(0)
  const comparison = fixtureOf(panelComparison)
  openPanel('comparison')
  handPanel({ ...comparison, structuredContent: { ...comparison.structuredContent, view_url: 'http://127.0.0.1:1/systems/abc/results' } })
  expect(texts('#actions .primary')).toEqual(['Add to a report'])
  expect(count('#actions .more')).toBe(0)
  expect(count('#footer button')).toBe(0)
  const inventoryFixture = panelInventory
  openPanel('inventory')
  handPanel({
    ...inventoryFixture,
    structuredContent: { ...inventoryFixture.structuredContent, view_url: 'http://127.0.0.1:1/systems/abc/results' },
  })
  expect(texts('#actions .primary')).toEqual(['Open in browser'])
  expect(count('#actions .more')).toBe(0)
  expect(texts('#actions button')).not.toContain('Add to a report')
  expect(count('#footer button')).toBe(0)
  handPanel({ ...inventoryFixture, structuredContent: { ...inventoryFixture.structuredContent, view_url: null } })
  expect(count('#actions button')).toBe(0)
  expect(count('#footer button')).toBe(0)
})

it('keeps the comparison line it hands the model context', () => {
  const sent = answering({})
  openPanel('comparison')
  handPanel(panelComparison)
  expect(sent.filter((one) => one.method === 'ui/update-model-context').map((one) => one.params)).toEqual([
    { content: [{ type: 'text', text: 'the comparison of 2 sources over 1 methods is open in the chat' }] },
  ])
})

it('draws no input, select or form in any of the five panels', () => {
  for (const [name, fixture] of Object.entries(PANEL_FIXTURES)) {
    openPanel(name)
    handPanel(fixture)
    expect(count('input')).toBe(0)
    expect(count('select')).toBe(0)
    expect(count('form')).toBe(0)
  }
})

it('holds the four calculation panels parts in a parts box and leaves the report view', () => {
  for (const [name, fixture] of Object.entries(PANEL_FIXTURES)) {
    openPanel(name)
    handPanel(fixture)
    expect(document.getElementById('view')?.classList.contains('parts')).toBe(name !== 'report')
  }
})

it('says a result names no place without the panel metadata, and draws an unknown field as ever', () => {
  const content = panelImpact.structuredContent
  const known = panelImpact._meta['ecosemantic/panel']
  openPanel('impact')
  handPanel({ structuredContent: content })
  expect(texts('#footer .place')).toEqual(['This answer does not say where it comes from'])
  expect(texts('#actions button')).not.toContain('Add to a report')
  handPanel({ structuredContent: content, _meta: {} })
  expect(texts('#footer .place')).toEqual(['This answer does not say where it comes from'])
  expect(texts('#actions button')).not.toContain('Add to a report')
  handPanel({ structuredContent: content, _meta: { 'ecosemantic/panel': { ...known, future: 'kept' } } })
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  expect(texts('#actions button')).toEqual(['Add to a report'])
})

it('words adding to a report by the reports the place holds and sends one message without calling a tool', () => {
  const fixture = fixtureOf(panelImpact)
  const content = fixture.structuredContent
  const entry = { ...fixture._meta['ecosemantic/panel'], result: 'the impact of widget', reports: true }
  openPanel('impact')
  handPanel({ structuredContent: content, _meta: { 'ecosemantic/panel': { ...entry, reports: false } } })
  expect(texts('#actions button')).toEqual([])
  handPanel({ structuredContent: content, _meta: { 'ecosemantic/panel': { ...entry, result: null } } })
  expect(texts('#actions button')).toEqual([])
  handPanel({ structuredContent: content, _meta: { 'ecosemantic/panel': { ...entry, reports: false } } })
  expect(texts('#actions button')).toEqual([])
  handPanel({ structuredContent: content, _meta: { 'ecosemantic/panel': entry } })
  expect(texts('#actions button')).toEqual(['Add to a report'])
  const sent = answering({})
  fireEvent.click(document.querySelector('#actions button') as HTMLButtonElement)
  expect(sent.filter((one) => one.method === 'ui/message').map((one) => one.params)).toEqual([
    {
      role: 'user',
      content: [
        {
          type: 'text',
          text: 'Add this result to a report: the impact of widget. Ask me which report and which section, or offer to start a new one.',
        },
      ],
    },
  ])
  expect(calls(sent)).toEqual([])
})

it('draws a place and sends a result holding markup as text, never as markup', () => {
  const payload = '<img src=x onerror=alert(1)>'
  const fixture = fixtureOf(panelImpact)
  openPanel('impact')
  const sent = answering({})
  handPanel({
    structuredContent: fixture.structuredContent,
    _meta: { 'ecosemantic/panel': { ...fixture._meta['ecosemantic/panel'], place: payload, result: payload, reports: true } },
  })
  expect(texts('#footer .place')).toEqual(['Calculated on: ' + payload])
  expect(count('#footer img')).toBe(0)
  fireEvent.click(document.querySelector('#actions button') as HTMLButtonElement)
  expect(sent.filter((one) => one.method === 'ui/message').map((one) => one.params)).toEqual([
    {
      role: 'user',
      content: [
        {
          type: 'text',
          text: `Add this result to a report: ${payload}. Ask me which report and which section, or offer to start a new one.`,
        },
      ],
    },
  ])
})

it('reads a report first: its status, numbered tabs and each item by number and caption', () => {
  const render = openReportSections()
  const answer = structuredClone(REPORT)
  const section = answer.value.sections[0]
  const check = answer.value.check
  render(answer)
  expect(check.gates.every((gate) => gate.passed)).toBe(true)
  expect(texts('#chips .chip')).toEqual([
    'passes',
    check.sources_current + ' of ' + check.sources.length + ' sources current',
  ])
  expect(texts('#tabs button')).toEqual([section.number + ' ' + section.title])
  expect(texts('#tabs button.open')).toEqual([section.number + ' ' + section.title])
  expect(texts('#view .description')).toEqual([section.description])
  expect(texts('#view .caption')).toEqual(section.items.map(captionOf))
  expect(Array.from(document.querySelectorAll('#view .card'), (card) => card.getAttribute('data-block'))).toEqual(
    section.items.map((item) => item.id),
  )
})

it('shows the verdict for a report that holds no gate', () => {
  const answer = structuredClone(REPORT)
  answer.value.check.gates = []
  const render = openReportSections()
  render(answer)
  expect(texts('#chips .chip')).toEqual(['passes', '4 of 4 sources current'])
})

it('draws the model and lists it where a stage label is wider than its box', () => {
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(700)
  const fits = openReportSections()
  fits(structuredClone(REPORT))
  expect(count('[data-block="model"] .stage-graph')).toBe(1)
  expect(count('[data-block="model"] .stages li')).toBe(0)
  vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockReturnValue(701)
  const overflows = openReportSections()
  overflows(structuredClone(REPORT))
  expect(count('[data-block="model"] .stage-graph')).toBe(0)
  expect(count('[data-block="model"] .stages li')).toBe(2)
})

it('prints a stage listed figure in the list and reads it to the screen reader', () => {
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(700)
  const answer = structuredClone(REPORT)
  const model = answer.value.blocks.model as {
    graph: { nodes: { key: string; label: string; separate: boolean; printed: string; listed: string; share: number | null }[] }
  }
  const node = model.graph.nodes[0]
  node.separate = true
  node.share = null
  node.label = 'Frame production (outside the total)'
  node.printed = '−2.000'
  node.listed = '−2.000 kg CO2-Eq'
  const drawn = openReportSections()
  drawn(structuredClone(answer))
  const drawing = document.querySelector<HTMLElement>('.stage-graph')!
  expect(drawing.getAttribute('aria-label')).toContain(node.listed)
  vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockReturnValue(701)
  const listed = openReportSections()
  listed(structuredClone(answer))
  const items = document.querySelectorAll<HTMLElement>('[data-block="model"] .stages li')
  expect(items[0].textContent).toContain(node.listed)
})



it('dashes a stage separate, prints its words and reads them to the screen reader', () => {
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(700)
  const answer = structuredClone(REPORT)
  const model = answer.value.blocks.model as {
    graph: { nodes: { key: string; label: string; separate: boolean; printed: string; share: number | null }[] }
    layout: { roomy: { stages: { key: string; lines: string[] }[] }; close: { stages: { key: string; lines: string[] }[] } }
  }
  const node = model.graph.nodes[0]
  node.separate = true
  node.share = null
  node.label = 'Frame production (outside the total)'
  node.printed = '−2.000'
  for (const drawing of [model.layout.roomy, model.layout.close]) {
    drawing.stages = drawing.stages.map((stage) => (stage.key === node.key ? { ...stage, lines: [node.label] } : stage))
  }
  const render = openReportSections()
  render(answer)
  const box = document.querySelector<HTMLElement>('[data-stage="' + node.key + '"]')
  expect(box).not.toBeNull()
  expect(box!.className).toContain('unnamed')
  expect(box!.textContent).toContain(node.label)
  expect(box!.textContent).toContain(node.printed)
  const drawing = document.querySelector<HTMLElement>('.stage-graph')!
  expect(drawing.getAttribute('aria-label')).toContain('outside the total')
})


it('prints the separate line of a headline under what the result is per', () => {
  const answer = structuredClone(REPORT)
  const line = 'Outside the total: D (−2.000 kg CO2-Eq).'
  ;(answer.value.blocks.result as { separate: string }).separate = line
  const render = openReportSections()
  render(answer)
  expect(texts('[data-block="result"] .headline-separate')).toEqual([line])
})

it('prints the taken line of a headline under the separate line, or in its place', () => {
  const answer = structuredClone(REPORT)
  const separate = 'Outside the total: D (−2.000 kg CO2-Eq).'
  const taken = 'This total counts amounts below zero: E (−4.000 kg CO2-Eq).'
  const result = answer.value.blocks.result as { separate: string; taken: string }
  result.separate = separate
  result.taken = taken
  const render = openReportSections()
  render(answer)
  expect(texts('[data-block="result"] .headline-separate')).toEqual([separate, taken])
  const reopened = openReportSections()
  const without = structuredClone(REPORT)
  const one = without.value.blocks.result as { separate: string; taken: string }
  one.separate = ''
  one.taken = taken
  reopened(without)
  expect(texts('[data-block="result"] .headline-separate')).toEqual([taken])
})


it('draws a table row separate under a rule with its empty share printing nothing', () => {
  const answer = structuredClone(REPORT)
  answerItemIn(answer, 'processes').table = true
  const table = tableBlock(answer, 'processes')
  const row = structuredClone(table.rows[0])
  table.rows = [
    ...table.rows,
    {
      ...row,
      key: 'separate',
      label: 'D (outside the total)',
      cells: [-2.0, null],
      printed: ['−2.000', ''],
      terms: [null, null],
      separate: true,
    },
  ]
  const render = openReportSections()
  render(answer)
  const rows = Array.from(document.querySelectorAll<HTMLTableRowElement>('[data-block="processes"] table tbody tr'))
  const separate = rows.find((one) => one.textContent?.includes('D (outside the total)'))
  expect(separate).toBeDefined()
  expect(separate!.className).toContain('separate')
  expect(separate!.textContent).toContain('−2.000')
  expect(separate!.querySelectorAll('td')[1].textContent).toBe('')
})

it('shows fails for a report that does not pass though every gate passes', () => {
  const answer = structuredClone(REPORT)
  answer.value.check.passed = false
  const render = openReportSections()
  render(answer)
  expect(answer.value.check.gates.every((gate) => gate.passed)).toBe(true)
  expect(texts('#chips .chip')).toEqual(['fails', '4 of 4 sources current'])
})

it('shows the open points a report carries under their heading and no narrative s open points', () => {
  const answer = structuredClone(REPORT)
  const open = [{ alias: 'a', block_id: null, text: 'a counts every stage and nobody decided it: A, B. Say which stand outside its total, or that every one counts.' }]
  answer.value.check.open = open
  const render = openReportSections()
  render(answer)
  expect(document.querySelector('#open .heading')?.textContent).toBe('Open points')
  expect(texts('#open li')).toEqual(open.map((point) => point.text))
})

it('opens a report that does not pass with the draft banner and its lines, and with none while it passes', () => {
  const answer = structuredClone(REPORT)
  const section = answer.value.sections[0]
  const item = answerItemIn(answer, 'scores')
  item.gap = 'This figure has nothing to show.'
  answer.value.check.passed = false
  answer.value.draft = {
    heading: 'Draft · incomplete',
    lines: [
      {
        section_id: section.id,
        block_id: item.id,
        text: section.number + ' ' + section.title + ' — ' + item.caption + ': ' + item.gap,
      },
    ],
    groups: [
      {
        text: 'This figure has nothing to show.',
        count: '1 part',
        parts: [
          {
            section_id: section.id,
            block_id: item.id,
            name: section.number + ' ' + section.title + ' — ' + item.caption,
            reason: null,
          },
        ],
      },
    ],
    next: 'review',
  }
  const render = openReportSections()
  render(answer)
  expect(texts('#draft .heading')).toEqual(['Draft · incomplete'])
  expect(texts('#draft li')).toEqual([section.number + ' ' + section.title + ' — ' + item.caption + ': ' + item.gap])
  const reopened = openReportSections()
  reopened(structuredClone(REPORT))
  expect(texts('#draft .heading')).toEqual([])
  expect(texts('#draft li')).toEqual([])
})

it('draws the gap of a block that draws nothing with the engine reason under Details', () => {
  const answer = structuredClone(REPORT)
  answer.value.check.passed = false
  const item = answerItemIn(answer, 'scores')
  item.chart = null
  item.table = false
  item.gap = 'This figure has nothing to show.'
  const table = tableBlock(answer, 'scores')
  table.state = 'unavailable'
  table.causes = ['no_rows']
  table.reason = 'the source holds no score'
  const render = openReportSections()
  render(answer)
  const card = cardOf('scores')
  expect(card.querySelector('.gap')?.textContent).toBe(item.gap)
  expect(card.querySelectorAll('table')).toHaveLength(0)
  expect(card.querySelector('details summary')?.textContent).toBe('Details')
  expect((card.querySelector('details') as HTMLDetailsElement).open).toBe(false)
  expect(card.querySelector('details .note')?.textContent).toBe('the source holds no score')
})

it('shows the verdict for a report whose gate fails', () => {
  const answer = structuredClone(REPORT)
  answer.value.check.passed = false
  answer.value.check.gates[0].passed = false
  answer.value.draft = { heading: 'Draft · a check fails', lines: [], groups: [], next: 'review' }
  const render = openReportSections()
  render(answer)
  expect(texts('#chips .chip')).toEqual(['fails', '4 of 4 sources current'])
  expect(texts('#draft .heading')).toEqual(['Draft · a check fails'])
})

it('heads a table by short label with the full label as its title, and prints the server cells', () => {
  const answer = structuredClone(REPORT)
  const scores = tableBlock(answer, 'scores')
  const render = openReportSections()
  render(answer)
  const card = cardOf('scores')
  expect(Array.from(card.querySelectorAll('thead th .short'), (held) => held.textContent)).toEqual(
    scores.columns.map((column) => column.short_label),
  )
  expect(Array.from(card.querySelectorAll('thead th'), (held) => held.getAttribute('title'))).toEqual(
    scores.columns.map((column) => column.label),
  )
  expect(Array.from(card.querySelectorAll('tbody td'), (held) => held.textContent)).toEqual(
    scores.rows.flatMap((row) => row.printed),
  )
  expect(Array.from(card.querySelectorAll('tbody th'), (held) => held.textContent)).toEqual(
    scores.rows.map((row) => row.label),
  )
  expect(Array.from(card.querySelectorAll('thead th .unit'), (held) => held.textContent)).toEqual(
    scores.columns.map((column) => column.unit),
  )
})

it('stacks a table of more columns than the panel lays, one record per row, and draws no table', () => {
  const answer = structuredClone(REPORT)
  answerItemIn(answer, 'sources').layout = {
    transposed: false,
    wide: true,
    parts: [Array.from({ length: 12 }, (_, at) => at), [12]],
  }
  const table = tableBlock(answer, 'sources')
  table.kind = 'contribution'
  const given = table.columns
  table.columns = Array.from(
    { length: 13 },
    (_, at) => given[at] ?? { key: 'extra_' + at, label: 'extra ' + at, short_label: 'extra ' + at, unit: null, separate: false },
  )
  const width = table.columns.length
  table.rows = table.rows.map((row) => ({
    ...row,
    cells: [...row.cells, ...Array.from({ length: width - row.cells.length }, () => 'held')],
    printed: [...row.printed, ...Array.from({ length: width - row.printed.length }, (_, at) => 'v' + at)],
    terms: [...row.terms, ...Array.from({ length: width - row.terms.length }, () => null)],
  }))
  const render = openReportSections()
  render(answer)
  expect(cardOf('sources').querySelectorAll('table')).toHaveLength(0)
  expect(texts('[data-block="sources"] .record-label')).toEqual(table.rows.map((row) => row.label))
  expect(texts('[data-block="sources"] .record-lines li')).toEqual(
    table.rows.flatMap((row) =>
      table.columns.flatMap((column, at) => (row.printed[at] === '' ? [] : [column.short_label + ': ' + row.printed[at]])),
    ),
  )
  expect(cardOf('scores').querySelectorAll('table')).toHaveLength(1)
})

it('draws a matrix as a table and as records by container width, the unit under the name', () => {
  const answer = structuredClone(REPORT)
  answerItemIn(answer, 'scores').layout = { transposed: false, wide: true, parts: [[0, 1, 2]] }
  const table = tableBlock(answer, 'scores')
  table.kind = 'stage_matrix'
  table.columns = [
    { key: 'unit', label: 'Unit', short_label: 'Unit', unit: null, separate: false },
    { key: 'missing', label: 'Missing', short_label: 'Missing', unit: null, separate: false },
    { key: 'total', label: 'Total', short_label: 'Total', unit: null, separate: false },
  ]
  table.rows = table.rows.slice(0, 1).map((row) => ({
    ...row,
    label: 'GWP-fossil',
    cells: ['kg CO2 eq', 'not declared', 2.5],
    printed: ['kg CO2 eq', 'not declared', '2.5'],
    terms: [null, null, null],
    unit: 'kg CO2 eq',
  }))
  const render = openReportSections()
  render(answer)
  const card = cardOf('scores')
  const held = card.querySelector('.matrix-table table') as HTMLTableElement
  expect(held).not.toBeNull()
  expect(Array.from(held.querySelectorAll('thead th')).map((cell) => cell.textContent)).toEqual([
    'Missing',
    'Total',
  ])
  expect(Array.from(held.querySelectorAll('thead th'))[0]).toHaveClass('right')
  const name = held.querySelector('tbody th') as HTMLElement
  expect(name).toHaveClass('name')
  expect(name.textContent).toContain('GWP-fossil')
  expect(name.querySelector('.unit')?.textContent).toBe('kg CO2 eq')
  expect(Array.from(held.querySelectorAll('tbody td')).map((cell) => cell.textContent)).toEqual([
    'not declared',
    '2.5',
  ])
  expect(Array.from(card.querySelectorAll('.matrix-records .record-label')).map((cell) => cell.textContent)).toEqual(['GWP-fossil, kg CO2 eq'])
  expect(Array.from(card.querySelectorAll('.matrix-records .record-lines li')).map((cell) => cell.textContent)).toEqual([
    'Missing: not declared',
    'Total: 2.5',
  ])
  const css = panelCss('report')
  expect(declarationsOf(css, '.matrix')).toContain('container-type: inline-size')
  expect(declarationsOf(css, '.matrix-table')).toContain('overflow-x: auto')
  expect(containerOf(css, 'min-width: 560px')).toContain('.matrix-table')
  expect(containerOf(css, 'min-width: 560px')).toContain('.matrix-records')
})

it('draws the matrix rule beside the first column reported separately and no other', () => {
  const render = openReportSections()
  render(answerWithTable(separateColumnsMatrix()))
  const card = cardOf('matrixHand')
  const table = card.querySelector('.matrix-table table') as HTMLTableElement
  const heads = Array.from(table.querySelectorAll('thead th'))
  expect(heads.map((head) => head.classList.contains('separate-column'))).toEqual([
    false,
    false,
    false,
    true,
    false,
  ])
  const rows = Array.from(table.querySelectorAll('tbody tr'))
  expect(rows).toHaveLength(2)
  for (const row of rows) {
    const cells = Array.from(row.querySelectorAll('td'))
    expect(cells.map((cell) => cell.classList.contains('separate-column'))).toEqual([
      false,
      false,
      false,
      true,
      false,
    ])
  }
})

it('puts the row rule class on the first row reported separately alone in a table and in records', () => {
  const answer = answerWithTable(separateRowsTable())
  const render = openReportSections()
  render(answer)
  const rows = Array.from(cardOf('rowsHand').querySelectorAll('tbody tr'))
  expect(rows).toHaveLength(4)
  expect(rows.map((row) => row.classList.contains('separate'))).toEqual([
    false,
    false,
    true,
    false,
  ])
  const wide = openReportSections()
  wide(answerWithTable(separateRowsTable(), true))
  const records = Array.from(cardOf('rowsHand').querySelectorAll('.record'))
  expect(records).toHaveLength(4)
  expect(records.map((record) => record.classList.contains('separate'))).toEqual([
    false,
    false,
    true,
    false,
  ])
})

it('draws the recorded parameter table as a table from 860 px and as records below, texts left', () => {
  const answer = structuredClone(REPORT)
  const render = openReportSections()
  render(answer)
  const card = cardOf('parameters')
  const held = card.querySelector('table') as HTMLTableElement
  expect(held).not.toBeNull()
  expect(Array.from(held.querySelectorAll('thead th')).map((cell) => cell.textContent)).toEqual([
    'What it is',
    'Value',
    'Unit',
    'Spread',
    'Cases',
  ])
  expect(Array.from(held.querySelectorAll('tbody th')).map((cell) => cell.textContent)).toEqual([
    'frame_mass',
    'frame_steel',
  ])
  const cells = Array.from(held.querySelectorAll('tbody tr')[0]!.querySelectorAll('td'))
  expect(cells.map((cell) => cell.textContent)).toEqual([
    'frame per widget',
    '0.250',
    'kilogram',
    'fixed',
    'heavy',
  ])
  expect(cells[2]).toHaveClass('left')
  expect(cells[0]).toHaveClass('left')
  expect(cells[3]).toHaveClass('left')
  expect(cells[4]).toHaveClass('left')
  expect(cells[1]).not.toHaveClass('left')
  for (const cell of [cells[1]!, cells[2]!, cells[3]!]) expect(cell).toHaveClass('nowrap')
  const records = card.querySelector('.matrix-records') as HTMLElement
  expect(records).not.toBeNull()
  expect(Array.from(records.querySelectorAll('.record-label')).map((one) => one.textContent)).toEqual([
    'frame_mass',
    'frame_steel',
  ])
  expect(Array.from(records.querySelectorAll('.record-lines li')).slice(0, 5).map((one) => one.textContent)).toEqual([
    'What it is: frame per widget',
    'Value: 0.250',
    'Unit: kilogram',
    'Spread: fixed',
    'Cases: heavy',
  ])
  const css = panelCss('report')
  expect(declarationsOf(css, '.parameter')).toContain('container-type: inline-size')
  expect(containerOf(css, 'min-width: 860px')).toContain('.parameter .matrix-table')
  expect(containerOf(css, 'min-width: 860px')).toContain('.parameter .matrix-records')
  expect(declarationsOf(css, '.parameter td.nowrap')).toContain('white-space: nowrap')
  expect(declarationsOf(css, '.parameter th, .parameter td')).toContain('overflow-wrap: normal')
})

it('draws a source table s lead and listed fields with one table and never stacks it', () => {
  const answer = structuredClone(REPORT)
  answerItemIn(answer, 'sources').layout = {
    transposed: false,
    wide: true,
    parts: [Array.from({ length: 12 }, (_, at) => at), [12]],
  }
  const table = tableBlock(answer, 'sources')
  const given = table.columns
  table.columns = Array.from(
    { length: 13 },
    (_, at) => given[at] ?? { key: 'extra_' + at, label: 'extra ' + at, short_label: 'extra ' + at, unit: null, separate: false },
  )
  const width = table.columns.length
  table.rows = table.rows.map((row) => ({
    ...row,
    cells: [...row.cells, ...Array.from({ length: width - row.cells.length }, () => 'held')],
    printed: [...row.printed, ...Array.from({ length: width - row.printed.length }, (_, at) => 'v' + at)],
    terms: [...row.terms, ...Array.from({ length: width - row.terms.length }, () => null)],
  }))
  table.lead = [
    { text: 'The 2 sources read ', style: 'plain' },
    { text: 'Cátodo de cobre', style: 'strong' },
    { text: ' at the hash ', style: 'plain' },
    { text: 'abc123', style: 'code' },
  ]
  table.listed = [{ number: 1, label: 'Caso base', fields: [{ key: 'declared unit', value: 'un kilogramo de cátodo' }] }]
  const render = openReportSections()
  render(answer)
  const card = cardOf('sources')
  expect(card.querySelectorAll('table')).toHaveLength(1)
  expect(card.querySelectorAll('.record')).toHaveLength(0)
  expect(card.querySelector('.lead strong')?.textContent).toBe('Cátodo de cobre')
  expect(card.querySelector('.lead code')?.textContent).toBe('abc123')
  expect(texts('[data-block="sources"] .listed-label')).toEqual(['1 Caso base'])
  expect(texts('[data-block="sources"] .listed-key')).toEqual(['declared unit'])
  expect(texts('[data-block="sources"] .listed-value')).toEqual(['un kilogramo de cátodo'])
})

it('draws a comparison of more indicators than sources with its indicators as rows', () => {
  const answer = structuredClone(REPORT)
  answerItemIn(answer, 'scores').layout = { transposed: true, wide: false, parts: [[0, 1, 2]] }
  const table = tableBlock(answer, 'scores')
  const sources = ['widget', 'bolt', 'crate']
  table.columns = Array.from({ length: 8 }, (_, at) => ({
    key: 'm_' + at,
    label: 'gwp > category ' + at + ' > GWP100',
    short_label: 'Category ' + at,
    unit: 'kg CO2-Eq',
    separate: false,
  }))
  table.rows = sources.map((key, at) => ({
    key,
    label: key + ' [GLO]',
    cells: table.columns.map((_, column) => at + column + 1),
    printed: table.columns.map((_, column) => String(at + column + 1)),
    terms: table.columns.map(() => null),
    unit: null,
    method_id: null,
    family: null,
    separate: false,
  }))
  const render = openReportSections()
  render(answer)
  const card = cardOf('scores')
  expect(Array.from(card.querySelectorAll('thead th .short'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.label),
  )
  expect(card.querySelectorAll('thead th .unit')).toHaveLength(0)
  expect(Array.from(card.querySelectorAll('tbody th'), (held) => held.textContent)).toEqual(
    table.columns.map((column) => column.short_label + column.unit),
  )
  expect(Array.from(card.querySelectorAll('tbody td'), (held) => held.textContent)).toEqual(
    table.columns.flatMap((_, column) => table.rows.map((row) => row.printed[column])),
  )
})

it('draws a bar per value column where the answer places it, with each row printed value and share', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const chart = table.drawn[0] as BarsChart
  expect(chart.form).toBe('bars')
  expect(chart.panels).toHaveLength(1)
  const panel = chart.panels[0]
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  expect(card.querySelectorAll('.bars')).toHaveLength(1)
  expect(Array.from(card.querySelectorAll('.bar-row .label'), (held) => held.textContent)).toEqual(
    panel.bars.map((bar) => bar.label),
  )
  expect(Array.from(card.querySelectorAll('.bar-row .value'), (held) => held.textContent)).toEqual(
    panel.bars.map((bar) => bar.printed),
  )
  expect(Array.from(card.querySelectorAll('.bar-row .share'), (held) => held.textContent)).toEqual(
    panel.bars.map((bar) => bar.share),
  )
  const fills = card.querySelectorAll('.bar-row .fill')
  panel.bars.forEach((bar, at) => {
    const low = bar.start < bar.end ? bar.start : bar.end
    const high = bar.start < bar.end ? bar.end : bar.start
    expect(fills[at]).toHaveStyle({ left: low * 100 + '%', width: (high - low) * 100 + '%' })
  })
  expect(card.querySelectorAll('.bar-grid')).toHaveLength(1)
  expect(card.querySelectorAll('.bar-grid .tick')).toHaveLength(0)
  expect(card.querySelectorAll('.bar-ticks')).toHaveLength(0)
  expect(card.querySelector('.total .total-value')?.textContent).toBe(chart.total)
})

it('draws a credit bar left of the zero line, hatched and outlined, and a zero piece in every track', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const chart = table.drawn[0] as BarsChart
  const panel = chart.panels[0]
  panel.scale = {
    low: -2,
    high: 2,
    zero: 0.5,
    ticks: [{ at: 0.5, printed: '0' }],
  }
  panel.bars = [
    { key: 'make', label: 'Mining', start: 0.5, end: 0.875, credit: false, printed: '+3.00', share: '' },
    { key: 'cut', label: 'Credit', start: 0.5, end: 0.125, credit: true, printed: '−2.00', share: '' },
  ]
  chart.total = '1.00'
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  const fills = card.querySelectorAll('.bar-row .fill')
  expect(fills).toHaveLength(2)
  expect(fills[1]).toHaveClass('credit-mark')
  expect(fills[1]).toHaveStyle({ left: '12.5%', width: '37.5%' })
  expect(card.querySelectorAll('.zero')).toHaveLength(0)
  const zeroes = card.querySelectorAll('.zero-line')
  expect(zeroes).toHaveLength(2)
  for (const zero of Array.from(zeroes)) {
    expect((zero as HTMLElement).style.left).toBe('50%')
    const cell = zero.parentElement as HTMLElement
    expect(cell.className).toContain('bar')
    const track = cell.querySelector('.bar-track') as HTMLElement
    expect(track).not.toBeNull()
    expect(track.contains(zero)).toBe(false)
  }
  const grid = card.querySelector('.bar-grid') as HTMLElement
  expect(grid.style.gridTemplateColumns).toBe('minmax(0, 1fr) minmax(0, 2.5fr) auto')
  expect(grid.style.getPropertyValue('--narrow-columns')).toBe('minmax(0, 1fr) auto')
  for (const [at, row] of Array.from(grid.querySelectorAll('.bar-row')).entries()) {
    for (const cell of Array.from(row.children)) expect((cell as HTMLElement).style.getPropertyValue('--row')).toBe(String(at + 1))
  }
  expect(grid.querySelectorAll('.share')).toHaveLength(0)
  const totalRule = grid.querySelector('.total-rule') as HTMLElement
  expect(totalRule.style.gridColumn).toBe('')
  const totalWord = card.querySelector('.total-word') as HTMLElement
  expect(totalWord.textContent).toBe(answer.value.words.total)
  expect(totalWord.style.gridColumn).toBe('')
  const totalValue = grid.querySelector('.total-value') as HTMLElement
  expect(totalValue.textContent).toBe('1.00')
  expect(totalValue.style.gridColumn).toBe('')
})

it('leaves an unprinted column out of the panel table and its bars', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  table.unprinted = ['share']
  answerItemIn(answer, 'processes').table = true
  const chart = table.drawn[0] as BarsChart
  chart.panels[0].bars = chart.panels[0].bars.map((bar) => ({ ...bar, share: '' }))
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  expect(Array.from(card.querySelectorAll('thead th .short'), (held) => held.textContent)).toEqual(['Climate change'])
  expect(card.textContent).not.toContain('77.0\u202f%')
  expect(card.textContent).not.toContain('20.6\u202f%')
  expect(card.querySelectorAll('.bar-grid .share')).toHaveLength(0)
})

it('leaves an unprinted column out of the panel transposed comparison too', () => {
  const answer = structuredClone(REPORT)
  answerItemIn(answer, 'scores').layout = { transposed: true, wide: false, parts: [[0, 1, 2]] }
  const table = tableBlock(answer, 'scores')
  const sources = ['widget', 'bolt', 'crate']
  table.kind = 'comparison_matrix'
  table.columns = Array.from({ length: 3 }, (_, at) => ({
    key: 'm_' + at,
    label: 'gwp > category ' + at + ' > GWP100',
    short_label: 'Category ' + at,
    unit: 'kg CO2-Eq',
    separate: false,
  }))
  table.rows = sources.map((key, at) => ({
    key,
    label: key + ' [GLO]',
    cells: table.columns.map((_, column) => at + column + 1),
    printed: table.columns.map((_, column) => String(at + column + 1)),
    terms: table.columns.map(() => null),
    unit: null,
    method_id: null,
    family: null,
    separate: false,
  }))
  table.unprinted = ['m_1']
  const render = openReportSections()
  render(answer)
  const card = cardOf('scores')
  expect(Array.from(card.querySelectorAll('thead th .short'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.label),
  )
  expect(Array.from(card.querySelectorAll('tbody th'), (held) => held.textContent)).toEqual(['Category 0kg CO2-Eq', 'Category 2kg CO2-Eq'])
  expect(Array.from(card.querySelectorAll('tbody td'), (held) => held.textContent)).toEqual([
    table.rows[0].printed[0],
    table.rows[1].printed[0],
    table.rows[2].printed[0],
    table.rows[0].printed[2],
    table.rows[1].printed[2],
    table.rows[2].printed[2],
  ])
})

it('draws an interval where the answer places it, with the answer heads and ticks under the rows', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  table.rows = table.rows.map((row, at) => ({
    ...row,
    cells: [at + 2, at + 1, at + 3, 400 + at],
    printed: [String(at + 2), String(at + 1), String(at + 3), String(400 + at)],
    terms: [null, null, null, null],
  }))
  const chart: IntervalChart = {
    form: 'interval',
    scale: {
      low: -4,
      high: 6,
      zero: 0.4,
      ticks: [
        { at: 0, printed: '−4' },
        { at: 0.4, printed: '0' },
        { at: 0.9, printed: '5' },
      ],
    },
    rows: table.rows.map((row, at) => ({
      key: row.key,
      label: row.label,
      low: 0.1 + at * 0.1,
      mid: 0.3 + at * 0.1,
      high: 0.6 + at * 0.1,
      printed: row.printed,
    })),
    heads: ['median head', 'low head', 'high head', 'draws head'],
    unit: 'kg CO2-Eq',
  }
  table.drawn = [chart]
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  expect(card.querySelectorAll('.bars')).toHaveLength(0)
  expect(card.querySelectorAll('.interval-row')).toHaveLength(table.rows.length)
  const grid = card.querySelector('.interval-grid') as HTMLElement
  expect(grid.parentElement).toBe(card.querySelector('.intervals'))
  const heads = grid.querySelectorAll('.head')
  expect(Array.from(heads, (head) => head.textContent)).toEqual(['median headkg CO2-Eq', 'low head', 'high head', 'draws head'])
  expect(grid.querySelectorAll('.figures')).toHaveLength(0)
  expect(Array.from(card.querySelectorAll('.interval-row .value'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[0]),
  )
  expect(Array.from(card.querySelectorAll('.interval-row .low'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[1]),
  )
  expect(Array.from(card.querySelectorAll('.interval-row .high'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[2]),
  )
  expect(Array.from(card.querySelectorAll('.interval-row .draws'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[3]),
  )
  expect(Array.from(card.querySelectorAll('.interval-head .short'), (held) => held.textContent)).toEqual(chart.heads)
  expect(texts('[data-block="processes"] .interval-head .unit')).toEqual(['kg CO2-Eq'])
  const spans = card.querySelectorAll('.interval-row .span')
  const midlines = card.querySelectorAll('.interval-row .median')
  chart.rows.forEach((row, at) => {
    expect(spans[at]).toHaveStyle({ left: row.low * 100 + '%', width: (row.high - row.low) * 100 + '%' })
    expect(midlines[at]).toHaveStyle({ left: row.mid * 100 + '%' })
  })
  const ticks = card.querySelectorAll('.interval-ticks .tick')
  expect(Array.from(ticks, (held) => held.textContent)).toEqual(['−4', '0', '5'])
  expect(ticks[2]).toHaveStyle({ left: '90%' })
  const axis = grid.querySelector('.axis') as HTMLElement
  expect(axis.style.gridRow).toBe('')
  for (const cell of grid.querySelectorAll('*')) expect((cell as HTMLElement).style.gridRow).toBe('')
  const long = 'A long label that must wrap instead of being cut with an ellipsis'
  chart.rows[0].label = long
  const again = openReportSections()
  again(answer)
  const wrapped = cardOf('processes').querySelector('.interval-row .label') as HTMLElement
  expect(wrapped.textContent).toBe(long)
  expect(wrapped).not.toHaveClass('truncate')
  expect(wrapped).not.toHaveAttribute('title')
  const name = chart.rows.map((row) => row.label + ': ' + chart.heads.map((head, at) => head + ' ' + row.printed[at] + (at === 0 && chart.unit !== null ? ' ' + chart.unit : '')).join(', ')).join('; ')
  expect(cardOf('processes').querySelector('[role="img"]')).toHaveAttribute('aria-label', name)
})

it('draws the bars separate under the total, hatched below zero, dashed and named outside it', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const chart = table.drawn[0] as BarsChart
  const panel = chart.panels[0]
  panel.scale = { low: -2, high: 2, zero: 0.5, ticks: [] }
  panel.bars = [
    { key: 'mine', label: 'Mining', start: 0.5, end: 1, credit: false, printed: '3.00', share: '75.0\u202f%' },
    { key: 'use', label: 'Use', start: 0.5, end: 0.75, credit: false, printed: '1.00', share: '25.0\u202f%' },
  ]
  panel.separate = [
    { key: 'd', label: 'D (outside the total)', start: 0.5, end: 0, credit: true, printed: '−2.00', share: '' },
    { key: 'e', label: 'E (outside the total)', start: 0.5, end: 0.75, credit: false, printed: '0.50', share: '' },
  ]
  chart.total = '4.00'
  openReportSections()(answer)
  const card = cardOf('processes')
  const image = card.querySelector('[role="img"]') as HTMLElement
  expect(image).toHaveAttribute('aria-label', 'Mining: 3.00, 75.0\u202f%; Use: 1.00, 25.0\u202f%; Total: 4.00; D (outside the total): −2.00; E (outside the total): 0.50')
  const grid = card.querySelector('.bar-grid') as HTMLElement
  const separateRows = Array.from(grid.querySelectorAll('.bar-separate-row')) as HTMLElement[]
  expect(separateRows).toHaveLength(2)
  expect(Array.from(grid.querySelectorAll('.bar-row .label'), (held) => held.textContent)).toEqual([
    'Mining',
    'Use',
    'D (outside the total)',
    'E (outside the total)',
  ])
  const children = Array.from(grid.children) as HTMLElement[]
  expect(children.indexOf(grid.querySelector('.total') as HTMLElement)).toBeLessThan(children.indexOf(separateRows[0]))
  expect(Array.from(separateRows, (row) => row.querySelector('.value')?.textContent)).toEqual(['−2.00', '0.50'])
  const fills = Array.from(grid.querySelectorAll('.bar-separate-row .fill')) as HTMLElement[]
  expect(fills).toHaveLength(2)
  expect(fills[0]).toHaveClass('credit-mark')
  expect(fills[0]).toHaveClass('separate-mark')
  expect(fills[0]).toHaveStyle({ left: '0%', width: '50%' })
  expect(fills[1]).toHaveClass('separate-mark')
  expect(fills[1]).not.toHaveClass('credit-mark')
  expect(fills[1]).toHaveStyle({ left: '50%', width: '25%' })
  expect(grid.querySelectorAll('.zero-line')).toHaveLength(4)
})

it('draws the stages separate with a dashed outline in both style sheets, narrow and wide', () => {
  const pageCss = readFileSync(path.resolve(here, '../src/styles/index.css'), 'utf8')
  const reportCss = panelCss('report')
  expect(declarationsOf(pageCss, '.chart-separate')).toMatch(/border:\s*1px dashed/)
  expect(declarationsOf(pageCss, '.chart-separate:not(.chart-credit)')).toMatch(/background-color:/)
  expect(declarationsOf(reportCss, '.bar .fill.separate-mark')).toMatch(/border:\s*1px dashed/)
  expect(declarationsOf(reportCss, '.bar .fill.separate-mark:not(.credit-mark)')).toMatch(
    /background-color:/,
  )
  const pageNarrow = containerOf(pageCss, 'max-width: 479.98px')
  expect(pageNarrow).toContain('.chart-separate-row .chart-label')
  expect(pageNarrow).toContain('--separate-row')
  const panelNarrow = containerOf(reportCss, 'max-width: 479.98px')
  expect(panelNarrow).toContain('.bar-separate-row .label')
  expect(panelNarrow).toContain('--separate-row')
})

it('names each row with its printed figures in the panel chart', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  const chart = table.drawn[0] as BarsChart
  const name = chart.panels.map((panel) => panel.bars.map((bar) => bar.label + ': ' + [bar.printed, bar.share].filter((part) => part !== '').join(', ')).join('; ')).join('; ') + '; ' + answer.value.words.total + ': ' + chart.total
  expect(card.querySelector('[role="img"]')).toHaveAttribute('aria-label', name)
})

it('names every chart form in English and Spanish the same on the page and in the panel', () => {
  const scale = { low: 4, high: 5, zero: null, ticks: [] }
  const bars: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [{
      heading: '',
      scale: { low: -2, high: 2, zero: 0.5, ticks: [{ at: 0.5, printed: '0' }] },
      bars: [
        { key: 'mine', label: 'Mining', start: 0.5, end: 0.75, credit: false, printed: '+1.00', share: '60 %' },
        { key: 'cut', label: 'Credit', start: 0.5, end: 0.25, credit: true, printed: '−0.50', share: '−40 %' },
      ],
      separate: [],
    }],
    total: '0.50',
  }
  const interval: IntervalChart = {
    form: 'interval',
    scale: { low: -4, high: 6, zero: 0.4, ticks: [] },
    rows: [{ key: 'climate', label: 'Climate', low: 0.25, mid: 0.5, high: 0.75, printed: ['4.16', '1.00', '8.00', '400'] }],
    heads: ['Median', 'Low', 'High', 'Draws'],
    unit: 'kg CO2-Eq',
  }
  const step = { key: 'mine', label: 'Mining', start: 0.2, end: 0.4, rises: true, printed: '+0.60', running: '4.60' }
  const difference = {
    scale,
    base: { at: 0.2, printed: '4.00' },
    other: { at: 0.4, printed: '4.60' },
    base_label: 'Base',
    other_label: 'Other',
    steps: [step],
  }
  const steps: StepsChart = { form: 'steps', ...difference }
  const waterfall: WaterfallChart = {
    form: 'waterfall',
    ...difference,
    lines: { Base: ['Base'], Other: ['Other'], Mining: ['Mining'] },
  }
  const points: PointsChart = {
    form: 'points',
    panels: [
      {
        heading: 'Climate change',
        unit: 'kg CO2-Eq',
        scale,
        base_at: 0.2,
        bands: [{
          title: '',
          note: '',
          mark: 'dot',
          points: [
            { key: 'alpha', label: 'Alpha', at: 0.5, base: false, printed: '4.50', change: '+12.5 %' },
            { key: 'base', label: 'Base case', at: 0.2, base: true, printed: '3.80', change: '' },
          ],
        }],
      },
      {
        heading: '',
        unit: 'kg',
        scale,
        base_at: 0.2,
        bands: [{
          title: '',
          note: '',
          mark: 'dot',
          points: [{ key: 'gamma', label: 'Gamma', at: 0.5, base: false, printed: '3.00', change: '−21.1 %' }],
        }],
      },
    ],
  }
  const distribution: DistributionChart = {
    form: 'distribution',
    panels: [{
      heading: 'Climate change',
      scale,
      bins: [[0.4, 0.6, 0.5]],
      counts: [{ at: 0, printed: '0' }, { at: 1, printed: '4' }],
      median: { at: 0.5, printed: '5.25' },
      low: { at: 0.2, printed: '4.20' },
      high: { at: 0.8, printed: '5.90' },
      reported: { at: 0.6, printed: '5.26' },
      note: 'Note.',
    }],
  }
  const charts: ChartData[] = [bars, interval, steps, waterfall, points, distribution]
  const english = structuredClone(REPORT.value.words)
  const spanish: ReportWords = {
    table: 'Tabla',
    figure: 'Figura',
    contents: 'Contenido',
    sources: 'Fuentes',
    version: 'versión',
    draft_version: 'Borrador · versión',
    continued: 'continuación',
    appendix: 'Anexo',
    total: 'Total',
    stage: 'Etapa',
    amount: 'Cantidad',
    share: 'Aporte',
    supplies: 'Suministra',
    base: 'Base',
    case: 'Caso',
    change: 'Cambio',
    central: '95 % central',
    median: 'Mediana',
    reported: 'Informado',
    variation: 'Variación',
    running: 'Acumulado',
  }
  const englishNames = [
    'Mining: +1.00, 60 %; Credit: −0.50, −40 %; Total: 0.50',
    'Climate: Median 4.16 kg CO2-Eq, Low 1.00, High 8.00, Draws 400',
    'Base: 4.00; Mining: Change +0.60, Running total 4.60; Other: 4.60',
    'Base: 4.00; Mining: Change +0.60, Running total 4.60; Other: 4.60',
    'Climate change kg CO2-Eq: Alpha: 4.50, +12.5 %; Base case: 3.80, Base; kg: Gamma: 3.00, −21.1 %',
    'Climate change: Median 5.25; 4.20 – 5.90 · central 95 %; Reported 5.26; Note.',
  ]
  const spanishNames = [
    'Mining: +1.00, 60 %; Credit: −0.50, −40 %; Total: 0.50',
    'Climate: Median 4.16 kg CO2-Eq, Low 1.00, High 8.00, Draws 400',
    'Base: 4.00; Mining: Variación +0.60, Acumulado 4.60; Other: 4.60',
    'Base: 4.00; Mining: Variación +0.60, Acumulado 4.60; Other: 4.60',
    'Climate change kg CO2-Eq: Alpha: 4.50, +12.5 %; Base case: 3.80, Base; kg: Gamma: 3.00, −21.1 %',
    'Climate change: Mediana 5.25; 4.20 – 5.90 · 95 % central; Informado 5.26; Note.',
  ]
  for (const [words, expected] of [[english, englishNames], [spanish, spanishNames]] as [ReportWords, string[]][]) {
    const answer = structuredClone(REPORT)
    answer.value.words = words
    tableBlock(answer, 'processes').drawn = charts
    openReportSections()(answer)
    const card = cardOf('processes')
    const panelNames = Array.from(card.querySelectorAll('[role="img"]'), (image) => image.getAttribute('aria-label'))
    const container = document.createElement('div')
    document.body.append(container)
    const page = render(createElement('div', null, charts.map((chart, at) => createElement(ReportChart, { key: at, chart, words }))), { container })
    const pageNames = Array.from(container.querySelectorAll('[role="img"]'), (image) => image.getAttribute('aria-label'))
    page.unmount()
    container.remove()
    expect(pageNames).toEqual(expected)
    expect(panelNames).toEqual(expected)
  }
})

it('draws a tiny nonzero panel bar with the minimum-width class and none for zero', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const chart = table.drawn[0] as BarsChart
  chart.panels[0].bars = [
    { key: 'tiny', label: 'Tiny', start: 0, end: 0.0001, credit: false, printed: '2.852e-5', share: '' },
    { key: 'zero', label: 'Zero', start: 0, end: 0, credit: false, printed: '0', share: '' },
  ]
  chart.total = '2.852e-5'
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  const fills = card.querySelectorAll('.bar-grid .fill')
  expect(fills).toHaveLength(1)
  expect(fills[0]).toHaveClass('bar-min')
  const labels = card.querySelectorAll('.bar-grid .label')
  expect(labels[0].parentElement?.querySelector('.fill')).not.toBeNull()
  expect(labels[1].parentElement?.querySelector('.fill')).toBeNull()
})

function hostileCharts(PAYLOAD: string): [StepsChart, WaterfallChart, PointsChart, DistributionChart] {
  const scale = { low: 0, high: 1, zero: null, ticks: [{ at: 0, printed: PAYLOAD }, { at: 1, printed: PAYLOAD }] }
  const step = { key: 'x', label: PAYLOAD, start: 0.1, end: 0.5, rises: true, printed: PAYLOAD, running: PAYLOAD }
  const steps: StepsChart = {
    form: 'steps',
    scale,
    base: { at: 0, printed: PAYLOAD },
    other: { at: 1, printed: PAYLOAD },
    base_label: PAYLOAD,
    other_label: PAYLOAD,
    steps: [step],
  }
  const waterfall: WaterfallChart = {
    form: 'waterfall',
    scale,
    base: { at: 0, printed: PAYLOAD },
    other: { at: 1, printed: PAYLOAD },
    base_label: PAYLOAD,
    other_label: PAYLOAD,
    steps: [step],
    lines: { [PAYLOAD]: [PAYLOAD, PAYLOAD] },
  }
  const points: PointsChart = {
    form: 'points',
    panels: [{
      heading: PAYLOAD,
      unit: PAYLOAD,
      scale,
      base_at: 0.1,
      bands: [{ title: PAYLOAD, note: PAYLOAD, mark: 'diamond', points: [{ key: 'x', label: PAYLOAD, at: 0.5, base: false, printed: PAYLOAD, change: PAYLOAD }] }],
    }],
  }
  const distribution: DistributionChart = {
    form: 'distribution',
    panels: [{
      heading: PAYLOAD,
      scale,
      bins: [[0.1, 0.5, 0.4]],
      counts: [{ at: 0, printed: PAYLOAD }, { at: 1, printed: PAYLOAD }],
      median: { at: 0.5, printed: PAYLOAD },
      low: { at: 0.2, printed: PAYLOAD },
      high: { at: 0.8, printed: PAYLOAD },
      reported: { at: 0.6, printed: PAYLOAD },
      note: PAYLOAD,
    }],
  }
  return [steps, waterfall, points, distribution]
}

it('escapes every string a bars chart takes from the answer', () => {
  const PAYLOAD = '"><img src=x onerror=alert(1)>'
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const chart = table.drawn[0] as BarsChart
  const panel = chart.panels[0]
  panel.heading = PAYLOAD
  panel.bars = [{ key: 'x', label: PAYLOAD, start: 0, end: 1, credit: false, printed: PAYLOAD, share: PAYLOAD }]
  chart.total = PAYLOAD
  table.drawn = [chart, ...hostileCharts(PAYLOAD)]
  answer.value.words.total = PAYLOAD
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  expect(card.querySelectorAll('img')).toHaveLength(0)
  expect(card.querySelectorAll('[role="img"]')).toHaveLength(5)
  expect(card.textContent).toContain(PAYLOAD)
  for (const image of Array.from(card.querySelectorAll('[role="img"]'))) expect(image.getAttribute('aria-label')).toContain(PAYLOAD)
  const name = PAYLOAD + ': ' + PAYLOAD + ': ' + PAYLOAD + ', ' + PAYLOAD + '; ' + PAYLOAD + ': ' + PAYLOAD
  expect(card.querySelector('[role="img"]')).toHaveAttribute('aria-label', name)
})

it('escapes every string an interval chart takes from the answer', () => {
  const PAYLOAD = '"><img src=x onerror=alert(1)>'
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const chart: IntervalChart = {
    form: 'interval',
    scale: {
      low: 0,
      high: 1,
      zero: 0,
      ticks: [
        { at: 0, printed: PAYLOAD },
        { at: 1, printed: PAYLOAD },
      ],
    },
    rows: [{ key: 'x', label: PAYLOAD, low: 0.1, mid: 0.5, high: 0.9, printed: [PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD] }],
    heads: [PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD],
    unit: PAYLOAD,
  }
  table.drawn = [chart, ...hostileCharts(PAYLOAD)]
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  expect(card.querySelectorAll('img')).toHaveLength(0)
  expect(card.querySelectorAll('[role="img"]')).toHaveLength(5)
  expect(card.textContent).toContain(PAYLOAD)
  for (const image of Array.from(card.querySelectorAll('[role="img"]'))) expect(image.getAttribute('aria-label')).toContain(PAYLOAD)
  const name = PAYLOAD + ': ' + PAYLOAD + ' ' + PAYLOAD + ' ' + PAYLOAD + ', ' + PAYLOAD + ' ' + PAYLOAD + ', ' + PAYLOAD + ' ' + PAYLOAD + ', ' + PAYLOAD + ' ' + PAYLOAD
  expect(card.querySelector('[role="img"]')).toHaveAttribute('aria-label', name)
})

it('keeps four cells in every panel chart row, centres ticks and places the single band label and line', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const scale = { low: 0, high: 1, zero: null, ticks: [{ at: 0.5, printed: '1' }, { at: 0.99, printed: '2' }] }
  const step = { key: 'x', label: 'Mining', start: 0.1, end: 0.5, rises: true, printed: '+1', running: '2' }
  const steps: StepsChart = {
    form: 'steps', scale, base: { at: 0, printed: '1' }, other: { at: 1, printed: '2' },
    base_label: 'Base', other_label: 'Other', steps: [step],
  }
  const points: PointsChart = {
    form: 'points',
    panels: [{
      heading: '', unit: 'kg', scale, base_at: 0,
      bands: [{ title: '', note: '', mark: 'dot', points: [
        { key: 'base', label: 'Base', at: 0, base: true, printed: '1', change: '' },
        { key: 'unread', label: 'Unread', at: null, base: false, printed: 'not read', change: '' },
      ] }],
    }],
  }
  const distribution: DistributionChart = {
    form: 'distribution',
    panels: [{
      heading: '', scale, bins: [[0.4, 0.6, 0.5]], counts: [{ at: 0, printed: '0' }, { at: 1, printed: '4' }],
      median: { at: 0.5, printed: '1' }, low: { at: 0.4, printed: '0' }, high: { at: 0.6, printed: '2' },
      reported: null, note: 'The note',
    }],
  }
  table.drawn = [steps, points, distribution]
  const render = openReportSections()
  render(answer)
  const card = cardOf('processes')
  const stepsGrid = card.querySelector('.steps-grid') as HTMLElement
  for (const row of Array.from(stepsGrid.children)) expect(row.children).toHaveLength(4)
  const pointsGrid = card.querySelector('.points-grid') as HTMLElement
  for (const row of Array.from(pointsGrid.children)) expect(row.children).toHaveLength(4)
  expect(pointsGrid.querySelector('.label')).toHaveClass('chart-cell')
  const one = card.querySelector('.distribution-band-one') as HTMLElement
  expect(one).toHaveStyle({ left: '50%', transform: 'translateX(-50%)' })
  expect(card.querySelector('.distribution-band-mark')).toBeInTheDocument()
  expect(card.querySelectorAll('.distribution-band-mark .distribution-band-end')).toHaveLength(2)
  const ticks = Array.from(card.querySelectorAll('.distribution-axis .tick-figure')) as HTMLElement[]
  expect(ticks[0]).toHaveStyle({ transform: 'translateX(-50%)' })
  expect(ticks[1]).toHaveStyle({ transform: 'translateX(-99%)' })
})

it('places a distribution bin at its left, width and height from the answer', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const distribution: DistributionChart = {
    form: 'distribution',
    panels: [{
      heading: '', scale: { low: 0, high: 1, zero: null, ticks: [] }, bins: [[0.25, 0.75, 0.4]],
      counts: [{ at: 0, printed: '0' }, { at: 1, printed: '4' }],
      median: { at: 0.5, printed: '1' }, low: { at: 0.4, printed: '0' }, high: { at: 0.6, printed: '2' },
      reported: null, note: 'The note',
    }],
  }
  table.drawn = [distribution]
  openReportSections()(answer)
  const bin = cardOf('processes').querySelector('.distribution-bin') as HTMLElement
  expect(bin).toHaveStyle({ left: '25%', width: '50%', height: '40%' })
})

it('draws the plot cells of steps and points without a field or a height of their own, and tints all four base cells', () => {
  const answer = structuredClone(REPORT)
  installPanelStyle('report')
  const render = openReportSections()
  render(answer)
  const steps = tableBlock(answer, 'stages').drawn[0] as StepsChart
  const stepsGrid = cardOf('stages').querySelector('.steps-grid') as HTMLElement
  const stepsRows = Array.from(stepsGrid.children).slice(1)
  const stepsBase = stepsRows.find((row) => row.querySelector('.label')?.textContent === steps.base_label) as HTMLElement
  expect(Array.from(stepsBase.children)).toHaveLength(4)
  for (const cell of Array.from(stepsBase.children)) expect(cell).toHaveClass('chart-base-cell')
  const stepsBasePlot = stepsBase.children[1] as HTMLElement
  expect(stepsBasePlot).toHaveClass('chart-plot-cell')
  expect(getComputedStyle(stepsBasePlot).backgroundColor).not.toBe('rgba(0, 0, 0, 0)')
  const stepsStep = stepsRows.find((row) => row.querySelector('.label')?.textContent === steps.steps[0].label) as HTMLElement
  const stepsPlot = stepsStep.children[1] as HTMLElement
  expect(stepsPlot).toHaveClass('chart-plot-cell')
  expect(getComputedStyle(stepsPlot).height).toBe('auto')
  expect(getComputedStyle(stepsPlot).backgroundColor).toBe('rgba(0, 0, 0, 0)')
  expect(getComputedStyle(stepsPlot).alignSelf).toBe('stretch')
  expect(Number.parseFloat(getComputedStyle(stepsPlot).minHeight)).toBeGreaterThanOrEqual(20)
  const points = tableBlock(answer, 'cases').drawn[0] as PointsChart
  const allPoints = points.panels[0].bands.flatMap((band) => band.points)
  const pointsGrid = cardOf('cases').querySelector('.points-grid') as HTMLElement
  const pointsRows = Array.from(pointsGrid.children).filter((row) => row.children.length === 4)
  const basePoint = allPoints.find((point) => point.base)
  const otherPoint = allPoints.find((point) => !point.base)
  if (basePoint === undefined || otherPoint === undefined) throw new Error('the fixture holds no base and other point')
  const pointsBase = pointsRows.find((row) => row.querySelector('.label')?.textContent === basePoint.label) as HTMLElement
  expect(Array.from(pointsBase.children)).toHaveLength(4)
  for (const cell of Array.from(pointsBase.children)) expect(cell).toHaveClass('chart-base-cell')
  const pointsBasePlot = pointsBase.children[1] as HTMLElement
  expect(getComputedStyle(pointsBasePlot).backgroundColor).not.toBe('rgba(0, 0, 0, 0)')
  const pointsOther = pointsRows.find((row) => row.querySelector('.label')?.textContent === otherPoint.label) as HTMLElement
  const pointsPlot = pointsOther.children[1] as HTMLElement
  expect(pointsPlot).toHaveClass('chart-plot-cell')
  expect(getComputedStyle(pointsPlot).height).toBe('auto')
  expect(getComputedStyle(pointsPlot).backgroundColor).toBe('rgba(0, 0, 0, 0)')
  expect(getComputedStyle(pointsPlot).alignSelf).toBe('stretch')
})

it('draws a panel point line only where the point prints a change', () => {
  const answer = structuredClone(REPORT)
  const points = tableBlock(answer, 'cases').drawn[0] as PointsChart
  points.panels[0].bands[0].points.push({
    key: 'same',
    label: 'Same',
    at: 0.5,
    base: false,
    printed: '4.00',
    change: '',
  })
  const render = openReportSections()
  render(answer)
  const pointsGrid = cardOf('cases').querySelector('.points-grid') as HTMLElement
  const rows = Array.from(pointsGrid.children).filter((row) => row.children.length === 4)
  const sameRow = rows.find((row) => row.querySelector('.label')?.textContent === 'Same') as HTMLElement
  expect(sameRow.querySelector('.point-line')).toBeNull()
  const compared = rows.find((row) => row.querySelector('.point-line') !== null)
  expect(compared).not.toBeUndefined()
})

it('states the panel fallbacks once in light-dark pairs that read in both modes', () => {
  const css = panelCss('report')
  const root = /:root\s*\{([\s\S]*?)\}/.exec(css)?.[1]
  if (root === undefined) throw new Error('the panel states no root')
  const pairs = new Map(Array.from(root.matchAll(/--([\w-]+)\s*:\s*light-dark\(\s*(#[0-9a-fA-F]{6})\s*,\s*(#[0-9a-fA-F]{6})\s*\)/g), (match) => [match[1], { light: match[2], dark: match[3] }]))
  const ink = pairs.get('panel-ink')
  const muted = pairs.get('panel-muted')
  const teal = pairs.get('panel-teal')
  if (ink === undefined || muted === undefined || teal === undefined) throw new Error('the panel states no ink, muted or teal pair')
  for (const pair of [ink, muted]) {
    expect(contrastOf(pair.light, '#ffffff')).toBeGreaterThanOrEqual(4.5)
    expect(contrastOf(pair.dark, '#121212')).toBeGreaterThanOrEqual(4.5)
  }
  expect(contrastOf(teal.light, '#ffffff')).toBeGreaterThanOrEqual(3)
  expect(contrastOf(teal.dark, '#121212')).toBeGreaterThanOrEqual(3)
  for (const literal of ['#4b5563', '#6b7280', '#2f7f77']) expect(css.split(literal).length - 1).toBe(1)
})

it('breaks long unbroken text at 360 px in the report panel', () => {
  const css = panelCss('report')
  for (const selector of [
    '.lead code',
    '.chip',
    '#sources .alias',
    '#sources .hash',
    '#tabs button',
    '#front .contents button',
    '.card button, #offer button',
    '#offer p',
    '.description',
    '.caption',
    '.footnote',
    '.notes',
    '.opening h2',
    '.listed-label',
    '.facts > *',
    '.credit',
    '.counts',
    '.stages .stage-label',
    '.prose',
    '.warnings',
  ]) {
    expect(declarationsOf(css, selector)).toContain('overflow-wrap: anywhere')
  }
})

it('holds the report status colours at 4.5:1 on the host light and dark backgrounds', () => {
  const css = panelCss('report')
  const root = /:root\s*\{([\s\S]*?)\}/.exec(css)?.[1]
  if (root === undefined) throw new Error('the panel states no root')
  const pairs = new Map(Array.from(root.matchAll(/--([\w-]+)\s*:\s*light-dark\(\s*(#[0-9a-fA-F]{6})\s*,\s*(#[0-9a-fA-F]{6})\s*\)/g), (match) => [match[1], { light: match[2], dark: match[3] }]))
  for (const name of ['panel-pass', 'panel-fail', 'panel-amber']) {
    const pair = pairs.get(name)
    if (pair === undefined) throw new Error('the panel states no ' + name + ' pair')
    expect(contrastOf(pair.light, '#ffffff')).toBeGreaterThanOrEqual(4.5)
    expect(contrastOf(pair.dark, '#30302e')).toBeGreaterThanOrEqual(4.5)
  }
  for (const literal of ['#1f6f43', '#7fd1a0', '#b3261e', '#ff8a80', '#8a6100', '#e3b341']) {
    expect(css.split(literal).length - 1).toBe(1)
  }
  expect(declarationsOf(css, '.chip.pass')).toContain('color: var(--panel-pass)')
  expect(declarationsOf(css, '.chip.pass')).toContain('border-color: var(--panel-pass)')
  expect(declarationsOf(css, '.chip.fail')).toContain('color: var(--panel-fail)')
  expect(declarationsOf(css, '.chip.fail')).toContain('border-color: var(--panel-fail)')
  expect(declarationsOf(css, '#offer .refusal')).toContain('color: var(--panel-fail)')
  expect(declarationsOf(css, '.findings .fail')).toContain('color: var(--panel-fail)')
  expect(declarationsOf(css, '.findings .warn')).toContain('color: var(--panel-amber)')
})

it('draws a waterfall as its steps when a label is wider than its column', () => {
  const answer = structuredClone(REPORT)
  const overflowing = (element: Element) => element.classList.contains('waterfall-label') || element.classList.contains('waterfall-line')
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(function (this: Element) {
    return overflowing(this) ? 100 : 700
  })
  vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockImplementation(function (this: Element) {
    return overflowing(this) ? 120 : 0
  })
  const render = openReportSections()
  render(answer)
  const card = cardOf('difference')
  expect(card.querySelector('.waterfall-wide')).toBeNull()
  expect(card.querySelector('.waterfall-rows .steps-grid')).not.toBeNull()
  const chart = tableBlock(answer, 'difference').drawn[0] as WaterfallChart
  const rows = Array.from(card.querySelectorAll('.waterfall-rows .steps-grid > div')).slice(1)
  expect(rows).toHaveLength(chart.steps.length + 2)
})

it('turns only the waterfall whose figures do not fit to its steps form', () => {
  const answer = structuredClone(REPORT)
  const difference = tableBlock(answer, 'difference')
  const stages = tableBlock(answer, 'stages')
  const chart = structuredClone(difference.drawn[0]) as WaterfallChart
  difference.drawn = [chart]
  stages.drawn = [structuredClone(chart)]
  const box = (left: number, top: number, right: number, bottom: number): DOMRect => ({
    left, top, right, bottom, width: right - left, height: bottom - top, x: left, y: top, toJSON: () => ({}),
  }) as DOMRect
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    if (this.classList.contains('waterfall')) return box(0, 0, 600, 200)
    if (this.classList.contains('waterfall-figure')) {
      const block = this.closest('[data-block]')
      if (block?.getAttribute('data-block') === 'difference') return box(10, 10, 30, 20)
      const figures = Array.from(block?.querySelectorAll('.waterfall-figure') ?? [])
      const left = figures.indexOf(this) * 100
      return box(left, 10, left + 30, 20)
    }
    return box(0, 0, 0, 0)
  })
  openReportSections()(answer)
  const turned = cardOf('difference')
  expect(turned.querySelector('.waterfall')).toHaveClass('waterfall-steps')
  expect(turned.querySelector('.waterfall-wide')).toBeNull()
  const stayed = cardOf('stages')
  expect(stayed.querySelector('.waterfall')).not.toHaveClass('waterfall-steps')
  expect(stayed.querySelector('.waterfall-wide')).not.toBeNull()
})

it('turns a waterfall whose figure leaves the chart to its steps form', () => {
  const answer = structuredClone(REPORT)
  const box = (left: number, top: number, right: number, bottom: number): DOMRect => ({
    left, top, right, bottom, width: right - left, height: bottom - top, x: left, y: top, toJSON: () => ({}),
  }) as DOMRect
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    if (this.classList.contains('waterfall')) return box(0, 0, 600, 200)
    if (this.classList.contains('waterfall-figure')) {
      const figures = Array.from(this.closest('[data-block]')?.querySelectorAll('.waterfall-figure') ?? [])
      const at = figures.indexOf(this)
      if (at === 0) return box(580, 10, 610, 20)
      return box(at * 100, 10, at * 100 + 30, 20)
    }
    return box(0, 0, 0, 0)
  })
  openReportSections()(answer)
  const card = cardOf('difference')
  expect(card.querySelector('.waterfall')).toHaveClass('waterfall-steps')
  expect(card.querySelector('.waterfall-wide')).toBeNull()
})

it('forgets which waterfalls did not fit on a new answer', () => {
  const answer = structuredClone(REPORT)
  let overflow = true
  const overflowing = (element: Element) => element.classList.contains('waterfall-label') || element.classList.contains('waterfall-line')
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(function (this: Element) {
    return overflowing(this) ? 100 : 700
  })
  vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockImplementation(function (this: Element) {
    return overflow && overflowing(this) ? 120 : 0
  })
  const render = openReportSections()
  render(answer)
  expect(cardOf('difference').querySelector('.waterfall')).toHaveClass('waterfall-steps')
  overflow = false
  render(structuredClone(answer))
  const card = cardOf('difference')
  expect(card.querySelector('.waterfall')).not.toHaveClass('waterfall-steps')
  expect(card.querySelector('.waterfall-wide')).not.toBeNull()
})

it('keeps the narrow total in the second column and the zero piece inside its cell in both style sheets', () => {
  const pageCss = readFileSync(path.resolve(here, '../src/styles/index.css'), 'utf8')
  const reportCss = panelCss('report')
  for (const [css, total, zero] of [
    [pageCss, '.chart-bars-grid .chart-total-value', '.chart-bars-grid .chart-zero-line'],
    [reportCss, '.bar-grid .total-value', '.bar-grid .zero-line'],
  ] as [string, string, string][]) {
    const narrow = containerOf(css, 'max-width: 479.98px')
    expect(declarationsOf(narrow, total)).toMatch(/grid-column:\s*2/)
    const piece = declarationsOf(narrow, zero)
    expect(piece).toMatch(/top:\s*0/)
    expect(piece).toMatch(/bottom:\s*0/)
  }
})

it('stretches the wide plot cell and lets the zero piece reach past it in both style sheets', () => {
  const pageCss = readFileSync(path.resolve(here, '../src/styles/index.css'), 'utf8')
  const reportCss = panelCss('report')
  for (const [css, cell, zero] of [
    [pageCss, '.chart-bars-grid .chart-plot', '.chart-zero-line'],
    [reportCss, '.bar-grid .bar', '.zero-line'],
  ] as [string, string, string][]) {
    const cellRule = declarationsOf(css, cell)
    expect(cellRule).toMatch(/align-self:\s*stretch/)
    expect(cellRule).toMatch(/position:\s*relative/)
    const piece = declarationsOf(css, zero)
    expect(piece).toMatch(/top:\s*-2px/)
    expect(piece).toMatch(/bottom:\s*-2px/)
  }
})

it('escapes a report title, chart strings and a source name holding an image tag and both quotes', () => {
  const PAYLOAD = `"'><img src=x onerror=alert(1)>`
  const answer = structuredClone(REPORT)
  answer.value.document.title = PAYLOAD
  answer.value.sources = answer.value.sources.map((source, at) => (at === 0 ? { ...source, alias: PAYLOAD, label: PAYLOAD, reason: PAYLOAD, current: false } : source))
  const table = tableBlock(answer, 'processes')
  const chart = table.drawn[0] as BarsChart
  const panel = chart.panels[0]
  panel.heading = PAYLOAD
  panel.bars = [{ key: 'x', label: PAYLOAD, start: 0, end: 1, credit: false, printed: PAYLOAD, share: PAYLOAD }]
  chart.total = PAYLOAD
  table.drawn = [chart, ...hostileCharts(PAYLOAD)]
  answer.value.words.total = PAYLOAD
  const render = openReportSections()
  render(answer)
  expect(document.querySelectorAll('img')).toHaveLength(0)
  expect(document.getElementById('title')?.textContent).toBe(PAYLOAD)
  const sources = document.getElementById('sources') as HTMLElement
  expect(sources.querySelector('.alias')?.textContent).toBe(PAYLOAD)
  expect(sources.querySelector('.label')?.textContent).toBe(PAYLOAD)
  expect(sources.querySelector('[data-rebase]')?.getAttribute('data-rebase')).toBe(PAYLOAD)
  const card = cardOf('processes')
  expect(card.querySelectorAll('img')).toHaveLength(0)
  for (const image of Array.from(card.querySelectorAll('[role="img"]'))) expect(image.getAttribute('aria-label')).toContain(PAYLOAD)
})


it('computes no place by the size of a cell in the report panel', () => {
  const source = panelDocument('report')
  expect(source).not.toContain('Math.abs')
  expect(source).not.toContain('Math.max')
  expect(source).not.toContain('function magnitude')
  expect(source).not.toContain('function columnAt')
})

it('draws a cited figure with its derivation as its title', () => {
  const answer = structuredClone(REPORT)
  const prose = proseBlock(answer, 'read')
  if (prose.runs === null) throw new Error('the fixture cites a figure that does not resolve')
  const figures = prose.runs.filter((run) => run.kind === 'figure')
  expect(figures).not.toHaveLength(0)
  const render = openReportSections()
  render(answer)
  const card = cardOf('read')
  expect(Array.from(card.querySelectorAll('.figure'), (held) => held.textContent)).toEqual(
    figures.map((figure) => (figure.kind === 'figure' ? figure.text : '')),
  )
  expect(Array.from(card.querySelectorAll('.figure'), (held) => held.getAttribute('title'))).toEqual(
    figures.map((figure) => (figure.kind === 'figure' ? figure.derivation : '')),
  )
  expect(card.querySelector('.prose')?.textContent).toBe(prose.runs.map((run) => run.text).join(''))
})

it('draws the open points of a prose that cites no figure', () => {
  const answer = structuredClone(REPORT)
  const prose = proseBlock(answer, 'read')
  prose.runs = null
  prose.check.open_points = ['the total of Climate change is not computed', 'no case is pinned']
  const render = openReportSections()
  render(answer)
  const card = cardOf('read')
  expect(texts('[data-block="read"] .open li')).toEqual(prose.check.open_points)
  expect(card.querySelector('.prose')).toBeNull()
})

it('draws the reader line alone for a prompt and the prompt nowhere', () => {
  const answer = structuredClone(REPORT)
  const item = answerItemIn(answer, 'read')
  item.gap = 'This text is not written yet.'
  const prose = proseBlock(answer, 'read')
  prose.runs = null
  prose.check.causes = ['prompt_unanswered']
  prose.check.missing = ['the text is still to be written: Write about the mix.']
  prose.check.open_points = ['the text is still to be written: Write about the mix.']
  const render = openReportSections()
  render(answer)
  const card = cardOf('read')
  expect(card.querySelector('.gap')?.textContent).toBe('This text is not written yet.')
  expect(card.querySelector('details')).toBeNull()
  expect(card.textContent).not.toContain('Write about the mix.')
})

it('draws the reason of a block that answers nothing, and no table', () => {
  const answer = structuredClone(REPORT)
  const item = answerItemIn(answer, 'scores')
  item.chart = null
  item.table = false
  const table = tableBlock(answer, 'scores')
  table.reason = 'the source holds no figure for ' + table.method_id
  const render = openReportSections()
  render(answer)
  const card = cardOf('scores')
  expect(card.querySelector('.note')?.textContent).toBe('the source holds no figure for ' + table.method_id)
  expect(card.querySelectorAll('table')).toHaveLength(0)
  expect(texts('#view .caption')).toContain('Table 1.2 Scores of each source')
})

it('says the report holds no section, or the section no block, and draws neither a tab nor a card', () => {
  const empty = structuredClone(REPORT)
  empty.value.sections = []
  const render = openReportSections()
  render(empty)
  expect(count('#tabs button')).toBe(0)
  expect(count('#view .card')).toBe(0)
  expect(texts('#view .note')).toEqual(['this report holds no section'])

  const bare = structuredClone(REPORT)
  bare.value.sections[0].items = []
  const reopened = openReportSections()
  reopened(bare)
  expect(texts('#tabs button')).toEqual([bare.value.sections[0].number + ' ' + bare.value.sections[0].title])
  expect(count('#view .card')).toBe(0)
  expect(texts('#view .note')).toEqual(['this section holds no block'])
})

it('lists each source by its label with its alias, its short hash and its state, and rebases a stale one', async () => {
  const answer = structuredClone(REPORT)
  const source = answer.value.sources[0]
  source.current = false
  source.state = 'version_missing'
  source.reason = 'its process draws nothing'
  const sent = answering({
    rebase_report_sources: answerOf({ value: answer.value.document, logged: { seq: 8 }, view_url: null }),
    get_report: answerOf(answer),
  })
  const render = openReportSections()
  render(answer)
  expect(texts('#sources .alias')).toEqual(answer.value.sources.map((one) => one.alias))
  expect(texts('#sources .label')).toEqual(answer.value.sources.map((one) => one.label))
  expect(texts('#sources .hash')).toEqual(answer.value.sources.map((one) => one.short_hash))
  expect(texts('#sources .state')).toEqual(answer.value.sources.map((one) => one.state))
  expect(texts('#sources li')[0]).toContain('its process draws nothing')
  fireEvent.click(document.querySelector('#sources [data-rebase]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(2))
  expect(calls(sent)[0]).toEqual({
    name: 'rebase_report_sources',
    arguments: { report_id: answer.value.document.id, alias: source.alias },
  })
  expect(calls(sent)[1]).toEqual({ name: 'get_report', arguments: { report_id: answer.value.document.id } })
})

it('removes a block at once and offers Undo, which restores the version before the remove', async () => {
  const caption = answerItem('processes').caption
  const after = structuredClone(REPORT)
  after.value.sections[0].items = after.value.sections[0].items.filter((item) => item.id !== 'processes')
  const sent = answering({
    delete_report_block: answerOf({
      value: { group_id: 'findings', block: {}, check: null },
      logged: { seq: 7, timestamp: '2026-12-14T15:39:56.998375Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'removed block processes' },
      view_url: null,
    }),
    get_report: inTurn([answerOf(after), answerOf(REPORT)]),
    restore_report: answerOf({ value: REPORT.value.document, logged: { seq: 8 }, view_url: null }),
  })
  const render = openReportSections()
  render(REPORT)
  fireEvent.click(cardOf('processes').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(2))
  expect(calls(sent)[0]).toEqual({
    name: 'delete_report_block',
    arguments: { report_id: REPORT.value.document.id, block_id: 'processes' },
  })
  expect(calls(sent)[1]).toEqual({ name: 'get_report', arguments: { report_id: REPORT.value.document.id } })
  expect(texts('#offer .removed')).toEqual(['Removed ' + caption + ' \u00b7 Undo \u2715'])
  expect(document.querySelector('[data-block="processes"]')).toBeNull()
  fireEvent.click(document.querySelector('[data-undo]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(4))
  expect(calls(sent)[2]).toEqual({
    name: 'restore_report',
    arguments: { report_id: REPORT.value.document.id, seq: 6, base: 7 },
  })
  expect(calls(sent)[3]).toEqual({ name: 'get_report', arguments: { report_id: REPORT.value.document.id } })
  expect(texts('#offer .removed')).toEqual([])
  expect(document.querySelector('[data-block="processes"]')).not.toBeNull()
})

it('says the remove landed and offers no Undo when the answer carries no logged entry', async () => {
  const answer = structuredClone(REPORT)
  answer.value.sections[0].items = answer.value.sections[0].items.filter((item) => item.id !== 'processes')
  const sent = answering({
    delete_report_block: answerOf({ value: { group_id: 'findings', block: {}, check: null }, logged: null, view_url: null }),
    get_report: answerOf(answer),
  })
  const render = openReportSections()
  render(REPORT)
  fireEvent.click(cardOf('processes').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(2))
  expect(texts('#offer .landed')).toEqual(['Removed ' + answerItem('processes').caption])
  expect(count('[data-undo]')).toBe(0)
})

it('withdraws the Undo when the person moves a block, when they rebase a source and when they close it', async () => {
  const caption = answerItem('processes').caption
  const moved = structuredClone(REPORT)
  moved.value.sections = [
    ...moved.value.sections,
    { id: 'cases', number: '2', appendix: false, title: 'Cases', description: '', items: [] },
  ]
  moved.value.sections[0].items = moved.value.sections[0].items.filter((item) => item.id !== 'processes')
  const stale = structuredClone(REPORT)
  stale.value.sources[0].current = false
  const sent = answering({
    delete_report_block: answerOf({
      value: { group_id: 'findings', block: {}, check: null },
      logged: { seq: 7, timestamp: '2026-12-14T15:39:56.998375Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'removed block processes' },
      view_url: null,
    }),
    get_report: inTurn([answerOf(moved), answerOf(stale), answerOf(stale), answerOf(moved)]),
    move_report_block: answerOf({ value: { group_id: 'cases', block: {}, check: null }, logged: { seq: 8 }, view_url: null }),
    rebase_report_sources: answerOf({ value: REPORT.value.document, logged: { seq: 9 }, view_url: null }),
  })
  const render = openReportSections()
  render(REPORT)
  fireEvent.click(cardOf('processes').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(texts('#offer .removed')).toEqual(['Removed ' + caption + ' \u00b7 Undo \u2715']))
  expect(texts('[data-move="read"]')).toEqual(['Move to Overview', 'Move to 2 Cases'])
  fireEvent.click(document.querySelector('[data-move="read"][data-into="cases"]') as HTMLButtonElement)
  await waitFor(() => expect(texts('#offer .removed')).toEqual([]))
  expect(calls(sent).map((one) => one.name)).toEqual([
    'delete_report_block',
    'get_report',
    'move_report_block',
    'get_report',
  ])
  expect(calls(sent)[2]).toEqual({
    name: 'move_report_block',
    arguments: { report_id: REPORT.value.document.id, block_id: 'read', group_id: 'cases' },
  })
  await waitFor(() => expect(document.querySelector('#sources [data-rebase]')).not.toBeNull())
  fireEvent.click(document.querySelector('#sources [data-rebase]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(6))
  expect(calls(sent)[4]).toEqual({
    name: 'rebase_report_sources',
    arguments: { report_id: REPORT.value.document.id, alias: 'widget' },
  })
  expect(texts('#offer .removed')).toEqual([])
  fireEvent.click(cardOf('read').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(texts('#offer .removed')).toEqual(['Removed ' + answerItem('read').caption + ' \u00b7 Undo \u2715']))
  fireEvent.click(document.querySelector('[data-tab="cases"]') as HTMLButtonElement)
  expect(texts('#offer .removed')).toEqual(['Removed ' + answerItem('read').caption + ' \u00b7 Undo \u2715'])
  expect(texts('#tabs button.open')).toEqual(['2 Cases'])
  fireEvent.click(document.querySelector('[data-dismiss]') as HTMLButtonElement)
  expect(texts('#offer .removed')).toEqual([])
})

it('says an Undo the server refuses and offers History, restoring nothing', async () => {
  for (const [message, refusal] of [['the report moved on', REFUSED], ['the host refused the call', HOST_REFUSED]] as const) {
    const answer = structuredClone(REPORT)
    const history = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '/history?token=abc'
    answer.history_url = history
    const sent = answering({
      delete_report_block: answerOf({
        value: { group_id: 'findings', block: {}, check: null },
        logged: { seq: 7, timestamp: '2026-12-14T15:39:56.998375Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'removed block scores' },
        view_url: null,
      }),
      get_report: answerOf(answer),
      restore_report: refusal,
    })
    const render = openReportSections()
    render(answer)
    fireEvent.click(cardOf('scores').querySelector('[data-remove]') as HTMLButtonElement)
    await waitFor(() => expect(document.querySelector('[data-undo]')).not.toBeNull())
    const card = cardOf('scores')
    fireEvent.click(document.querySelector('[data-undo]') as HTMLButtonElement)
    await waitFor(() => expect(calls(sent)).toHaveLength(3))
    expect(calls(sent)[2]).toEqual({
      name: 'restore_report',
      arguments: { report_id: answer.value.document.id, seq: 6, base: 7 },
    })
    expect(texts('#offer .refusal')).toEqual([message])
    expect(cardOf('scores')).toBe(card)
    const button = document.querySelector('#offer [data-history]') as HTMLButtonElement | null
    expect(button).not.toBeNull()
    fireEvent.click(button as HTMLButtonElement)
    expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
      { url: history },
    ])
  }
})

it('says a refused move in the status line, frees the button and redraws nothing', async () => {
  for (const [message, refusal] of [['the report moved on', REFUSED], ['the host refused the call', HOST_REFUSED]] as const) {
    const answer = structuredClone(REPORT)
    answer.value.sections.push({ id: 'cases', number: '2', appendix: false, title: 'Cases', description: '', items: [] })
    const sent = answering({ move_report_block: refusal })
    const render = openReportSections()
    render(answer)
    const card = cardOf('read')
    const button = card.querySelector('[data-move="read"][data-into="cases"]') as HTMLButtonElement
    fireEvent.click(button)
    await waitFor(() => expect(texts('#status')).toEqual([message]))
    expect(button.disabled).toBe(false)
    expect(calls(sent).map((one) => one.name)).toEqual(['move_report_block'])
    expect(cardOf('read')).toBe(card)
  }
})

it('says a refused rebase in the status line, frees the button and redraws nothing', async () => {
  for (const [message, refusal] of [['the report moved on', REFUSED], ['the host refused the call', HOST_REFUSED]] as const) {
    const answer = structuredClone(REPORT)
    answer.value.sources[0].current = false
    const sent = answering({ rebase_report_sources: refusal })
    const render = openReportSections()
    render(answer)
    const card = cardOf('read')
    const button = document.querySelector('#sources [data-rebase]') as HTMLButtonElement
    fireEvent.click(button)
    await waitFor(() => expect(texts('#status')).toEqual([message]))
    expect(button.disabled).toBe(false)
    expect(calls(sent).map((one) => one.name)).toEqual(['rebase_report_sources'])
    expect(cardOf('read')).toBe(card)
  }
})

it('says a refused remove in the status line, frees the button and redraws nothing', async () => {
  for (const [message, refusal] of [['the report moved on', REFUSED], ['the host refused the call', HOST_REFUSED]] as const) {
    const sent = answering({ delete_report_block: refusal })
    const render = openReportSections()
    render(REPORT)
    const card = cardOf('processes')
    const button = card.querySelector('[data-remove]') as HTMLButtonElement
    fireEvent.click(button)
    await waitFor(() => expect(texts('#status')).toEqual([message]))
    expect(button.disabled).toBe(false)
    expect(calls(sent).map((one) => one.name)).toEqual(['delete_report_block'])
    expect(cardOf('processes')).toBe(card)
  }
})

it('clears the offer and opens another report on the front when a second report is handed', async () => {
  const answer = structuredClone(REPORT)
  const sent = answering({
    delete_report_block: answerOf({
      value: { group_id: 'findings', block: {}, check: null },
      logged: { seq: 7 },
      view_url: null,
    }),
    get_report: answerOf(answer),
  })
  const render = openPanel('report')
  render(answer)
  const sections = Array.from(document.querySelectorAll('#actions button')).find((button) => button.textContent === 'Sections') as HTMLButtonElement
  fireEvent.click(sections)
  fireEvent.click(cardOf('processes').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(document.querySelector('[data-undo]')).not.toBeNull())
  expect(texts('#offer .removed')).not.toEqual([])
  render(structuredClone(REPORT))
  expect(texts('#offer')).toEqual([''])
  expect(count('#tabs button')).toBe(1)
  const other = structuredClone(REPORT)
  other.value.document.id = 'another-report'
  render(other)
  expect(texts('#offer')).toEqual([''])
  expect(count('#front .contents button')).toBeGreaterThan(0)
  expect(count('#tabs button')).toBe(0)
  expect(calls(sent).map((one) => one.name)).toEqual(['delete_report_block', 'get_report'])
})

it('clears a refusal and opens another report on the front when a second report is handed', async () => {
  const answer = structuredClone(REPORT)
  answer.history_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '/history?token=abc'
  answering({
    delete_report_block: answerOf({
      value: { group_id: 'findings', block: {}, check: null },
      logged: { seq: 7 },
      view_url: null,
    }),
    get_report: answerOf(answer),
    restore_report: REFUSED,
  })
  const render = openPanel('report')
  render(answer)
  const sections = Array.from(document.querySelectorAll('#actions button')).find((button) => button.textContent === 'Sections') as HTMLButtonElement
  fireEvent.click(sections)
  fireEvent.click(cardOf('scores').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(document.querySelector('[data-undo]')).not.toBeNull())
  fireEvent.click(document.querySelector('[data-undo]') as HTMLButtonElement)
  await waitFor(() => expect(texts('#offer .refusal')).toEqual(['the report moved on']))
  const other = structuredClone(REPORT)
  other.value.document.id = 'another-report'
  render(other)
  expect(texts('#offer')).toEqual([''])
  expect(count('#front .contents button')).toBeGreaterThan(0)
  expect(count('#tabs button')).toBe(0)
})

it('opens the page, the PDF and the history through ui/open-link, and draws none of them unnamed', () => {
  const answer = structuredClone(REPORT)
  const id = answer.value.document.id
  answer.view_url = 'http://127.0.0.1:1/reports/' + id + '?token=abc'
  answer.history_url = 'http://127.0.0.1:1/reports/' + id + '/history?token=abc'
  answer.pdf_url = 'http://127.0.0.1:1/api/reports/' + id + '/export?format=pdf&token=abc'
  const sent = answering({})
  const render = openReportSections()
  render(answer)
  expect(texts('#footer button')).toEqual(['Open in browser', 'PDF', 'History'])
  Array.from(document.querySelectorAll('#footer button')).forEach((button) => fireEvent.click(button))
  expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
    { url: answer.view_url },
    { url: answer.pdf_url },
    { url: answer.history_url },
  ])

  const unlinked = openReportSections()
  unlinked(REPORT)
  expect(count('#footer button')).toBe(0)
})

it('keeps the place at the report foot after a write that reads the report again', async () => {
  const answer = structuredClone(REPORT)
  const sent = answering({
    delete_report_block: answerOf({ logged: { seq: 7 } }),
    get_report: answerOf(answer),
  })
  const render = openReportSections()
  render(answer, panelReport._meta['ecosemantic/panel'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  expect(texts('#footer button')).toEqual([])
  fireEvent.click(cardOf('scores').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent).filter((one) => one.name === 'get_report')).toHaveLength(1))
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('opens the page from the image block button', () => {
  const answer = structuredClone(REPORT)
  answer.view_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '?token=abc'
  const sent = answering({})
  const render = openReportSections()
  render(answer)
  const button = document.querySelector('.image [data-open="view"]') as HTMLButtonElement | null
  expect(button).not.toBeNull()
  fireEvent.click(button as HTMLButtonElement)
  expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
    { url: answer.view_url },
  ])
})

it('prints markup in a title, a caption, a label and a prose run as itself', () => {
  const answer = structuredClone(REPORT)
  answer.value.document.title = 'Widget <b>bold</b> & "quoted"'
  answerItemIn(answer, 'read').caption = 'the <score> & "it"'
  const prose = proseBlock(answer, 'read')
  prose.check.rendered = 'the <value> & "it" is 97.6%'
  prose.runs = [{ kind: 'text', text: 'the <value> & "it" is 97.6%' }]
  const table = tableBlock(answer, 'scores')
  table.rows[0].label = '<steel> & "co"'
  const render = openReportSections()
  render(answer)
  expect(texts('#title')).toEqual(['Widget <b>bold</b> & "quoted"'])
  expect(texts('#view .caption')[0]).toBe('the <score> & "it"')
  const drawn = document.querySelector('[data-block="read"] .prose')
  expect(drawn?.textContent).toBe('the <value> & "it" is 97.6%')
  expect(drawn?.children).toHaveLength(0)
  expect(texts('[data-block="scores"] tbody th')).toEqual(['<steel> & "co"'])
})

it('disables the button it writes with and says it is working until the answer lands', async () => {
  const sent = answering({})
  const render = openReportSections()
  render(REPORT)
  const answered = structuredClone(REPORT)
  const button = cardOf('processes').querySelector('[data-remove]') as HTMLButtonElement
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  expect(texts('#status')).toEqual(['Working\u2026'])
  const call = sent.filter((one) => one.method === 'tools/call')[0]
  expect(call.params).toEqual({
    name: 'delete_report_block',
    arguments: { report_id: REPORT.value.document.id, block_id: 'processes' },
  })
  window.dispatchEvent(new MessageEvent('message', {
    data: { jsonrpc: '2.0', id: call.id, result: { structuredContent: { value: { group_id: 'findings', block: {}, check: null }, logged: null, view_url: null } } },
  }))
  await waitFor(() => expect(texts('#status')).toEqual(['']))
  expect(button.disabled).toBe(false)
  const reread = sent.filter((one) => one.method === 'tools/call')[1]
  window.dispatchEvent(new MessageEvent('message', { data: { jsonrpc: '2.0', id: reread.id, result: { structuredContent: answered } } }))
  await waitFor(() => expect(document.querySelector('[data-block="processes"]')).not.toBeNull())
})

it('lists the moved lines a narrative carries as the answer prints them', () => {
  const answer = structuredClone(REPORT)
  const prose = proseBlock(answer, 'read')
  expect(prose.moved).toEqual([])
  prose.check.staleness = 'rewrite'
  prose.moved = [
    'score:widget:m_bff077f3bd 2.5 kg CO2-eq \u2192 4.16 kg CO2-Eq',
    'widget 5e7cbc\u20267630 \u2192 cccccccccddd',
  ]
  const render = openReportSections()
  render(answer)
  expect(texts('#view .moved li')).toEqual(prose.moved)
})


type Initialize = {
  jsonrpc: string
  method: string
  params: {
    appInfo: { name: string; version: string }
    appCapabilities: { availableDisplayModes: string[] }
    protocolVersion: string
  }
}

it('opens the handshake a host validates, naming the app, its capabilities and the protocol version', () => {
  const posted = vi.spyOn(window.parent, 'postMessage').mockImplementation(() => undefined)
  openPanel('impact')
  expect(posted).toHaveBeenCalledTimes(1)
  const handshake = posted.mock.calls[0][0] as Initialize
  expect(handshake.jsonrpc).toBe('2.0')
  expect(handshake.method).toBe('ui/initialize')
  expect(handshake.params.protocolVersion).toBe('2026-01-26')
  expect(handshake.params.appCapabilities).toEqual({ availableDisplayModes: ['inline', 'fullscreen'] })
  expect(handshake.params.appInfo).toEqual({ name: 'ecosemantic', version: VERSION })
  posted.mockRestore()
})

it('reports the size of the panel whenever the document it observes is redrawn', () => {
  const render = openPanel('report')
  const redrawn = observers[observers.length - 1]
  const posted = vi.spyOn(window.parent, 'postMessage').mockImplementation(() => undefined)
  render(REPORT)
  redrawn([], {} as ResizeObserver)
  expect(posted).toHaveBeenCalledWith(
    {
      jsonrpc: '2.0',
      method: 'ui/notifications/size-changed',
      params: { width: expect.any(Number), height: expect.any(Number) },
    },
    '*',
  )
  posted.mockRestore()
})

const HOST_FONTS =
  '@font-face { font-family: "Host Sans"; src: url("data:font/woff2;base64,AAAA") format("woff2"); }'
const OTHER_FONTS =
  '@font-face { font-family: "Other Sans"; src: url("data:font/woff2;base64,BBBB") format("woff2"); }'

function said(message: Record<string, unknown>): void {
  window.dispatchEvent(new MessageEvent('message', { data: { jsonrpc: '2.0', ...message } }))
}

function handshakeId(sent: Sent[]): number {
  const held = sent.find((one) => one.method === 'ui/initialize')
  if (held === undefined || held.id === undefined) throw new Error('the panel sent no handshake')
  return held.id
}

function hostContextReplied(sent: Sent[], context: Record<string, unknown>): void {
  said({ id: handshakeId(sent), result: { hostContext: context } })
}

function fullscreenButton(): HTMLButtonElement {
  const button = document.getElementById('fullscreen')
  if (button === null) throw new Error('the panel drew no fullscreen button')
  return button as HTMLButtonElement
}

function displayRequests(sent: Sent[]): Sent[] {
  return sent.filter((one) => one.method === 'ui/request-display-mode')
}

/** Resolves once the messages already dispatched have been answered. */
function flushed(): Promise<void> {
  return new Promise<void>((resolve) => { setTimeout(() => resolve(), 0) })
}

it('takes the host theme, its variables and its font rules, and follows a change to them', () => {
  const sent = answering({})
  openPanel('report')
  hostContextReplied(sent, {
    theme: 'dark',
    styles: {
      variables: { '--color-background-primary': '#101014', '--color-text-primary': '#f2f2f2' },
      css: { fonts: HOST_FONTS },
    },
    availableDisplayModes: ['inline', 'fullscreen'],
  })
  const root = document.documentElement
  expect(root.getAttribute('data-theme')).toBe('dark')
  expect(root.style.colorScheme).toBe('dark')
  expect(root.style.getPropertyValue('--color-background-primary')).toBe('#101014')
  expect(root.style.getPropertyValue('--color-text-primary')).toBe('#f2f2f2')
  expect(document.querySelectorAll('#host-fonts')).toHaveLength(1)
  expect(document.getElementById('host-fonts')?.textContent).toBe(HOST_FONTS)

  said({
    method: 'ui/notifications/host-context-changed',
    params: {
      theme: 'light',
      styles: { variables: { '--color-background-primary': '#ffffff' }, css: { fonts: OTHER_FONTS } },
    },
  })
  expect(root.getAttribute('data-theme')).toBe('light')
  expect(root.style.colorScheme).toBe('light')
  expect(root.style.getPropertyValue('--color-background-primary')).toBe('#ffffff')
  expect(root.style.getPropertyValue('--color-text-primary')).toBe('#f2f2f2')
  expect(document.querySelectorAll('#host-fonts')).toHaveLength(1)
  expect(document.getElementById('host-fonts')?.textContent).toBe(OTHER_FONTS)
})

it('draws in its own colours and offers no fullscreen where the host sends no context', () => {
  const sent = answering({})
  openPanel('report')
  said({ id: handshakeId(sent), result: {} })
  expect(document.documentElement.getAttribute('data-theme')).toBeNull()
  expect(document.documentElement.getAttribute('style')).toBeNull()
  expect(document.getElementById('host-fonts')).toBeNull()
  expect(fullscreenButton().hidden).toBe(true)
})

it('asks the host for fullscreen, and leaves the button as it was where the host answers inline', async () => {
  const sent = answering({})
  openPanel('report')
  hostContextReplied(sent, { availableDisplayModes: ['inline', 'fullscreen'] })
  const button = fullscreenButton()
  expect(button.hidden).toBe(false)
  fireEvent.click(button)
  expect(displayRequests(sent).map((one) => one.params)).toEqual([{ mode: 'fullscreen' }])
  said({ id: displayRequests(sent)[0].id, result: { mode: 'inline' } })
  await flushed()
  expect(button.hidden).toBe(false)
  expect(button.textContent).toBe('Fullscreen')
  expect(displayRequests(sent).map((one) => one.params)).toEqual([{ mode: 'fullscreen' }])
})

it('asks for inline again while the report stands in fullscreen', async () => {
  const sent = answering({})
  openPanel('report')
  hostContextReplied(sent, { availableDisplayModes: ['inline', 'fullscreen'] })
  const button = fullscreenButton()
  fireEvent.click(button)
  said({ id: displayRequests(sent)[0].id, result: { mode: 'fullscreen' } })
  await waitFor(() => expect(button.textContent).toBe('Exit fullscreen'))
  fireEvent.click(button)
  expect(displayRequests(sent).map((one) => one.params)).toEqual([
    { mode: 'fullscreen' },
    { mode: 'inline' },
  ])
  said({ id: displayRequests(sent)[1].id, result: { mode: 'inline' } })
  await waitFor(() => expect(button.textContent).toBe('Fullscreen'))
  expect(button.hidden).toBe(false)
})

it('keeps the fullscreen button on a change that names no display mode', () => {
  const sent = answering({})
  openPanel('report')
  hostContextReplied(sent, { theme: 'light', availableDisplayModes: ['inline', 'fullscreen'] })
  expect(fullscreenButton().hidden).toBe(false)
  said({ method: 'ui/notifications/host-context-changed', params: { theme: 'dark' } })
  expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
  expect(fullscreenButton().hidden).toBe(false)
})

it('offers no fullscreen where the host names no fullscreen among its display modes', () => {
  const sent = answering({})
  openPanel('report')
  hostContextReplied(sent, { availableDisplayModes: ['inline'] })
  expect(fullscreenButton().hidden).toBe(true)
})

it('shows a call in progress, then a cancelled one with the reason the host gives', () => {
  openPanel('inventory')
  said({ method: 'ui/notifications/tool-input', params: { arguments: {} } })
  expect(texts('#status')).toEqual(['Working\u2026'])
  expect((document.getElementById('status') as HTMLElement).hidden).toBe(false)
  said({ method: 'ui/notifications/tool-cancelled', params: { reason: 'the person stopped it' } })
  expect(texts('#status')).toEqual(['The call was cancelled: the person stopped it'])
})

it('clears the status line and draws the answer a call lands with', () => {
  openPanel('inventory')
  said({ method: 'ui/notifications/tool-input', params: { arguments: {} } })
  expect(texts('#status')).toEqual(['Working\u2026'])
  said({ method: 'ui/notifications/tool-result', params: panelInventory })
  expect(texts('#status')).toEqual([''])
  expect((document.getElementById('status') as HTMLElement).hidden).toBe(true)
  expect(texts('#title')).toEqual(['widget'])
  expect(texts('#view table.rows th[scope="row"]')).toEqual(['Carbon dioxide, fossilair · widget', 'Methane, fossilair · frame'])
})

it('writes the text of a failed call in the status line and renders nothing', () => {
  openPanel('comparison')
  said({
    method: 'ui/notifications/tool-result',
    params: { isError: true, content: [{ type: 'text', text: 'the answer names no table' }] },
  })
  expect(texts('#status')).toEqual(['the answer names no table'])
  expect(document.getElementById('view')?.innerHTML).toBe('')
})

it('writes the message of a failed first result envelope in the status line and renders nothing', () => {
  openPanel('comparison')
  said({ method: 'ui/notifications/tool-result', params: REFUSED.result })
  expect(texts('#status')).toEqual(['the report moved on'])
  expect(document.getElementById('view')?.innerHTML).toBe('')
})

it('asks about a block by its number and caption, the report and the version it stands at', () => {
  const sent = answering({})
  const render = openReportSections()
  render(REPORT)
  fireEvent.click(cardOf('processes').querySelector('[data-ask]') as HTMLButtonElement)
  fireEvent.click(cardOf('read').querySelector('[data-ask]') as HTMLButtonElement)
  const held = REPORT.value.document
  const tail = 'of the report "' + held.title + '" (' + held.id + ', version ' + REPORT.value.seq + '): '
  expect(sent.filter((one) => one.method === 'ui/message').map((one) => one.params)).toEqual([
    { role: 'user', content: [{ type: 'text', text: 'About Figure 1.5 "Climate change of widget, by process" ' + tail }] },
    { role: 'user', content: [{ type: 'text', text: 'About "What the footprint is made of" ' + tail }] },
  ])
})

type DraftAnswer = NonNullable<ReportAnswer['value']['draft']>

function draftGroups(count: number): DraftAnswer['groups'] {
  const all: DraftAnswer['groups'] = [
    {
      text: 'This text is still to be written.',
      count: '1 part',
      parts: [
        {
          section_id: 'findings',
          block_id: 'read',
          name: '1 Findings — What the footprint is made of',
          reason: 'Write about the mix.',
        },
      ],
    },
    {
      text: 'A check this report runs fails.',
      count: '1 part',
      parts: [
        {
          section_id: 'findings',
          block_id: 'gate',
          name: '1 Findings — gate',
          reason: null,
        },
      ],
    },
    {
      text: 'Another part waits.',
      count: '1 part',
      parts: [
        {
          section_id: 'findings',
          block_id: 'spread',
          name: '1 Findings — The spread of the widget run',
          reason: 'The run did not finish.',
        },
      ],
    },
  ]
  return all.slice(0, count)
}

function unwrittenAnswer(next: DraftAnswer['next'], groups = 1): ReportAnswer {
  const answer = structuredClone(REPORT)
  answer.value.check.passed = false
  answer.value.draft = {
    heading: 'Draft · incomplete',
    lines: [],
    groups: draftGroups(groups),
    next,
  }
  return answer
}

it('draws the front of the recorded report with its opening, its contents and no Remove', () => {
  const render = openPanel('report')
  render(REPORT, panelReport._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['Widget study'])
  expect(Array.from(document.querySelector('#front')!.children).map((child) => child.className)).toEqual([
    'opening',
    'contents',
  ])
  expect(texts('#front .opening h2')).toEqual([REPORT.value.opening!.title])
  expect(Array.from(document.querySelectorAll('#front .opening .card'), (card) => card.getAttribute('data-block'))).toEqual([
    'result',
    'model',
    'photo',
  ])
  expect(count('#front [data-ask], #front [data-move], #front [data-remove]')).toBe(0)
  expect(count('#front .card footer')).toBe(0)
  expect(texts('#front .contents button')).toEqual(['1 Findings'])
  expect(count('#tabs button')).toBe(0)
  expect(texts('#chips .chip')).toEqual([])
  expect(count('#sources li')).toBe(0)
  expect(count('#view .card')).toBe(0)
  expect(texts('#actions .primary')).toEqual(['Sections'])
  expect(count('.primary')).toBe(1)
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
  expect(count('#footer button')).toBe(0)
})

it('draws the front of a report with no opening', () => {
  const answer = structuredClone(REPORT)
  answer.value.opening = null
  const render = openPanel('report')
  render(answer)
  expect(count('#front .opening')).toBe(0)
  expect(Array.from(document.querySelector('#front')!.children).map((child) => child.className)).toEqual([
    'contents',
  ])
  expect(texts('#front .contents button')).toEqual(['1 Findings'])
})

it('draws every notice group closed for each next step and sends the write message verbatim', () => {
  const primaries: Record<DraftAnswer['next'], string> = {
    sources: 'Review sources',
    write: 'Write what is missing',
    review: 'See what is missing',
  }
  for (const next of ['sources', 'write', 'review'] as const) {
    for (const countGroups of [1, 3]) {
      const answer = unwrittenAnswer(next, countGroups)
      const groups = answer.value.draft!.groups
      const sent = answering({})
      const render = openPanel('report')
      render(answer)
      expect(texts('#front .warnings .heading')).toEqual([answer.value.draft!.heading])
      const details = Array.from(document.querySelectorAll('#front .warnings details')) as HTMLDetailsElement[]
      expect(details).toHaveLength(countGroups)
      expect(details.map((detail) => detail.open)).toEqual(groups.map(() => false))
      expect(details.map((detail) => detail.querySelector('summary')?.textContent)).toEqual(
        groups.map((group) => group.text + ' ' + group.count),
      )
      expect(texts('#front .warnings .part-name')).toEqual(groups.flatMap((group) => group.parts.map((part) => part.name)))
      expect(texts('#front .warnings .part-reason')).toEqual(
        groups.flatMap((group) => group.parts.flatMap((part) => (part.reason === null ? [] : [part.reason]))),
      )
      expect(texts('#actions .primary')).toEqual([primaries[next]])
      expect(count('.primary')).toBe(1)
      if (next === 'write') {
        fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
        expect(sent.filter((one) => one.method === 'ui/message').map((one) => one.params)).toEqual([
          {
            role: 'user',
            content: [
              {
                type: 'text',
                text: 'Write the texts the report Widget study still waits for, one at a time, and show me each before you save it.',
              },
            ],
          },
        ])
      }
    }
  }
})

it('stands the front 8 px under the head and gives empty chips no place', () => {
  const css = panelCss('report')
  expect(declarationsOf(css, '#front')).toContain('margin-top: 8px')
  expect(declarationsOf(css, '#chips:empty')).toContain('display: none')
})

it('gives the opening cards Ask, Move and Remove in Sections and none on the front', () => {
  const render = openPanel('report')
  render(REPORT)
  expect(count('#front .opening [data-ask]')).toBe(0)
  expect(count('#front .opening [data-move]')).toBe(0)
  expect(count('#front .opening [data-remove]')).toBe(0)
  fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
  expect(count('#opening .card')).toBe(3)
  expect(count('#opening [data-ask]')).toBe(3)
  expect(count('#opening [data-move]')).toBe(3)
  expect(count('#opening [data-remove]')).toBe(3)
})

it('empties the eight sections places when it returns to the front', () => {
  const answer = unwrittenAnswer('review', 3)
  answer.value.check.open = [{ alias: 'widget', block_id: null, text: 'Open point.' }]
  const render = openPanel('report')
  render(answer)
  fireEvent.click(document.querySelector('#actions .more button') as HTMLButtonElement)
  expect(count('#tabs button')).toBe(1)
  fireEvent.click(document.getElementById('back') as HTMLButtonElement)
  for (const id of ['chips', 'offer', 'draft', 'open', 'sources', 'opening', 'tabs', 'view']) {
    expect(document.getElementById(id)?.childElementCount).toBe(0)
  }
})

it('opens Sections at the sources with focus on their list for Review sources', () => {
  const scroll = vi.spyOn(Element.prototype, 'scrollIntoView')
  const render = openPanel('report')
  render(unwrittenAnswer('sources'))
  expect(texts('#actions .primary')).toEqual(['Review sources'])
  fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
  const list = document.querySelector('#sources ul') as HTMLElement
  expect(list).not.toBeNull()
  expect(scroll).toHaveBeenCalled()
  expect(document.activeElement).toBe(list)
  expect(count('#front .warnings')).toBe(0)
  expect(count('#tabs button')).toBe(1)
})

it('opens every notice group and focuses the first summary for See what is missing', () => {
  for (const countGroups of [1, 3]) {
    const render = openPanel('report')
    render(unwrittenAnswer('review', countGroups))
    expect(texts('#actions .primary')).toEqual(['See what is missing'])
    const details = Array.from(document.querySelectorAll('#front .warnings details')) as HTMLDetailsElement[]
    expect(details.every((detail) => !detail.open)).toBe(true)
    fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
    expect(details.every((detail) => detail.open)).toBe(true)
    expect(document.activeElement).toBe(details[0].querySelector('summary'))
  }
})

it('opens Sections at the name of a section pressed on the front', () => {
  const answer = structuredClone(REPORT)
  answer.value.sections.push({ id: 'later', number: '2', appendix: false, title: 'Later', description: '', items: [] })
  const render = openPanel('report')
  render(answer)
  expect(texts('#front .contents button')).toEqual(['1 Findings', '2 Later'])
  fireEvent.click(Array.from(document.querySelectorAll('#front .contents button'))[1] as HTMLButtonElement)
  expect(count('#front .contents')).toBe(0)
  expect(texts('#tabs button.open')).toEqual(['2 Later'])
  expect(texts('#view .note')).toEqual(['this section holds no block'])
  expect(document.activeElement).toBe(document.querySelector('#tabs button.open'))
})

it('opens Sections with Back to the front and hides Back in fullscreen', () => {
  const render = openPanel('report')
  render(REPORT, panelReport._meta['ecosemantic/panel'])
  expect((document.getElementById('back') as HTMLButtonElement).hidden).toBe(true)
  fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
  expect(texts('#chips .chip')).toEqual(['passes', '4 of 4 sources current'])
  expect(texts('#tabs button')).toEqual(['1 Findings'])
  expect(count('#front .contents')).toBe(0)
  expect(document.activeElement).toBe(document.querySelector('#tabs button.open'))
  const back = document.getElementById('back') as HTMLButtonElement
  expect(back.hidden).toBe(false)
  expect(back.textContent).toBe('Back')
  fireEvent.click(back)
  expect(count('#front .contents button')).toBe(1)
  expect(count('#tabs button')).toBe(0)
  expect(document.activeElement).toBe(document.querySelector('#actions .primary'))
})

it('returns focus to More after Back where Sections stands under it', () => {
  const answer = structuredClone(REPORT)
  answer.view_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '?token=abc'
  const sent = answering({})
  const render = openPanel('report')
  render(answer)
  expect(texts('#actions .primary')).toEqual(['Open report'])
  expect(texts('#actions .more button')).toContain('Sections')
  const sections = Array.from(document.querySelectorAll('#actions .more button')).find((button) => button.textContent === 'Sections') as HTMLButtonElement
  fireEvent.click(sections)
  expect(document.activeElement).toBe(document.querySelector('#tabs button.open'))
  fireEvent.click(document.getElementById('back') as HTMLButtonElement)
  expect(document.activeElement).toBe(document.querySelector('#actions details.more > summary'))
  expect(texts('#actions details.more > summary')).toEqual(['More'])
  expect(sent.filter((one) => one.method === 'ui/open-link')).toHaveLength(0)
})

it('moves no focus when a panel draws itself by a new result or a change of the host', () => {
  const focus = vi.spyOn(HTMLElement.prototype, 'focus')
  const sent = answering({})
  const render = openPanel('report')
  render(REPORT)
  focus.mockClear()
  render(REPORT)
  const other = structuredClone(REPORT)
  other.value.document.title = 'Other'
  render(other)
  hostContextReplied(sent, { availableDisplayModes: ['inline', 'fullscreen'], displayMode: 'fullscreen' })
  expect(focus).not.toHaveBeenCalled()
  const inventory = openPanel('inventory')
  inventory(panelInventory.structuredContent, panelInventory._meta['ecosemantic/panel'])
  focus.mockClear()
  inventory(panelInventory.structuredContent, panelInventory._meta['ecosemantic/panel'])
  expect(focus).not.toHaveBeenCalled()
})

it('moves from the front to Sections for fullscreen and keeps Sections and its tab back inline', async () => {
  const sent = answering({})
  const render = openPanel('report')
  hostContextReplied(sent, { availableDisplayModes: ['inline', 'fullscreen'], displayMode: 'inline' })
  render(REPORT)
  expect(count('#front .contents button')).toBe(1)
  fireEvent.click(fullscreenButton())
  expect(displayRequests(sent).map((one) => one.params)).toEqual([{ mode: 'fullscreen' }])
  said({ id: displayRequests(sent)[0].id, result: { mode: 'fullscreen' } })
  await waitFor(() => expect(fullscreenButton().textContent).toBe('Exit fullscreen'))
  expect(count('#front .contents button')).toBe(0)
  expect(count('#tabs button')).toBe(1)
  expect((document.getElementById('back') as HTMLButtonElement).hidden).toBe(true)
  fireEvent.click(fullscreenButton())
  said({ id: displayRequests(sent)[1].id, result: { mode: 'inline' } })
  await waitFor(() => expect(fullscreenButton().textContent).toBe('Fullscreen'))
  expect(count('#tabs button')).toBe(1)
  expect(count('#front .contents button')).toBe(0)
  expect((document.getElementById('back') as HTMLButtonElement).hidden).toBe(false)
})

it('opens on Sections when the host shows it fullscreen and keeps the tab coming back', async () => {
  const sent = answering({})
  const render = openPanel('report')
  hostContextReplied(sent, { availableDisplayModes: ['inline', 'fullscreen'], displayMode: 'fullscreen' })
  const answer = structuredClone(REPORT)
  answer.value.sections.push({ id: 'later', number: '2', appendix: false, title: 'Later', description: '', items: [] })
  render(answer)
  expect(count('#tabs button')).toBe(2)
  expect(count('#front .contents button')).toBe(0)
  expect((document.getElementById('back') as HTMLButtonElement).hidden).toBe(true)
  fireEvent.click(Array.from(document.querySelectorAll('#tabs button'))[1] as HTMLButtonElement)
  expect(texts('#tabs button.open')).toEqual(['2 Later'])
  fireEvent.click(fullscreenButton())
  said({ id: displayRequests(sent)[0].id, result: { mode: 'inline' } })
  await waitFor(() => expect(fullscreenButton().textContent).toBe('Fullscreen'))
  render(answer)
  expect(texts('#tabs button.open')).toEqual(['2 Later'])
  expect(count('#front .contents button')).toBe(0)
  expect((document.getElementById('back') as HTMLButtonElement).hidden).toBe(false)
})

it('keeps the person on Sections through a remove, its Undo and a rebase', async () => {
  const stale = structuredClone(REPORT)
  stale.value.sources[0].current = false
  stale.value.sources[0].state = 'version_missing'
  const without = structuredClone(stale)
  without.value.sections[0].items = without.value.sections[0].items.filter((item) => item.id !== 'processes')
  const sent = answering({
    delete_report_block: answerOf({
      value: { group_id: 'findings', block: {}, check: null },
      logged: { seq: 7 },
      view_url: null,
    }),
    get_report: inTurn([answerOf(without), answerOf(stale), answerOf(stale)]),
    restore_report: answerOf({ value: stale.value.document, logged: { seq: 8 }, view_url: null }),
    rebase_report_sources: answerOf({ value: stale.value.document, logged: { seq: 9 }, view_url: null }),
  })
  const render = openReportSections()
  render(stale)
  expect(count('#tabs button')).toBe(1)
  fireEvent.click(cardOf('processes').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(2))
  expect(count('#front .contents button')).toBe(0)
  expect(count('#tabs button')).toBe(1)
  fireEvent.click(document.querySelector('[data-undo]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(4))
  expect(count('#front .contents button')).toBe(0)
  expect(count('#tabs button')).toBe(1)
  fireEvent.click(document.querySelector('#sources [data-rebase]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(6))
  expect(count('#front .contents button')).toBe(0)
  expect(count('#tabs button')).toBe(1)
})

it('makes Sections primary when the report holds no address and opens the link when it holds one', () => {
  const render = openPanel('report')
  render(REPORT)
  expect(texts('#actions .primary')).toEqual(['Sections'])
  expect(texts('#actions .more button')).toEqual([])
  const answer = structuredClone(REPORT)
  answer.view_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '?token=abc'
  answer.pdf_url = 'http://127.0.0.1:1/api/reports/' + answer.value.document.id + '/export?format=pdf&token=abc'
  answer.history_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '/history?token=abc'
  const sent = answering({})
  const linked = openPanel('report')
  linked(answer)
  expect(texts('#actions .primary')).toEqual(['Open report'])
  expect(texts('#actions .more button')).toEqual(['Sections', 'PDF', 'History'])
  expect(count('#footer button')).toBe(0)
  fireEvent.click(document.querySelector('#actions .primary') as HTMLButtonElement)
  expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
    { url: answer.view_url },
  ])
  const more = Array.from(document.querySelectorAll('#actions .more button')) as HTMLButtonElement[]
  const pdf = more.find((button) => button.textContent === 'PDF') as HTMLButtonElement
  const history = more.find((button) => button.textContent === 'History') as HTMLButtonElement
  fireEvent.click(pdf)
  fireEvent.click(history)
  expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
    { url: answer.view_url },
    { url: answer.pdf_url },
    { url: answer.history_url },
  ])
})

it('names the failing front actions by draft.next and keeps Draft PDF and Open report under More', () => {
  const answer = unwrittenAnswer('review', 3)
  answer.view_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '?token=abc'
  answer.pdf_url = 'http://127.0.0.1:1/api/reports/' + answer.value.document.id + '/export?format=pdf&token=abc'
  answer.history_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '/history?token=abc'
  const render = openPanel('report')
  render(answer)
  expect(texts('#actions .primary')).toEqual(['See what is missing'])
  expect(texts('#actions .more button')).toEqual(['Sections', 'Open report', 'Draft PDF', 'History'])
})

it('draws the front of the recorded unwritten report with its one group closed', () => {
  const render = openPanel('report')
  render(panelReportDraft.structuredContent, panelReportDraft._meta['ecosemantic/panel'])
  expect(texts('#title')).toEqual(['Unwritten study'])
  expect(texts('#front .warnings .heading')).toEqual(['Draft · incomplete'])
  expect(texts('#front .warnings summary')).toEqual(['This text is not written yet. 1 part'])
  expect(texts('#front .warnings .part-name')).toEqual(['1 Findings — What the footprint is made of'])
  expect(texts('#front .warnings .part-reason')).toEqual([
    'the text is still to be written: Write about the mix.',
  ])
  expect((document.querySelector('#front .warnings details') as HTMLDetailsElement).open).toBe(false)
  expect(texts('#actions .primary')).toEqual(['Write what is missing'])
  expect(texts('#footer .place')).toEqual(['Calculated on: This computer'])
})

it('prints markup in a title, a group, a name and a reason as text', () => {
  const payload = '"\'><img src=x onerror=alert(1)> & <b>bold</b>'
  const answer = unwrittenAnswer('review')
  answer.value.document.title = payload
  answer.value.draft = {
    heading: payload,
    lines: [],
    groups: [{
      text: payload,
      count: '1 part',
      parts: [{ section_id: 'findings', block_id: 'read', name: payload, reason: payload }],
    }],
    next: 'review',
  }
  const render = openPanel('report')
  render(answer)
  expect(document.querySelectorAll('img')).toHaveLength(0)
  expect(texts('#title')).toEqual([payload])
  expect(texts('#front .warnings .heading')).toEqual([payload])
  expect(texts('#front .warnings summary')).toEqual([payload + ' 1 part'])
  expect(texts('#front .warnings .part-name')).toEqual([payload])
  expect(texts('#front .warnings .part-reason')).toEqual([payload])
})

it('gives the front notice, the draft box and Open points the warnings look', () => {
  const answer = unwrittenAnswer('review')
  answer.value.check.open = [{ alias: 'widget', block_id: null, text: 'Open point.' }]
  const render = openPanel('report')
  render(answer)
  expect(document.querySelector('#front .warnings')).not.toBeNull()
  const sections = document.querySelector('#actions .more button') as HTMLButtonElement
  fireEvent.click(sections)
  expect(document.getElementById('draft')).toHaveClass('warnings')
  expect(document.getElementById('open')).toHaveClass('warnings')
  expect(texts('#open .heading')).toEqual(['Open points'])
  const css = panelCss('report')
  expect(declarationsOf(css, '#draft, #open')).not.toMatch(/border|color/)
  expect(declarationsOf(css, '.warnings')).toContain('border-left: 2px solid var(--panel-amber)')
  expect(declarationsOf(css, '.warnings')).toContain('color: var(--color-text-primary, var(--panel-ink))')
})

it('passes axe over both fronts and over Sections', async () => {
  installPanelStyle('report')
  const render = openPanel('report')
  render(REPORT)
  await expectNoAxeViolations(document.body)
  render(unwrittenAnswer('review', 3))
  await expectNoAxeViolations(document.body)
  const sections = Array.from(document.querySelectorAll('#actions .more button')).find(
    (button) => button.textContent === 'Sections',
  ) as HTMLButtonElement
  fireEvent.click(sections)
  await expectNoAxeViolations(document.body)
})
