import { readFileSync } from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'

import { screen, within } from '@testing-library/react'

import type { BarsChart, Chart as ChartData, DistributionChart, HydratedTable, IntervalChart, PointsChart, ReportWords, SectionItem, StepsChart, TableLayout, WaterfallChart } from '@/api/types'
import { Chart } from '@/editors/reports/Charts'
import { ReportItem } from '@/editors/reports/blocks'
import { expectNoAxeViolations } from './axe'
import { renderAt } from './render'

const here = path.dirname(url.fileURLToPath(import.meta.url))

const WORDS: ReportWords = {
  table: 'Table',
  figure: 'Figure',
  contents: 'Contents',
  sources: 'Sources',
  version: 'v',
  draft_version: 'draft',
  continued: 'continued',
  appendix: 'Appendix',
  total: 'Total',
  stage: 'Stage',
  amount: 'Amount',
  share: 'Share',
  supplies: 'Supplies',
  base: 'Base',
  case: 'Case',
  change: 'Change',
  central: 'central 95 %',
  median: 'Median',
  reported: 'Reported',
  variation: 'Change',
  running: 'Running total',
}

it('draws a credit bar left of a zero piece in every track, hatched, with the total in the last panel grid', () => {
  const chart: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [
      {
        heading: '',
        scale: { low: -2, high: 2, zero: 0.5, ticks: [{ at: 0.5, printed: '0' }] },
        bars: [
          { key: 'make', label: 'Mining and refining of the long-named ore body', start: 0.5, end: 0.875, credit: false, printed: '+3.00', share: '60 %' },
          { key: 'cut', label: 'Credit', start: 0.5, end: 0.125, credit: true, printed: '−2.00', share: '−40 %' },
        ],
        separate: [],
      },
    ],
    total: '1.00',
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', { name: 'Mining and refining of the long-named ore body: +3.00, 60 %; Credit: −2.00, −40 %; Total: 1.00' })
  const grid = image.querySelector('.chart-bars-grid') as HTMLElement
  expect(grid).toBeInTheDocument()
  const labelCells = grid.querySelectorAll('.chart-label')
  expect(labelCells).toHaveLength(2)
  const rows = Array.from(labelCells, (cell) => cell.parentElement as HTMLElement)
  for (const row of rows) expect(row.style.display).toBe('contents')
  for (const [at, row] of rows.entries()) {
    const cells = Array.from(row.children) as HTMLElement[]
    expect(cells).toHaveLength(4)
    for (const cell of cells) expect(cell.style.getPropertyValue('--row')).toBe(String(at + 1))
  }
  const credit = grid.querySelector('.chart-credit') as HTMLElement
  expect(credit).toHaveStyle({ left: '12.5%', width: '37.5%' })
  expect(credit).toHaveClass('chart-credit')
  expect(credit.className).not.toMatch(/^bg-/)
  expect(image.querySelectorAll('.chart-zero')).toHaveLength(0)
  const zeroes = image.querySelectorAll('.chart-zero-line')
  expect(zeroes).toHaveLength(2)
  for (const zero of Array.from(zeroes)) {
    expect((zero as HTMLElement).style.left).toBe('50%')
    const cell = zero.parentElement as HTMLElement
    expect(cell.className).toContain('chart-plot')
    const track = cell.querySelector('.chart-track') as HTMLElement
    expect(track).not.toBeNull()
    expect(track.contains(zero)).toBe(false)
  }
  expect(image.querySelectorAll('.chart-tick')).toHaveLength(0)
  expect(image.querySelectorAll('.chart-bars-ticks')).toHaveLength(0)
  expect((rows[0].querySelector('.chart-label') as HTMLElement).style.getPropertyValue('--row')).toBe('1')
  expect((rows[1].querySelector('.chart-label') as HTMLElement).style.getPropertyValue('--row')).toBe('2')
  const totalRule = grid.querySelector('.chart-total-rule') as HTMLElement
  expect(totalRule.style.gridColumn).toBe('')
  const totalWord = grid.querySelector('.chart-total-word') as HTMLElement
  expect(totalWord.textContent).toBe('Total')
  expect(totalWord.style.gridColumn).toBe('')
  const totalValue = grid.querySelector('.chart-total-value') as HTMLElement
  expect(totalValue.textContent).toBe('1.00')
  expect(totalValue.style.gridColumn).toBe('')
  expect(totalValue).toHaveClass('font-semibold')
  expect(grid.querySelectorAll('.chart-share')).toHaveLength(2)
  const label = rows[0].querySelector('.chart-label') as HTMLElement
  expect(label.textContent).toBe('Mining and refining of the long-named ore body')
  expect(label).not.toHaveClass('truncate')
  expect(label).not.toHaveAttribute('title')
})

it('draws no share cell at all and no fourth auto column when no share prints', () => {
  const chart: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [{ heading: '', scale: { low: 0, high: 1, zero: 0, ticks: [] }, bars: [{ key: 'one', label: 'One', start: 0, end: 1, credit: false, printed: '1.00', share: '' }], separate: [] }],
    total: '1.00',
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', { name: 'One: 1.00; Total: 1.00' })
  expect(image.querySelectorAll('.chart-share')).toHaveLength(0)
  const grid = image.querySelector('.chart-bars-grid') as HTMLElement
  expect(grid.style.gridTemplateColumns).toBe('minmax(0, 1fr) minmax(0, 2.5fr) auto')
  expect(grid.style.getPropertyValue('--narrow-columns')).toBe('minmax(0, 1fr) auto')
})


