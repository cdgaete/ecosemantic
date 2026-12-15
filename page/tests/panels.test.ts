/// <reference types="node" />
import { readFileSync } from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'

import { fireEvent, waitFor } from '@testing-library/react'

import type { HydratedNarrative, HydratedTable, ReportAnswer, SectionItem } from '@/api/types'

import impact from './fixtures/impact.json'
import impactMonteCarlo from './fixtures/impact_monte_carlo.json'
import panelImpactMonteCarlo from './fixtures/panel_impact_monte_carlo.json'
import byProcess from './fixtures/contributions_process.json'
import byFlow from './fixtures/contributions_flow.json'
import byPath from './fixtures/contributions_path.json'
import byStage from './fixtures/contributions_stage.json'
import inventory from './fixtures/inventory.json'
import reportFixture from './fixtures/report.json'

type Render = (content: unknown) => void

type Sent = { jsonrpc: string; id?: number; method: string; params?: Record<string, unknown> }

type Reply = { result: unknown } | { error: { code: number; message: string } }

const REPORT = reportFixture as unknown as ReportAnswer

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

/** Opens a panel with the message listener, the theme, the style properties and the fonts of the
 * panel opened before it removed, since one document serves every panel of a file. */
function openPanel(name: string): Render {
  for (const one of opened) window.removeEventListener(one.type, one.listener)
  opened = []
  document.documentElement.removeAttribute('data-theme')
  document.documentElement.removeAttribute('style')
  document.getElementById('host-fonts')?.remove()
  const common = readFileSync(path.join(PANELS, 'common.js'), 'utf8')
  const source = readFileSync(path.join(PANELS, `${name}.html`), 'utf8')
    .replace('/* common */', common)
    .replace('__ECOSEMANTIC_VERSION__', VERSION)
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
  return panel.render
}

function texts(selector: string): string[] {
  return Array.from(document.querySelectorAll(selector), (element) => element.textContent ?? '')
}

function count(selector: string): number {
  return document.querySelectorAll(selector).length
}

function fmt(value: number): string {
  return Number(value).toLocaleString(undefined, { maximumSignificantDigits: 4 })
}

function specsOf(methods: { id: string; spec: string }[]): Map<string, string> {
  return new Map(methods.map((method) => [method.id, method.spec]))
}