it('draws the bars separate under the total, hatched below zero, dashed and named outside it', () => {
  const chart: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [
      {
        heading: '',
        scale: { low: -2, high: 3, zero: 0.4, ticks: [] },
        bars: [
          { key: 'mine', label: 'Mining', start: 0.4, end: 1, credit: false, printed: '3.00', share: '75 %' },
          { key: 'use', label: 'Use', start: 0.4, end: 0.6, credit: false, printed: '1.00', share: '25 %' },
        ],
        separate: [
          { key: 'd', label: 'D (outside the total)', start: 0.4, end: 0, credit: true, printed: '−2.00', share: '' },
          { key: 'e', label: 'E (outside the total)', start: 0.4, end: 0.5, credit: false, printed: '0.50', share: '' },
        ],
      },
    ],
    total: '4.00',
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', {
    name: 'Mining: 3.00, 75 %; Use: 1.00, 25 %; Total: 4.00; D (outside the total): −2.00; E (outside the total): 0.50',
  })
  const grid = image.querySelector('.chart-bars-grid') as HTMLElement
  const separateRows = Array.from(grid.querySelectorAll('.chart-separate-row')) as HTMLElement[]
  expect(separateRows).toHaveLength(2)
  for (const row of separateRows) expect(row.style.display).toBe('contents')
  const labels = Array.from(grid.querySelectorAll('.chart-label'), (cell) => cell.textContent)
  expect(labels).toEqual(['Mining', 'Use', 'D (outside the total)', 'E (outside the total)'])
  const children = Array.from(grid.children) as HTMLElement[]
  const totalRule = grid.querySelector('.chart-total-rule') as HTMLElement
  const firstApart = separateRows[0]
  expect(children.indexOf(totalRule)).toBeLessThan(children.indexOf(firstApart))
  const values = Array.from(grid.querySelectorAll('.chart-value'), (cell) => cell.textContent)
  expect(values).toEqual(['3.00', '1.00', '−2.00', '0.50'])
  expect((grid.querySelector('.chart-total-value') as HTMLElement).textContent).toBe('4.00')
  const marks = Array.from(grid.querySelectorAll('.chart-separate-row .chart-mark')) as HTMLElement[]
  expect(marks).toHaveLength(2)
  expect(marks[0]).toHaveClass('chart-credit')
  expect(marks[0]).toHaveClass('chart-separate')
  expect(marks[0]).toHaveStyle({ left: '0%', width: '40%' })
  expect(marks[1]).toHaveClass('chart-separate')
  expect(marks[1]).not.toHaveClass('chart-credit')
  expect(marks[1]).not.toHaveClass('bg-primary')
  expect(marks[1]).toHaveStyle({ left: '40%', width: '10%' })
  expect(grid.querySelectorAll('.chart-zero-line')).toHaveLength(4)
})


it('draws no zero piece on a chart with no credit', () => {
  const chart: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [{ heading: '', scale: { low: 0, high: 1, zero: 0, ticks: [] }, bars: [{ key: 'one', label: 'One', start: 0, end: 1, credit: false, printed: '1.00', share: '' }], separate: [] }],
    total: '1.00',
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', { name: 'One: 1.00; Total: 1.00' })
  expect(image.querySelectorAll('.chart-zero-line')).toHaveLength(0)
})

it('draws an interval where the answer places it, with the answer heads, unit and ticks under the rows', () => {
  const chart: IntervalChart = {
    form: 'interval',
    scale: {
      low: -4,
      high: 6,
      zero: 0.4,
      ticks: [
        { at: 0, printed: '−4' },
        { at: 0.5, printed: '0' },
        { at: 0.75, printed: '5' },
      ],
    },
    rows: [
      { key: 'climate', label: 'Climate change', low: 0.25, mid: 0.5, high: 0.75, printed: ['4.16', '1.00', '8.00', '400'] },
      { key: 'water', label: 'Water use', low: 0.2, mid: 0.5, high: 0.95, printed: ['2.00', '0.50', '4.00', '300'] },
    ],
    heads: ['median head', 'low head', 'high head', 'draws head'],
    unit: 'kg CO2-Eq',
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', { name: 'Climate change: median head 4.16 kg CO2-Eq, low head 1.00, high head 8.00, draws head 400; Water use: median head 2.00 kg CO2-Eq, low head 0.50, high head 4.00, draws head 300' })
  const grid = image.querySelector('.chart-interval-grid') as HTMLElement
  expect(grid.parentElement).toBe(image)
  const labelCells = grid.querySelectorAll('.chart-label')
  expect(labelCells).toHaveLength(2)
  const rows = Array.from(labelCells, (cell) => cell.parentElement as HTMLElement)
  for (const row of rows) expect(row.style.display).toBe('contents')
  expect(grid.querySelectorAll('.chart-figures')).toHaveLength(0)
  const heads = Array.from(grid.querySelectorAll('.chart-head'))
  expect(heads).toHaveLength(4)
  expect(heads.map((head) => head.textContent)).toEqual(['median headkg CO2-Eq', 'low head', 'high head', 'draws head'])
  expect(rows[0].querySelectorAll('.chart-figure')).toHaveLength(4)
  expect(rows[1].querySelectorAll('.chart-figure')).toHaveLength(4)
  const span = rows[0].querySelector('.chart-span') as HTMLElement
  expect(span).toHaveStyle({ left: '25%', width: '50%' })
  const mid = rows[0].querySelector('.chart-mid') as HTMLElement
  expect(mid).toHaveStyle({ left: '50%' })
  const headRow = heads[0].parentElement as HTMLElement
  expect(headRow).toHaveTextContent('median head')
  expect(headRow).toHaveTextContent('low head')
  expect(headRow).toHaveTextContent('high head')
  expect(headRow).toHaveTextContent('draws head')
  expect(headRow).toHaveTextContent('kg CO2-Eq')
  const ticks = grid.querySelectorAll('.chart-interval-axis .chart-tick')
  expect(Array.from(ticks, (tick) => tick.textContent)).toEqual(['−4', '0', '5'])
  expect(ticks[2]).toHaveStyle({ left: '75%' })
  for (const cell of grid.querySelectorAll('*')) expect((cell as HTMLElement).style.gridRow).toBe('')
  const long = 'A long label that must wrap instead of being cut with an ellipsis'
  const longChart: IntervalChart = { ...chart, rows: [{ ...chart.rows[0], label: long }] }
  renderAt('/', <Chart chart={longChart} words={WORDS} />)
  const labels = document.querySelectorAll('.chart-label')
  expect(labels[labels.length - 1].textContent).toBe(long)
  expect(labels[labels.length - 1]).not.toHaveClass('truncate')
  expect(labels[labels.length - 1]).not.toHaveAttribute('title')
  expect(screen.queryByText(/ to /)).toBeNull()
  expect(screen.queryByText(/, median /)).toBeNull()
})

function tableBlock(columns: HydratedTable['columns'], rows: HydratedTable['rows'], unprinted: string[], drawn: BarsChart[]): HydratedTable {
  return {
    form: 'table',
    kind: 'contribution',
    id: 'blocks',
    title: 'Blocks',
    state: 'ok',
    causes: [],
    reason: null,
    method_id: 'm',
    total: 2,
    columns,
    rows,
    missing: [],
    notes: [],
    lead: [],
    listed: [],
    drawn,
    unprinted,
    separate: [],
  }
}

function itemOf(table: HydratedTable, layout: TableLayout): SectionItem {
  return { id: table.id, number: '1.1', label: 'figure', caption: table.title, footnote: null, chart: table.drawn[0]?.form ?? null, table: true, width: 'full', gap: null, layout }
}

it('leaves an unprinted column out of the drawn table and the bars', () => {
  const columns = [
    { key: 'score', label: 'Climate change', short_label: 'Climate change', unit: 'kg CO2-Eq', separate: false },
    { key: 'share', label: 'Direct share', short_label: 'Direct share', unit: '%', separate: false },
  ]
  const rows = [
    { key: 'a', label: 'Electricity', cells: [3.2, 76.9], printed: ['3.20', '76.9 %'], terms: [null, null], unit: null, method_id: null, family: null, separate: false },
    { key: 'b', label: 'Steel', cells: [0.8, 23.1], printed: ['0.800', '23.1 %'], terms: [null, null], unit: null, method_id: null, family: null, separate: false },
  ]
  const bars: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [{ heading: '', scale: { low: 0, high: 3.2, zero: 0, ticks: [] }, bars: rows.map((row, at) => ({ key: row.key, label: row.label, start: 0, end: at === 0 ? 1 : 0.25, credit: false, printed: row.printed[0], share: '' })), separate: [] }],
    total: '4.00',
  }
  const table = tableBlock(columns, rows, ['share'], [bars])
  const layout: TableLayout = { transposed: false, wide: false, parts: [[0]] }
  renderAt('/', <ReportItem item={itemOf(table, layout)} block={table} reportId="r" opening={false} captions={{}} figures={[]} words={WORDS} editing={false} />)
  expect(screen.getByRole('columnheader', { name: /Climate change/ })).toBeInTheDocument()
  expect(screen.queryByRole('columnheader', { name: /Direct share/ })).toBeNull()
  expect(screen.queryByText('76.9 %')).toBeNull()
  expect(screen.queryByText('23.1 %')).toBeNull()
  expect(document.querySelectorAll('.chart-share')).toHaveLength(0)
})