afterEach(() => {
  vi.restoreAllMocks()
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

it('draws a row for every score of an impact answer, each named by its method spec', () => {
  const render = openPanel('impact')
  render(impact)
  const specs = specsOf(impact.value.methods)
  const scores = impact.value.scores
  expect(texts('#view tr td:first-child')).toEqual(scores.map((score) => specs.get(score.method_id)))
  expect(texts('#view tr td:last-child')).toEqual(
    scores.map((score) => `${fmt(score.value)} ${score.unit}`),
  )
  expect(texts('#title')).toEqual([`Impact of ${impact.value.product_system}`])
})

it('draws a paragraph naming each category and twenty bars from its histogram when the answer carries no samples', () => {
  const render = openPanel('impact')
  const uncertainty = panelImpactMonteCarlo.value.uncertainty
  const specs = specsOf(panelImpactMonteCarlo.value.methods)
  expect(uncertainty.categories).not.toHaveLength(0)
  uncertainty.categories.forEach((category) => expect(category.samples).toBeNull())
  render(panelImpactMonteCarlo)
  expect(count('#view p')).toBe(uncertainty.categories.length)
  expect(count('#view svg')).toBe(uncertainty.categories.length)
  uncertainty.categories.forEach((category, i) => {
    expect(texts('#view p')[i]).toContain(specs.get(category.method_id))
    expect(texts('#view p')[i]).toContain(`n ${category.summary.n}`)
    const bars = document.querySelectorAll('#view svg')[i].querySelectorAll('rect')
    expect(bars).toHaveLength(20)
  })
})

it('draws twenty bars for each category of an answer that carries its samples', () => {
  const render = openPanel('impact')
  const uncertainty = impactMonteCarlo.value.uncertainty
  expect(uncertainty.categories).not.toHaveLength(0)
  uncertainty.categories.forEach((category) => expect(category.histogram).toBeNull())
  render(impactMonteCarlo)
  expect(count('#view svg')).toBe(uncertainty.categories.length)
  Array.from(document.querySelectorAll('#view svg')).forEach((svg) => {
    expect(svg.querySelectorAll('rect')).toHaveLength(20)
  })
})

it('draws a column for each variant when the answer carries variants and no uncertainty', () => {
  // a call with variants and no monte_carlo block: the recorded value without its uncertainty
  const answer = structuredClone(panelImpactMonteCarlo) as unknown as {
    value: { uncertainty?: unknown; variants: { name: string; uncertainty?: unknown }[] }
    view_url: string | null
  }
  delete answer.value.uncertainty
  answer.value.variants.forEach((variant) => delete variant.uncertainty)
  const render = openPanel('impact')
  render(answer)
  const names = answer.value.variants.map((variant) => variant.name)
  expect(texts('#view table tr:first-child th')).toEqual(['Category', 'Base', ...names])
  const scores = panelImpactMonteCarlo.value.scores
  const rows = Array.from(document.querySelectorAll('#view table tr:not(:first-child)'))
  expect(rows).toHaveLength(scores.length)
  rows.forEach((row, i) => {
    expect(row.children).toHaveLength(2 + names.length)
    expect(row.children[1].textContent).toContain(fmt(scores[i].value))
  })
  names.forEach((_, column) => {
    rows.forEach((row, i) => {
      expect(row.children[2 + column].textContent).toContain(
        fmt(panelImpactMonteCarlo.value.variants[column].scores[i].value),
      )
    })
  })
})

it('draws the first part that a contribution answer lists, by process, by flow and by path', () => {
  const process = openPanel('contribution')
  process(byProcess)
  const processes = byProcess.value.processes ?? []
  expect(count('#view .row')).toBe(processes.length)
  expect(texts('#view .row .name')[0]).toBe(`${processes[0].name} [${processes[0].location}]`)

  const flow = openPanel('contribution')
  flow(byFlow)
  const flows = byFlow.value.flows ?? []
  expect(count('#view .row')).toBe(flows.length)
  expect(texts('#view .row .name')[0]).toBe(`${flows[0].name} (${flows[0].compartment})`)

  const tree = openPanel('contribution')
  tree(byPath)
  const root = byPath.value.root
  expect(root).not.toBeNull()
  expect(texts('#view li')[0]).toContain(root ? root.name : '')
})

it('draws a bar per stage with its share, the one of no stage named as such, and no tree', () => {
  const answer = structuredClone(byStage) as unknown as {
    value: { stages: { stage: string | null; score: number; fraction: number }[]; root: unknown }
  }
  const [part] = answer.value.stages
  expect(answer.value.root).toBeUndefined()
  answer.value.stages = [
    { ...part, stage: 'use', score: 3, fraction: 0.75 },
    { ...part, stage: null, score: 1, fraction: 0.25 },
  ]
  const render = openPanel('contribution')
  render(answer)
  expect(count('#view .row')).toBe(2)
  expect(texts('#view .row .name')).toEqual(['use', 'no stage'])
  expect(texts('#view .row .num')).toEqual(['75.0%', '25.0%'])
  expect(count('#view li')).toBe(0)
})

it('draws a row for each row of an inventory answer', () => {
  const render = openPanel('inventory')
  render(inventory)
  expect(texts('#view tr:first-child th')).toEqual([
    'Flow',
    'Compartment',
    'Amount',
    'Unit',
    'Dominant process',
  ])
  expect(count('#view tr')).toBe(inventory.items.length + 1)
  const names = inventory.items.map((row) => row.name).sort()
  expect(texts('#view tr:not(:first-child) td:first-child')).toEqual(names)
  expect(texts('#title')).toEqual([`Inventory: ${inventory.items.length} rows`])
})

it('draws the link to the product system when the answer carries one view_url and none when it does not', () => {
  const answers: Record<string, object> = {
    impact: impact,
    contribution: byProcess,
    inventory: inventory,
  }
  for (const [panel, answer] of Object.entries(answers)) {
    const render = openPanel(panel)
    render({ ...answer, view_url: 'http://127.0.0.1:1/systems/abc/results' })
    expect(texts('#footer a')).toEqual(['Open the product system in the browser'])
    render({ ...answer, view_url: null })
    expect(count('#footer a')).toBe(0)
  }
})

it('offers pin to group on a result that names the hash it was read at, and none on one that names none', () => {
  const render = openPanel('impact')
  render(impact)
  expect(impact.value.at_hash).not.toBeNull()
  expect(texts('#footer > button')).toEqual(['Pin to group…'])
  render({ ...impact, value: { ...impact.value, at_hash: null } })
  expect(count('#footer > button')).toBe(0)
})

const COMPARISON = {
  value: {
    sources: [
      {
        alias: 'base',
        product_system_id: '00000000-0000-4000-8000-000000000001',
        content_hash: 'aaa',
        variant: null,
        quantity: 1,
        role: null,
        metadata: {},
        name: 'Widget',
        current_hash: 'aaa',
        current: true,
        unit: 'kilogram',
        reference_product: 'widget',
        database: null,
        state: 'ok',
        reason: null,
      },
      {
        alias: 'lighter',
        product_system_id: '00000000-0000-4000-8000-000000000002',
        content_hash: 'bbb',
        variant: null,
        quantity: 1,
        role: null,
        metadata: {},
        name: null,
        current_hash: null,
        current: false,
        unit: null,
        reference_product: null,
        database: null,
        state: 'unavailable',
        reason: 'its process draws nothing',
      },
    ],
    table: {
      form: 'table',
      kind: 'comparison_matrix',
      id: 'matrix',
      title: 'Comparison',
      state: 'partial',
      reason: 'lighter is unavailable',
      method_id: null,
      total: null,
      columns: [
        { key: 'm1', label: 'GWP total', short_label: 'GWP100', unit: 'kg CO2-eq' },
        { key: 'm2', label: 'Water use', short_label: 'Water', unit: null },
      ],
      rows: [
        { key: 'base', label: 'base — Widget', cells: [2.5, -4] },
        { key: 'lighter', label: 'lighter', cells: [null, null] },
      ],
      missing: ['lighter:m1', 'lighter:m2'],
    },
  },
  view_url: null,
}

it('heads a section by its column short label with the full label as its title, a row by its label, and a bar per source', () => {
  const render = openPanel('comparison')
  render(COMPARISON)
  const table = COMPARISON.value.table
  expect(count('#view section')).toBe(table.columns.length)
  table.columns.forEach((column, index) => {
    const heading = document.querySelectorAll('#view section h2')[index]
    expect(heading.textContent).toBe(column.short_label + (column.unit === null ? '' : ' (' + column.unit + ')'))
    expect(heading.getAttribute('title')).toBe(column.label)
    const rows = document.querySelectorAll('#view section')[index].querySelectorAll('.row')
    expect(rows).toHaveLength(table.rows.length)
    expect(Array.from(rows, (row) => row.querySelector('.name')?.textContent)).toEqual(
      table.rows.map((row) => row.label),
    )
    const drawn = table.rows.filter((row) => typeof row.cells[index] === 'number')
    expect(document.querySelectorAll('#view section')[index].querySelectorAll('.bar')).toHaveLength(drawn.length)
  })
  expect(texts('#view .unread li')).toEqual(['lighter is unavailable: its process draws nothing'])
  expect(texts('#title')).toEqual([`Comparison of ${table.rows.length} sources`])
})

const PINNED_REPORT = {
  id: 'r_1',
  title: 'Widget',
  groups: [{ id: 'g_1', title: 'Cases' }],
  sources: [],
}

/** Opens the comparison's pin form with a report and a group of it chosen from the list the host answers. */
async function pinForm(): Promise<{ button: HTMLButtonElement; sent: Sent[] }> {
  const sent = answering({ list_reports: answerOf({ value: [PINNED_REPORT] }) })
  const render = openPanel('comparison')
  render(COMPARISON)
  fireEvent.click(document.querySelector('#footer > button') as HTMLButtonElement)
  await waitFor(() => expect(count('.pin-report option')).toBe(2))
  const report = document.querySelector('.pin-report') as HTMLSelectElement
  report.value = PINNED_REPORT.id
  fireEvent.change(report)
  const group = document.querySelector('.pin-group') as HTMLSelectElement
  group.value = PINNED_REPORT.groups[0].id
  fireEvent.change(group)
  return { button: document.querySelector('.pin-go') as HTMLButtonElement, sent }
}

function sentAs(sent: Sent[], name: string): Record<string, unknown>[] {
  return calls(sent).filter((one) => one.name === name)
}

/** Answers the last call a panel made to `name` with `reply`. */
function replyWith(sent: Sent[], name: string, reply: Reply): void {
  const waiting = sent.filter((one) => one.method === 'tools/call' && one.params?.name === name)
  said({ id: waiting[waiting.length - 1].id, ...reply })
}

it('holds the Pin button while its writes are out and lets it go once the whole pin lands', async () => {
  const { button, sent } = await pinForm()
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  await waitFor(() => expect(sentAs(sent, 'create_report_source')).toHaveLength(1))
  expect(sentAs(sent, 'create_report_source')[0]).toEqual({
    name: 'create_report_source',
    arguments: {
      report_id: 'r_1',
      alias: 's_00000000',
      product_system_id: '00000000-0000-4000-8000-000000000001',
      content_hash: 'aaa',
      variant: null,
    },
  })
  expect(button.disabled).toBe(true)
  replyWith(sent, 'create_report_source', answerOf({ value: {} }))
  await waitFor(() => expect(sentAs(sent, 'create_report_source')).toHaveLength(2))
  expect(sentAs(sent, 'create_report_source')[1]).toEqual({
    name: 'create_report_source',
    arguments: {
      report_id: 'r_1',
      alias: 's_00000000',
      product_system_id: '00000000-0000-4000-8000-000000000002',
      content_hash: 'bbb',
      variant: null,
    },
  })
  replyWith(sent, 'create_report_source', answerOf({ value: {} }))
  await waitFor(() => expect(sentAs(sent, 'create_report_block')).toHaveLength(1))
  expect(button.disabled).toBe(true)
  replyWith(sent, 'create_report_block', answerOf({ value: {} }))
  await waitFor(() => expect(button.disabled).toBe(false))
  expect(texts('.pin-status')).toEqual(['pinned aaa, bbb in report Widget, group Cases'])
})

it('lets the Pin button go when its write answers an error, and says the message', async () => {
  const { button, sent } = await pinForm()
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  await waitFor(() => expect(sentAs(sent, 'create_report_source')).toHaveLength(1))
  replyWith(sent, 'create_report_source', { error: { code: -32000, message: 'the alias is taken' } })
  await waitFor(() => expect(button.disabled).toBe(false))
  expect(texts('.pin-status')).toEqual(['the alias is taken'])
})

it('reads a report first: its status, numbered tabs and each item by number and caption', () => {
  const render = openPanel('report')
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

it('draws no gate chip where the report holds no gate', () => {
  const answer = structuredClone(REPORT)
  answer.value.check.gates = []
  const render = openPanel('report')
  render(answer)
  expect(texts('#chips .chip')).toEqual(['1 of 1 sources current'])
})

it('heads a table by short label with the full label as its title, and prints the server cells', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'sources')
  const scores = tableBlock(answer, 'scores')
  const render = openPanel('report')
  render(answer)
  const card = cardOf('sources')
  expect(Array.from(card.querySelectorAll('thead th .short'), (held) => held.textContent)).toEqual(
    table.columns.map((column) => column.short_label),
  )
  expect(Array.from(card.querySelectorAll('thead th'), (held) => held.getAttribute('title'))).toEqual(
    table.columns.map((column) => column.label),
  )
  expect(Array.from(card.querySelectorAll('tbody td'), (held) => held.textContent)).toEqual(
    table.rows.flatMap((row) => row.printed),
  )
  expect(Array.from(card.querySelectorAll('tbody th'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.label),
  )
  expect(Array.from(cardOf('scores').querySelectorAll('thead th .unit'), (held) => held.textContent)).toEqual(
    scores.columns.map((column) => column.unit),
  )
  expect(Array.from(cardOf('scores').querySelectorAll('thead th'), (held) => held.getAttribute('title'))).toEqual(
    scores.columns.map((column) => column.label),
  )
})

it('stacks a table of more columns than the panel lays, one record per row, and draws no table', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'sources')
  const given = table.columns
  table.columns = Array.from(
    { length: 13 },
    (_, at) => given[at] ?? { key: 'extra_' + at, label: 'extra ' + at, short_label: 'extra ' + at, unit: null },
  )
  const width = table.columns.length
  table.rows = table.rows.map((row) => ({
    ...row,
    cells: [...row.cells, ...Array.from({ length: width - row.cells.length }, () => 'held')],
    printed: [...row.printed, ...Array.from({ length: width - row.printed.length }, (_, at) => 'v' + at)],
    terms: [...row.terms, ...Array.from({ length: width - row.terms.length }, () => null)],
  }))
  const render = openPanel('report')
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

it('draws a comparison of more indicators than sources with its indicators as rows', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'scores')
  const sources = ['widget', 'bolt', 'crate']
  table.columns = Array.from({ length: 8 }, (_, at) => ({
    key: 'm_' + at,
    label: 'gwp > category ' + at + ' > GWP100',
    short_label: 'Category ' + at,
    unit: 'kg CO2-Eq',
  }))
  table.rows = sources.map((key, at) => ({
    key,
    label: key + ' [GLO]',
    cells: table.columns.map((_, column) => at + column + 1),
    printed: table.columns.map((_, column) => String(at + column + 1)),
    terms: table.columns.map(() => null),
  }))
  const render = openPanel('report')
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

it('draws a bar per value column, scaled to that column, with each row printed value and share', () => {
  const answer = structuredClone(REPORT)
  const table = tableBlock(answer, 'processes')
  const values = table.columns.filter((column) => column.unit !== '%')
  const at = table.columns.indexOf(values[0])
  const shareAt = table.columns.findIndex((column) => column.unit === '%')
  expect(values).toHaveLength(1)
  expect(shareAt).toBeGreaterThan(-1)
  const render = openPanel('report')
  render(answer)
  const card = cardOf('processes')
  expect(card.querySelectorAll('.bars')).toHaveLength(values.length)
  expect(Array.from(card.querySelectorAll('.bar-row .label'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.label),
  )
  expect(Array.from(card.querySelectorAll('.bar-row .value'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[at]),
  )
  expect(Array.from(card.querySelectorAll('.bar-row .share'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[shareAt]),
  )
  const top = Math.max(...table.rows.map((row) => Math.abs(row.cells[at] as number)))
  expect(card.querySelectorAll('.bar-row .fill')[0].getAttribute('style')).toContain(
    ((100 * Math.abs(table.rows[0].cells[at] as number)) / top).toFixed(1) + '%',
  )
})

it('draws an interval from the column keyed median between p2_5 and p97_5', () => {
  const answer = structuredClone(REPORT)
  const item = answerItemIn(answer, 'processes')
  item.chart = 'interval'
  const table = tableBlock(answer, 'processes')
  table.columns = [
    { key: 'median', label: 'median', short_label: 'median', unit: 'kg CO2-Eq' },
    { key: 'p2_5', label: 'p2.5', short_label: 'p2.5', unit: 'kg CO2-Eq' },
    { key: 'p97_5', label: 'p97.5', short_label: 'p97.5', unit: 'kg CO2-Eq' },
  ]
  table.rows = table.rows.map((row, at) => ({
    ...row,
    cells: [at + 2, at + 1, at + 3],
    printed: [String(at + 2), String(at + 1), String(at + 3)],
    terms: [null, null, null],
  }))
  const render = openPanel('report')
  render(answer)
  const card = cardOf('processes')
  expect(card.querySelectorAll('.bars')).toHaveLength(0)
  expect(card.querySelectorAll('.interval-row')).toHaveLength(table.rows.length)
  expect(Array.from(card.querySelectorAll('.interval-row .value'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[0]),
  )
  expect(Array.from(card.querySelectorAll('.interval-row .low'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[1]),
  )
  expect(Array.from(card.querySelectorAll('.interval-row .high'), (held) => held.textContent)).toEqual(
    table.rows.map((row) => row.printed[2]),
  )
})

it('draws a cited figure with its derivation as its title', () => {
  const answer = structuredClone(REPORT)
  const prose = proseBlock(answer, 'read')
  if (prose.runs === null) throw new Error('the fixture cites a figure that does not resolve')
  const figures = prose.runs.filter((run) => run.kind === 'figure')
  expect(figures).not.toHaveLength(0)
  const render = openPanel('report')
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
  const render = openPanel('report')
  render(answer)
  const card = cardOf('read')
  expect(texts('[data-block="read"] .open li')).toEqual(prose.check.open_points)
  expect(card.querySelector('.prose')).toBeNull()
})

it('draws the reason of a block that answers nothing, and no table', () => {
  const answer = structuredClone(REPORT)
  const item = answerItemIn(answer, 'scores')
  item.chart = null
  item.table = false
  const table = tableBlock(answer, 'scores')
  table.reason = 'the source holds no figure for ' + table.method_id
  const render = openPanel('report')
  render(answer)
  const card = cardOf('scores')
  expect(card.querySelector('.note')?.textContent).toBe('the source holds no figure for ' + table.method_id)
  expect(card.querySelectorAll('table')).toHaveLength(0)
  expect(texts('#view .caption')).toContain('Table 1.2 Scores of each source')
})

it('says the report holds no section, or the section no block, and draws neither a tab nor a card', () => {
  const empty = structuredClone(REPORT)
  empty.value.sections = []
  const render = openPanel('report')
  render(empty)
  expect(count('#tabs button')).toBe(0)
  expect(count('#view .card')).toBe(0)
  expect(texts('#view .note')).toEqual(['this report holds no section'])

  const bare = structuredClone(REPORT)
  bare.value.sections[0].items = []
  const reopened = openPanel('report')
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
  const render = openPanel('report')
  render(answer)
  expect(texts('#sources .alias')).toEqual([source.alias])
  expect(texts('#sources .label')).toEqual([source.label])
  expect(texts('#sources .hash')).toEqual([source.short_hash])
  expect(texts('#sources .state')).toEqual([source.state])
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
  const render = openPanel('report')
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
  const render = openPanel('report')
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
    { id: 'cases', number: '2', title: 'Cases', description: '', items: [] },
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
  const render = openPanel('report')
  render(REPORT)
  fireEvent.click(cardOf('processes').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(texts('#offer .removed')).toEqual(['Removed ' + caption + ' \u00b7 Undo \u2715']))
  fireEvent.click(document.querySelector('[data-move="read"]') as HTMLButtonElement)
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
  const answer = structuredClone(REPORT)
  answer.history_url = 'http://127.0.0.1:1/reports/' + answer.value.document.id + '/history?token=abc'
  const sent = answering({
    delete_report_block: answerOf({
      value: { group_id: 'findings', block: {}, check: null },
      logged: { seq: 7, timestamp: '2026-12-14T15:39:56.998375Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'removed block scores' },
      view_url: null,
    }),
    get_report: answerOf(answer),
    restore_report: { error: { code: -32602, message: 'the report stands at 9, past the 7 an undo restores' } },
  })
  const render = openPanel('report')
  render(answer)
  fireEvent.click(cardOf('scores').querySelector('[data-remove]') as HTMLButtonElement)
  await waitFor(() => expect(document.querySelector('[data-undo]')).not.toBeNull())
  fireEvent.click(document.querySelector('[data-undo]') as HTMLButtonElement)
  await waitFor(() => expect(calls(sent)).toHaveLength(3))
  expect(calls(sent)[2]).toEqual({
    name: 'restore_report',
    arguments: { report_id: answer.value.document.id, seq: 6, base: 7 },
  })
  expect(texts('#offer .refusal')).toEqual(['the report stands at 9, past the 7 an undo restores'])
  fireEvent.click(document.querySelector('#offer [data-history]') as HTMLButtonElement)
  expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
    { url: answer.history_url },
  ])
})

it('opens the page, the PDF and the history through ui/open-link, and draws none of them unnamed', () => {
  const answer = structuredClone(REPORT)
  const id = answer.value.document.id
  answer.view_url = 'http://127.0.0.1:1/reports/' + id + '?token=abc'
  answer.history_url = 'http://127.0.0.1:1/reports/' + id + '/history?token=abc'
  answer.pdf_url = 'http://127.0.0.1:1/api/reports/' + id + '/export?format=pdf&token=abc'
  const sent = answering({})
  const render = openPanel('report')
  render(answer)
  expect(texts('#footer button')).toEqual(['Open in browser', 'PDF', 'History'])
  Array.from(document.querySelectorAll('#footer button')).forEach((button) => fireEvent.click(button))
  expect(sent.filter((one) => one.method === 'ui/open-link').map((one) => one.params)).toEqual([
    { url: answer.view_url },
    { url: answer.pdf_url },
    { url: answer.history_url },
  ])

  const unlinked = openPanel('report')
  unlinked(REPORT)
  expect(count('#footer button')).toBe(0)
})

it('prints markup in a title, a caption, a label and a prose run as itself', () => {
  const answer = structuredClone(REPORT)
  answer.value.document.title = 'Widget <b>bold</b> & "quoted"'
  answerItemIn(answer, 'read').caption = 'the <score> & "it"'
  const prose = proseBlock(answer, 'read')
  prose.check.rendered = 'the <value> & "it" is 97.6%'
  prose.runs = [{ kind: 'text', text: 'the <value> & "it" is 97.6%' }]
  const table = tableBlock(answer, 'sources')
  table.rows[0].label = '<steel> & "co"'
  const render = openPanel('report')
  render(answer)
  expect(texts('#title')).toEqual(['Widget <b>bold</b> & "quoted"'])
  expect(texts('#view .caption')[0]).toBe('the <score> & "it"')
  const drawn = document.querySelector('[data-block="read"] .prose')
  expect(drawn?.textContent).toBe('the <value> & "it" is 97.6%')
  expect(drawn?.children).toHaveLength(0)
  expect(texts('[data-block="sources"] tbody th')).toEqual(['<steel> & "co"'])
})

it('disables the button it writes with and says it is working until the answer lands', async () => {
  const sent = answering({})
  const render = openPanel('report')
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
  const render = openPanel('report')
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
  said({ method: 'ui/notifications/tool-result', params: { structuredContent: inventory } })
  expect(texts('#status')).toEqual([''])
  expect((document.getElementById('status') as HTMLElement).hidden).toBe(true)
  expect(texts('#title')).toEqual(['Inventory: ' + inventory.items.length + ' rows'])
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

it('asks about a block by its number and caption, the report and the version it stands at', () => {
  const sent = answering({})
  const render = openPanel('report')
  render(REPORT)
  fireEvent.click(cardOf('processes').querySelector('[data-ask]') as HTMLButtonElement)
  fireEvent.click(cardOf('read').querySelector('[data-ask]') as HTMLButtonElement)
  const held = REPORT.value.document
  const tail = 'of the report "' + held.title + '" (' + held.id + ', version ' + REPORT.value.seq + '): '
  expect(sent.filter((one) => one.method === 'ui/message').map((one) => one.params)).toEqual([
    { role: 'user', content: [{ type: 'text', text: 'About Figure 1.3 "Climate change of widget, by process" ' + tail }] },
    { role: 'user', content: [{ type: 'text', text: 'About "What the footprint is made of" ' + tail }] },
  ])
})