it('leaves an unprinted column out of the transposed comparison layout too', () => {
  const columns = [
    { key: 'm1', label: 'Climate change', short_label: 'GWP100', unit: 'kg CO2-Eq', separate: false },
    { key: 'm2', label: 'Water use', short_label: 'Water', unit: null, separate: false },
  ]
  const rows = [
    { key: 'base', label: 'Base', cells: [2.5, 9.0], printed: ['2.50', '9.00'], terms: [null, null], unit: null, method_id: null, family: null, separate: false },
    { key: 'other', label: 'Other', cells: [1.5, 8.0], printed: ['1.50', '8.00'], terms: [null, null], unit: null, method_id: null, family: null, separate: false },
  ]
  const table = tableBlock(columns, rows, ['m2'], [])
  table.kind = 'comparison_matrix'
  const layout: TableLayout = { transposed: true, wide: false, parts: [[0]] }
  renderAt('/', <ReportItem item={itemOf(table, layout)} block={table} reportId="r" opening={false} captions={{}} figures={[]} words={WORDS} editing={false} />)
  expect(Array.from(document.querySelectorAll('thead th'), (cell) => cell.textContent)).toEqual(['Base', 'Other'])
  expect(Array.from(document.querySelectorAll('tbody th'), (cell) => cell.textContent)).toEqual(['GWP100kg CO2-Eq'])
  expect(screen.getByText('2.50')).toBeInTheDocument()
  expect(screen.queryByText('9.00')).toBeNull()
  expect(screen.queryByText('8.00')).toBeNull()
})

it('draws a tiny nonzero bar with the minimum-width class and draws none for zero', () => {
  const chart: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [{
      heading: '',
      scale: { low: 0, high: 1, zero: 0, ticks: [] },
      bars: [
        { key: 'tiny', label: 'Tiny', start: 0, end: 0.0001, credit: false, printed: '2.852e-5', share: '' },
        { key: 'zero', label: 'Zero', start: 0, end: 0, credit: false, printed: '0', share: '' },
      ],
      separate: [],
    }],
    total: '2.852e-5',
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', { name: 'Tiny: 2.852e-5; Zero: 0; Total: 2.852e-5' })
  const marks = image.querySelectorAll('.chart-mark')
  expect(marks).toHaveLength(1)
  expect(marks[0]).toHaveClass('bar-min')
  const labels = image.querySelectorAll('.chart-label')
  expect(labels[0].parentElement?.querySelector('.chart-mark')).not.toBeNull()
  expect(labels[1].parentElement?.querySelector('.chart-mark')).toBeNull()
})

it('draws the steps of a difference as horizontal marks at their places between the two ends, with their figures as text', () => {
  const chart: StepsChart = {
    form: 'steps',
    scale: { low: 4, high: 5, zero: null, ticks: [{ at: 0, printed: '4' }, { at: 0.5, printed: '4.5' }, { at: 1, printed: '5' }] },
    base: { at: 0.2, printed: '4.00' },
    other: { at: 0.3, printed: '4.20' },
    base_label: 'Base case',
    other_label: 'Low-grade case',
    steps: [
      { key: 'mine', label: 'Mining', start: 0.2, end: 0.5, rises: true, printed: '+0.60', running: '4.60' },
      { key: 'cut', label: 'Cutting', start: 0.5, end: 0.5, rises: false, printed: '0', running: '4.60' },
      { key: 'elec', label: 'Electricity', start: 0.5, end: 0.3, rises: false, printed: '−0.40', running: '4.20' },
    ],
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', { name: 'Base case: 4.00; Mining: Change +0.60, Running total 4.60; Cutting: Change 0, Running total 4.60; Electricity: Change −0.40, Running total 4.20; Low-grade case: 4.20' })
  const grid = image.querySelector('.chart-steps-grid') as HTMLElement
  expect(grid.parentElement).toBe(image)
  expect(grid.className).not.toMatch(/gap-|items-center/)
  const heads = Array.from(grid.querySelectorAll('.chart-head'), (head) => head.textContent)
  expect(heads).toEqual(['Stage', '', 'Change', 'Running total'])
  const labels = Array.from(grid.querySelectorAll('.chart-label'), (label) => label.textContent)
  expect(labels).toEqual(['Base case', 'Mining', 'Cutting', 'Electricity', 'Low-grade case'])
  for (const label of grid.querySelectorAll('.chart-label')) expect(label).toHaveClass('chart-cell')
  for (const figure of grid.querySelectorAll('.chart-change, .chart-running')) expect(figure).toHaveClass('chart-cell', 'chart-cell-figure')
  const rows = Array.from(grid.querySelectorAll('.chart-label'), (label) => label.parentElement as HTMLElement)
  expect((grid.children[0] as HTMLElement).children).toHaveLength(4)
  for (const row of rows) expect(row.style.display).toBe('contents')
  for (const row of rows) expect(row.children).toHaveLength(4)
  expect(rows[0].children[2].textContent).toBe('')
  expect(rows[4].children[2].textContent).toBe('')
  for (const plot of grid.querySelectorAll('.chart-plot')) expect(plot).toHaveClass('chart-plot-cell')
  for (const cell of grid.querySelectorAll('*')) expect((cell as HTMLElement).style.gridRow).toBe('')
  const mineLabel = grid.querySelectorAll('.chart-label')[1] as HTMLElement
  const mineRow = mineLabel.parentElement as HTMLElement
  const minePlot = mineRow.querySelector('.chart-plot') as HTMLElement
  const mineBar = minePlot.querySelector('.chart-mark') as HTMLElement
  expect(mineBar).toHaveClass('chart-step', 'chart-rise')
  expect(mineBar).toHaveStyle({ left: '20%', width: '30%' })
  expect(mineBar.parentElement).toBe(minePlot)
  expect(minePlot.parentElement).toBe(mineRow)
  expect(mineRow).toHaveTextContent('+0.60')
  expect(mineRow).toHaveTextContent('4.60')
  const elecRow = (grid.querySelectorAll('.chart-label')[3] as HTMLElement).parentElement as HTMLElement
  const elecBar = elecRow.querySelector('.chart-mark') as HTMLElement
  expect(elecBar).toHaveClass('chart-step', 'chart-credit')
  expect(elecBar).toHaveStyle({ left: '30%', width: '20%' })
  const cutRow = (grid.querySelectorAll('.chart-label')[2] as HTMLElement).parentElement as HTMLElement
  expect(cutRow.querySelector('.chart-step')).toBeNull()
  const zero = cutRow.querySelector('.chart-step-zero') as HTMLElement
  expect(zero).toHaveStyle({ left: '50%' })
  expect(zero.parentElement).toBe(cutRow.querySelector('.chart-plot'))
  const baseRow = rows[0]
  for (const cell of Array.from(baseRow.children)) expect(cell).toHaveClass('chart-base-cell')
  const baseMark = baseRow.querySelector('.chart-marker') as HTMLElement
  expect(baseMark).toHaveStyle({ left: '20%' })
  expect(baseMark.parentElement).toBe(baseRow.querySelector('.chart-plot'))
  expect(baseRow).toHaveTextContent('4.00')
  const otherRow = rows[4]
  const otherMark = otherRow.querySelector('.chart-marker') as HTMLElement
  expect(otherMark).toHaveStyle({ left: '30%' })
  expect(otherRow).toHaveTextContent('4.20')
})

it('draws a waterfall with vertical marks at the answer fractions and, as its rows form, the same marks across', () => {
  const chart: WaterfallChart = {
    form: 'waterfall',
    scale: { low: 4, high: 6, zero: null, ticks: [{ at: 0, printed: '4' }, { at: 0.5, printed: '5' }, { at: 1, printed: '6' }] },
    base: { at: 0.1, printed: '4.00' },
    other: { at: 0.9, printed: '5.00' },
    base_label: 'Base case',
    other_label: 'Low-grade case',
    steps: [
      { key: 'mine', label: 'Mining', start: 0.1, end: 0.4, rises: true, printed: '+0.60', running: '4.60' },
      { key: 'elec', label: 'Electricity', start: 0.4, end: 0.9, rises: true, printed: '+0.40', running: '5.00' },
      { key: 'cut', label: 'Cutting', start: 0.9, end: 0.7, rises: false, printed: '−0.10', running: '4.90' },
    ],
    lines: {
      'Base case': ['Base', 'case'],
      'Low-grade case': ['Low-grade', 'case'],
      Mining: ['Mining'],
      Electricity: ['Electricity'],
      Cutting: ['Cutting'],
    },
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', { name: 'Base case: 4.00; Mining: Change +0.60, Running total 4.60; Electricity: Change +0.40, Running total 5.00; Cutting: Change −0.10, Running total 4.90; Low-grade case: 5.00' })
  const wide = image.querySelector('.chart-waterfall-wide') as HTMLElement
  expect(wide).toBeInTheDocument()
  const grid = wide.querySelector('.chart-waterfall-grid') as HTMLElement
  expect(grid.style.gridTemplateColumns).toBe('repeat(5, minmax(0, 1fr))')
  const bars = Array.from(wide.querySelectorAll('.chart-waterfall-step'))
  expect(bars).toHaveLength(3)
  expect(bars[0]).toHaveStyle({ bottom: '10%', height: '30%' })
  expect(bars[0]).toHaveClass('chart-rise')
  expect(bars[1]).toHaveStyle({ bottom: '40%', height: '50%' })
  expect(bars[2]).toHaveClass('chart-credit')
  expect(bars[2]).toHaveStyle({ bottom: '70%', height: '20%' })
  const plots = Array.from(wide.querySelectorAll('.chart-waterfall-plot'))
  expect(plots).toHaveLength(5)
  const inners = Array.from(plots, (plot) => plot.querySelector('.chart-waterfall-inner') as HTMLElement)
  expect(inners).toHaveLength(5)
  for (const inner of inners) expect(inner).toHaveClass('chart-waterfall-inner', 'absolute', 'inset-x-0', 'top-5', 'bottom-5')
  expect(bars[0].parentElement).toBe(inners[1])
  const figureEls = Array.from(wide.querySelectorAll('.chart-waterfall-figure')) as HTMLElement[]
  const figures = figureEls.map((figure) => figure.textContent)
  expect(figures).toEqual(['4.00', '+0.60', '+0.40', '−0.10', '5.00'])
  for (const figure of figureEls) expect(figure.parentElement).toHaveClass('chart-waterfall-inner')
  expect(figureEls[0]).toHaveStyle({ bottom: 'calc(10% + 8px)' })
  expect(figureEls[1]).toHaveStyle({ bottom: 'calc(40% + 4px)' })
  expect(figureEls[2]).toHaveStyle({ bottom: 'calc(90% + 4px)' })
  expect(figureEls[3]).toHaveStyle({ top: 'calc(100% - 70% + 4px)' })
  expect(figureEls[3].style.bottom).toBe('')
  expect(figureEls[4]).toHaveStyle({ bottom: 'calc(90% + 8px)' })
  const ends = Array.from(wide.querySelectorAll('.chart-waterfall-end'))
  expect(ends).toHaveLength(2)
  expect(ends[0]).toHaveStyle({ bottom: '10%' })
  expect(ends[0].parentElement).toBe(inners[0])
  expect(ends[1]).toHaveStyle({ bottom: '90%' })
  expect(ends[1].parentElement).toBe(inners[4])
  const connectors = Array.from(wide.querySelectorAll('.chart-connector')) as HTMLElement[]
  expect(connectors).toHaveLength(4)
  expect(connectors[0]).toHaveStyle({ left: '50%', right: '-20%', bottom: '10%' })
  expect(connectors[1]).toHaveStyle({ left: '80%', right: '-20%', bottom: '40%' })
  expect(connectors[2]).toHaveStyle({ left: '80%', right: '-20%', bottom: '90%' })
  expect(connectors[3]).toHaveStyle({ left: '80%', right: '-50%', bottom: '70%' })
  const lines = Array.from(wide.querySelectorAll('.chart-waterfall-label-line'), (line) => line.textContent)
  expect(lines).toEqual(['Base', 'case', 'Mining', 'Electricity', 'Cutting', 'Low-grade', 'case'])
  const rows = image.querySelector('.chart-waterfall-rows') as HTMLElement
  expect(rows).toBeInTheDocument()
  const rowLabels = Array.from(rows.querySelectorAll('.chart-label'), (label) => label.textContent)
  expect(rowLabels).toEqual(['Base case', 'Mining', 'Electricity', 'Cutting', 'Low-grade case'])
  const narrowBar = rows.querySelectorAll('.chart-step')[0] as HTMLElement
  expect(narrowBar).toHaveStyle({ left: '10%', width: '30%' })
  expect(narrowBar.parentElement).toBe(rows.querySelectorAll('.chart-plot')[1])
})

it('prints a running total in Steps and in the waterfall rows form', () => {
  const step = { key: 'mine', label: 'Mining', start: 0.2, end: 0.5, rises: true, printed: '+0.60', running: '4.60' }
  const steps: StepsChart = {
    form: 'steps',
    scale: { low: 4, high: 5, zero: null, ticks: [] },
    base: { at: 0.2, printed: '4.00' },
    other: { at: 0.5, printed: '4.60' },
    base_label: 'Base case',
    other_label: 'Other case',
    steps: [step],
  }
  const waterfall: WaterfallChart = {
    form: 'waterfall',
    scale: steps.scale,
    base: steps.base,
    other: steps.other,
    base_label: 'Base case',
    other_label: 'Other case',
    steps: [step],
    lines: { 'Base case': ['Base case'], 'Other case': ['Other case'], Mining: ['Mining'] },
  }
  renderAt('/', <div><Chart chart={steps} words={WORDS} /><Chart chart={waterfall} words={WORDS} /></div>)
  const stepsRunning = document.querySelectorAll('.chart-steps-grid .chart-running')[1] as HTMLElement
  expect(stepsRunning).toHaveTextContent('4.60')
  const waterfallRunning = document.querySelectorAll('.chart-waterfall-rows .chart-steps-grid .chart-running')[1] as HTMLElement
  expect(waterfallRunning).toHaveTextContent('4.60')
})


it('draws a comparison as points at their places with the base square, each band its own mark and every figure as text', () => {
  const chart: PointsChart = {
    form: 'points',
    panels: [
      {
        heading: 'Climate change',
        unit: 'kg CO2-Eq',
        scale: { low: 3, high: 6, zero: null, ticks: [{ at: 0, printed: '3' }, { at: 0.5, printed: '4.5' }, { at: 1, printed: '6' }] },
        base_at: 0.2,
        bands: [
          {
            title: '',
            note: '',
            mark: 'dot',
            points: [
              { key: 'alpha', label: 'Alpha', at: 0.5, base: false, printed: '4.50', change: '+12.5 %' },
              { key: 'base', label: 'Base case', at: 0.2, base: true, printed: '3.80', change: '' },
              { key: 'unread', label: 'Unread case', at: null, base: false, printed: 'not read', change: '' },
            ],
          },
          {
            title: 'Contracts',
            note: 'Same scale',
            mark: 'diamond',
            points: [{ key: 'beta', label: 'Beta', at: 0.8, base: false, printed: '5.20', change: '+36.8 %' }],
          },
          {
            title: 'Other',
            note: '',
            mark: 'triangle',
            points: [{ key: 'gamma', label: 'Gamma', at: 0.05, base: false, printed: '3.15', change: '−17.1 %' }],
          },
        ],
      },
    ],
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', {
    name: 'Climate change kg CO2-Eq: Alpha: 4.50, +12.5 %; Base case: 3.80, Base; Unread case: not read; Contracts — Same scale: Beta: 5.20, +36.8 %; Other: Gamma: 3.15, −17.1 %',
  })
  expect(screen.getByText('Climate change')).toBeInTheDocument()
  const grid = image.querySelector('.chart-points-grid') as HTMLElement
  expect(grid.closest('[role="img"]')).toBe(image)
  expect(grid.className).not.toMatch(/gap-|items-center/)
  const heads = Array.from(grid.querySelectorAll('.chart-head'), (head) => head.textContent)
  expect(heads).toEqual(['Case', 'kg CO2-Eq', 'Change'])
  const ticks = Array.from(grid.querySelectorAll('.chart-axis .chart-tick'), (tick) => tick.textContent)
  expect(ticks).toEqual(['3', '4.5', '6'])
  const tickEls = Array.from(grid.querySelectorAll('.chart-axis .chart-tick')) as HTMLElement[]
  expect(tickEls[1]).toHaveStyle({ left: '50%' })
  const labels = Array.from(grid.querySelectorAll('.chart-label'), (label) => label.textContent)
  expect(labels).toEqual(['Alpha', 'Base case', 'Unread case', 'Beta', 'Gamma'])
  const rows = Array.from(grid.querySelectorAll('.chart-label'), (label) => label.parentElement as HTMLElement)
  expect((grid.children[0] as HTMLElement).children).toHaveLength(4)
  for (const row of rows) expect(row.style.display).toBe('contents')
  for (const row of rows) expect(row.children).toHaveLength(4)
  for (const plot of grid.querySelectorAll('.chart-plot')) expect(plot).toHaveClass('chart-plot-cell')
  for (const cell of grid.querySelectorAll('*')) expect((cell as HTMLElement).style.gridRow).toBe('')
  const bandHeads = Array.from(grid.querySelectorAll('.chart-band'))
  expect(bandHeads).toHaveLength(2)
  expect(bandHeads[0]).toHaveStyle({ gridColumn: '1 / -1' })
  expect(bandHeads[0]).toHaveTextContent('Contracts')
  expect(bandHeads[0]).toHaveTextContent('Same scale')
  expect(bandHeads[0].querySelector('.chart-plot')).toBeNull()
  const alphaRow = rows[0]
  const alphaPlot = alphaRow.querySelector('.chart-plot') as HTMLElement
  const alphaMark = alphaPlot.querySelector('.chart-mark') as HTMLElement
  expect(alphaMark).toHaveClass('chart-mark-dot')
  expect(alphaMark).toHaveStyle({ left: '50%' })
  expect(alphaMark).toHaveClass('top-1/2', '-translate-y-1/2', '-translate-x-1/2')
  expect(alphaPlot.querySelector('.chart-point-line')).toHaveStyle({ left: '20%', width: '30%' })
  expect(alphaRow).toHaveTextContent('4.50')
  expect(alphaRow).toHaveTextContent('+12.5 %')
  const baseRow = rows[1]
  const baseMark = baseRow.querySelector('.chart-mark') as HTMLElement
  expect(baseMark).toHaveClass('chart-mark-square')
  expect(baseMark).toHaveStyle({ left: '20%' })
  expect(baseRow).toHaveTextContent('Base')
  for (const cell of Array.from(baseRow.children)) expect(cell).toHaveClass('chart-base-cell')
  const unreadRow = rows[2]
  expect(unreadRow.querySelector('.chart-mark')).toBeNull()
  expect(unreadRow).toHaveTextContent('not read')
  expect(unreadRow.children).toHaveLength(4)
  expect(unreadRow.children[3].textContent).toBe('')
  const betaRow = rows[3]
  expect(betaRow.querySelector('.chart-mark')).toHaveClass('chart-mark-diamond')
  const gammaRow = rows[4]
  expect(gammaRow.querySelector('.chart-mark')).toHaveClass('chart-mark-triangle')
  const baseLine = alphaPlot.querySelector('.chart-base-line') as HTMLElement
  expect(baseLine).toHaveStyle({ left: '20%' })
  const gridLines = Array.from(alphaPlot.querySelectorAll('.chart-grid-line')) as HTMLElement[]
  expect(gridLines).toHaveLength(3)
  expect(gridLines.map((line) => line.style.left)).toEqual(['0%', '50%', '100%'])
})

it('draws the line from the base to a point only where a change is printed', () => {
  const chart: PointsChart = {
    form: 'points',
    panels: [{
      heading: '',
      unit: 'kg CO2-Eq',
      scale: { low: 3, high: 6, zero: null, ticks: [] },
      base_at: 0.2,
      bands: [{
        title: '',
        note: '',
        mark: 'dot',
        points: [
          { key: 'compared', label: 'Compared', at: 0.5, base: false, printed: '4.50', change: '+12.5 %' },
          { key: 'other', label: 'Other', at: 0.8, base: false, printed: '5.20', change: '' },
        ],
      }],
    }],
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const rows = Array.from(document.querySelectorAll('.chart-label')).map((label) => label.parentElement as HTMLElement)
  const comparedRow = rows.find((row) => row.querySelector('.chart-label')?.textContent === 'Compared') as HTMLElement
  const otherRow = rows.find((row) => row.querySelector('.chart-label')?.textContent === 'Other') as HTMLElement
  expect(comparedRow.querySelector('.chart-point-line')).not.toBeNull()
  expect(otherRow.querySelector('.chart-point-line')).toBeNull()
})

function distributionOf(reportedAt: number): DistributionChart {
  const panel = {
    heading: 'Climate change',
    scale: { low: 3.6, high: 6.6, zero: null, ticks: [{ at: 0, printed: '3.6' }, { at: 0.5, printed: '5.1' }, { at: 1, printed: '6.6' }] },
    bins: [[0, 0.1, 0], [0.1, 0.2, 0.2], [0.2, 0.3, 0.4], [0.3, 0.4, 1], [0.4, 0.5, 0.6]] as [number, number, number][],
    counts: [{ at: 0, printed: '0' }, { at: 0.5, printed: '50' }, { at: 1, printed: '100' }],
    median: { at: 0.55, printed: '5.25' },
    low: { at: 0.2, printed: '4.20' },
    high: { at: 0.8, printed: '5.90' },
    reported: { at: reportedAt, printed: '5.26' },
    note: 'Frequency per bin of 0,1 kg CO2-Eq. 33,8 % of the draws fall below the reported value.',
  }
  return { form: 'distribution', panels: [panel] }
}

it('draws a distribution with its bins, band, median and reported lines at their places, two lines for labels that would meet, and the note under it', () => {
  const chart = distributionOf(0.555)
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const image = screen.getByRole('img', {
    name: 'Climate change: Median 5.25; 4.20 – 5.90 · central 95 %; Reported 5.26; Frequency per bin of 0,1 kg CO2-Eq. 33,8 % of the draws fall below the reported value.',
  })
  const grid = image.querySelector('.chart-distribution-grid') as HTMLElement
  expect(grid.closest('[role="img"]')).toBe(image)
  expect(within(image).getByText('Climate change')).toBeInTheDocument()
  const low = grid.querySelector('.chart-band-low') as HTMLElement
  const central = grid.querySelector('.chart-band-central') as HTMLElement
  const high = grid.querySelector('.chart-band-high') as HTMLElement
  expect(low.textContent).toBe('4.20')
  expect(central.textContent).toBe('central 95 %')
  expect(high.textContent).toBe('5.90')
  const band = grid.querySelector('.chart-band-mark') as HTMLElement
  expect(band).toHaveStyle({ left: '20%', width: '60%' })
  expect(band.querySelectorAll('.chart-band-end')).toHaveLength(2)
  expect(band.closest('.chart-distribution-plot')).toBeNull()
  const medianLabel = grid.querySelector('.chart-median-label') as HTMLElement
  const reportedLabel = grid.querySelector('.chart-reported-label') as HTMLElement
  expect(medianLabel.textContent).toBe('Median 5.25')
  expect(reportedLabel.textContent).toBe('Reported 5.26')
  expect(medianLabel).toHaveStyle({ left: '55%' })
  expect(reportedLabel).toHaveStyle({ left: '55.5%' })
  expect(reportedLabel.style.top).toBe('1.5rem')
  expect(medianLabel.style.top).toBe('2.5rem')
  const plot = grid.querySelector('.chart-distribution-plot') as HTMLElement
  const bins = Array.from(plot.querySelectorAll('.chart-bin')) as HTMLElement[]
  expect(bins).toHaveLength(4)
  expect(bins[0]).not.toHaveClass('rounded-t-sm')
  expect(bins[0]).toHaveStyle({ left: '10%', width: '10%', height: '20%' })
  expect(bins[1]).toHaveStyle({ left: '20%', width: '10%', height: '40%' })
  expect(bins[2]).toHaveStyle({ left: '30%', width: '10%', height: '100%' })
  for (const bin of bins) expect(bin.parentElement).toBe(plot)
  const median = plot.querySelector('.chart-median') as HTMLElement
  const reported = plot.querySelector('.chart-reported') as HTMLElement
  expect(median).toHaveStyle({ left: '55%' })
  expect(median).toHaveClass('top-0', 'bottom-0')
  expect(reported).toHaveStyle({ left: '55.5%' })
  expect(reported).toHaveClass('border-dashed', 'top-0', 'bottom-0')
  const countTicks = Array.from(grid.querySelectorAll('.chart-count-tick')) as HTMLElement[]
  expect(grid.querySelector('.chart-count-column')).not.toHaveClass('overflow-hidden')
  expect(countTicks.map((tick) => tick.textContent)).toEqual(['0', '50', '100'])
  expect(countTicks.map((tick) => tick.style.bottom)).toEqual(['0%', '50%', '100%'])
  const countLines = Array.from(plot.querySelectorAll('.chart-count-line')) as HTMLElement[]
  expect(countLines).toHaveLength(3)
  expect(countLines.map((line) => line.style.bottom)).toEqual(['0%', '50%', '100%'])
  const axisTicks = Array.from(grid.querySelectorAll('.chart-distribution-axis .chart-tick')) as HTMLElement[]
  expect(axisTicks.map((tick) => tick.textContent)).toEqual(['3.6', '5.1', '6.6'])
  expect(axisTicks[1]).toHaveStyle({ left: '50%' })
  expect(within(image).getByText(chart.panels[0].note)).toBeInTheDocument()
  expect(grid.querySelector('.chart-band-separate')).toBeInTheDocument()
  expect(grid.querySelector('.chart-band-one')).toBeInTheDocument()
  for (const cell of grid.querySelectorAll('*')) expect((cell as HTMLElement).style.gridRow).toBe('')
})

it('keeps the median and reported labels on one line when they would not meet', () => {
  const chart = distributionOf(0.95)
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const medianLabel = document.querySelector('.chart-median-label') as HTMLElement
  const reportedLabel = document.querySelector('.chart-reported-label') as HTMLElement
  expect(reportedLabel.style.top).toBe('1.5rem')
  expect(medianLabel.style.top).toBe('1.5rem')
})

it('places a label at 1 ending there, draws one band label when the band is narrow, and both forms when it is wide', () => {
  const narrow = distributionOf(1)
  narrow.panels[0].low = { at: 0.4, printed: '4.20' }
  narrow.panels[0].high = { at: 0.6, printed: '5.90' }
  const narrowView = renderAt('/', <Chart chart={narrow} words={WORDS} />)
  const reported = document.querySelector('.chart-reported-label') as HTMLElement
  expect(reported).toHaveStyle({ left: '100%', transform: 'translateX(-100%)' })
  const one = document.querySelector('.chart-band-one') as HTMLElement
  expect(one).toHaveTextContent('4.20 – 5.90 · central 95 %')
  expect(one).toHaveClass('chart-band-alone')
  expect(one).toHaveStyle({ left: '50%', transform: 'translateX(-50%)' })
  expect(document.querySelector('.chart-band-separate')).toBeNull()
  expect(document.querySelector('.chart-band-low')).toBeNull()
  expect(document.querySelector('.chart-band-high')).toBeNull()
  expect(document.querySelector('.chart-band-central')).toBeNull()
  expect(document.querySelector('.chart-band-mark')).toBeInTheDocument()
  expect(document.querySelectorAll('.chart-band-mark .chart-band-end')).toHaveLength(2)
  narrowView.unmount()
  const wide = distributionOf(0.95)
  renderAt('/', <Chart chart={wide} words={WORDS} />)
  expect(document.querySelectorAll('.chart-band-separate')).toHaveLength(1)
  expect(document.querySelectorAll('.chart-band-one')).toHaveLength(1)
  expect(document.querySelectorAll('.chart-band-low')).toHaveLength(1)
  expect(document.querySelectorAll('.chart-band-high')).toHaveLength(1)
  expect(document.querySelectorAll('.chart-band-central')).toHaveLength(1)
  expect(document.querySelectorAll('.chart-band-mark')).toHaveLength(1)
  expect(document.querySelectorAll('.chart-band-mark .chart-band-end')).toHaveLength(2)
})

it('centres a tick figure over its mark in the middle and shifts it at the ends', () => {
  const chart: IntervalChart = {
    form: 'interval',
    scale: { low: 0, high: 1, zero: null, ticks: [{ at: 0, printed: '0' }, { at: 0.5, printed: '1' }, { at: 0.99, printed: '2' }, { at: 1, printed: '3' }] },
    rows: [],
    heads: ['a', 'b', 'c', 'd'],
    unit: null,
  }
  renderAt('/', <Chart chart={chart} words={WORDS} />)
  const figures = Array.from(document.querySelectorAll('.chart-interval-axis .chart-tick-figure')) as HTMLElement[]
  expect(figures[0]).toHaveStyle({ transform: 'translateX(0%)' })
  expect(figures[1]).toHaveStyle({ transform: 'translateX(-50%)' })
  expect(figures[2]).toHaveStyle({ transform: 'translateX(-99%)' })
  expect(figures[3]).toHaveStyle({ transform: 'translateX(-100%)' })
})

it('passes axe with every chart form drawn', async () => {
  const bars: BarsChart = {
    form: 'bars',
    ring: null,
    panels: [{ heading: '', scale: { low: 0, high: 1, zero: 0, ticks: [] }, bars: [{ key: 'one', label: 'One', start: 0, end: 1, credit: false, printed: '1.00', share: '' }], separate: [] }],
    total: '1.00',
  }
  const interval: IntervalChart = {
    form: 'interval',
    scale: { low: 0, high: 1, zero: null, ticks: [{ at: 0, printed: '0' }, { at: 1, printed: '1' }] },
    rows: [{ key: 'climate', label: 'Climate change', low: 0.2, mid: 0.5, high: 0.8, printed: ['0.50', '0.20', '0.80', '100'] }],
    heads: ['median head', 'low head', 'high head', 'draws head'],
    unit: 'kg CO2-Eq',
  }
  const steps: StepsChart = {
    form: 'steps',
    scale: { low: 0, high: 1, zero: null, ticks: [] },
    base: { at: 0.2, printed: '4.00' },
    other: { at: 0.6, printed: '4.40' },
    base_label: 'Base case',
    other_label: 'Other case',
    steps: [{ key: 'mine', label: 'Mining', start: 0.2, end: 0.6, rises: true, printed: '+0.40', running: '4.40' }],
  }
  const waterfall: WaterfallChart = {
    form: 'waterfall',
    scale: { low: 0, high: 1, zero: null, ticks: [] },
    base: { at: 0.2, printed: '4.00' },
    other: { at: 0.6, printed: '4.40' },
    base_label: 'Base case',
    other_label: 'Other case',
    steps: [{ key: 'mine', label: 'Mining', start: 0.2, end: 0.6, rises: true, printed: '+0.40', running: '4.40' }],
    lines: { 'Base case': ['Base case'], 'Other case': ['Other case'], Mining: ['Mining'] },
  }
  const points: PointsChart = {
    form: 'points',
    panels: [{
      heading: '', unit: 'kg CO2-Eq', scale: { low: 0, high: 1, zero: null, ticks: [{ at: 0, printed: '0' }, { at: 1, printed: '1' }] }, base_at: 0.2,
      bands: [{ title: 'Cases', note: 'Same scale', mark: 'diamond', points: [
        { key: 'base', label: 'Base case', at: 0.2, base: true, printed: '4.00', change: '' },
        { key: 'other', label: 'Other case', at: 0.6, base: false, printed: '4.40', change: '+10.0 %' },
      ] }],
    }],
  }
  const distribution = distributionOf(0.555)
  const { container } = renderAt('/', <div>{[bars, interval, steps, waterfall, points, distribution].map((chart, at) => <Chart key={at} chart={chart} words={WORDS} />)}</div>)
  await expectNoAxeViolations(container)
})

it('wraps a 200-letter name, draws 30 cases over two indicators, and draws 20 stages', () => {
  const long = 'word'.repeat(50)
  const cases = Array.from({ length: 30 }, (_, at) => ({
    key: 'case-' + at,
    label: at === 0 ? long : 'Case ' + at,
    at: at / 29,
    base: at === 0,
    printed: String(at),
    change: at === 0 ? '' : '+' + at + ' %',
  }))
  const points: PointsChart = {
    form: 'points',
    panels: [
      { heading: 'Climate change', unit: 'kg CO2-Eq', scale: { low: 0, high: 1, zero: null, ticks: [] }, base_at: 0, bands: [{ title: 'Cases', note: '', mark: 'dot', points: cases }] },
      { heading: 'Water use', unit: 'kg', scale: { low: 0, high: 1, zero: null, ticks: [] }, base_at: 0, bands: [{ title: 'Cases', note: '', mark: 'dot', points: cases }] },
    ],
  }
  const steps: StepsChart = {
    form: 'steps',
    scale: { low: 0, high: 20, zero: null, ticks: [] },
    base: { at: 0, printed: '0' },
    other: { at: 1, printed: '20' },
    base_label: 'Base',
    other_label: 'Other',
    steps: Array.from({ length: 20 }, (_, at) => ({
      key: 'stage-' + at,
      label: 'Stage ' + at,
      start: at / 20,
      end: (at + 1) / 20,
      rises: true,
      printed: '+1',
      running: String(at + 1),
    })),
  }
  renderAt('/', <div><Chart chart={points} words={WORDS} /><Chart chart={steps} words={WORDS} /></div>)
  expect(document.querySelectorAll('.chart-points-grid')).toHaveLength(2)
  expect(document.querySelectorAll('.chart-points-grid')[0].querySelectorAll('.chart-mark')).toHaveLength(30)
  const wrapped = screen.getAllByText(long)[0]
  expect(wrapped).toHaveClass('break-words')
  expect(wrapped).not.toHaveClass('[overflow-wrap:anywhere]')
  expect(wrapped).not.toHaveClass('truncate')
  expect(document.querySelectorAll('.chart-step')).toHaveLength(20)
})

it('throws naming a chart form it does not know', () => {
  const unknown = { form: 'sankey' } as unknown as ChartData
  expect(() => renderAt('/', <Chart chart={unknown} words={WORDS} />)).toThrow('the report draws no chart of form sankey')
})

it('computes no place by the size of a cell in the page chart or in the panel', () => {
  const charts = readFileSync(path.resolve(here, '../src/editors/reports/Charts.tsx'), 'utf8')
  const blocks = readFileSync(path.resolve(here, '../src/editors/reports/blocks.tsx'), 'utf8')
  const panel = readFileSync(path.resolve(here, '../../mcp/ecosemantic/mcp/panels/report.html'), 'utf8')
  for (const source of [charts, blocks, panel]) {
    expect(source).not.toContain('Math.abs')
    expect(source).not.toContain('Math.max')
  }
})

