import { screen, within } from '@testing-library/react'
import type { HydratedGraph, HydratedHeadline, HydratedImage, HydratedReport, HydratedTable, ReportAnswer, SectionItem } from '@/api/types'
import { ReportBody } from '@/editors/reports/blocks'
import { useWidth } from '@/window/useWidth'
import report from './fixtures/report.json'
import { renderAt } from './render'

vi.mock('@/window/useWidth', () => ({ useWidth: vi.fn(() => 0) }))

afterEach(() => {
  vi.mocked(useWidth).mockReturnValue(0)
})

const held = (report as unknown as ReportAnswer).value

function opening(): HTMLElement {
  const found = document.getElementById('section-opening')
  if (found === null) throw new Error('the page drew no opening')
  return found
}

it('opens with the printed headline, its basis and the source facts before the first numbered section', () => {
  renderAt('/', <ReportBody report={held} />)
  const result = within(opening())
  const number = result.getByText('4.158')
  expect(number).toHaveClass('text-[3.5rem]', 'font-semibold')
  expect(result.getByText('kg CO2-Eq')).toHaveClass('text-xl')
  expect(result.getByText('per one finished widget')).toHaveClass('text-base', 'font-medium')
  expect(result.getByText('widget')).toHaveClass('text-sm')
  expect(result.getAllByText('gwp: Climate change')).toHaveLength(1)
  expect(result.getByText('Boundary')).toBeInTheDocument()
  expect(result.getByText('Cradle to gate')).toBeInTheDocument()
  expect(result.queryByText(/^Figure/)).toBeNull()
  expect(result.queryByText('gwp: Climate change · fixture')).toBeNull()
  const findings = screen.getByRole('heading', { name: '1 Findings' })
  expect(opening().compareDocumentPosition(findings) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

it('heads a block of the opening with its own title and puts the counts at the right of it', () => {
  renderAt('/', <ReportBody report={held} />)
  const title = within(opening()).getByRole('heading', { name: 'Carbon footprint' })
  expect(title).toHaveClass('text-base', 'font-semibold')
  const graph = within(opening()).getByRole('heading', { name: 'Widget stages' })
  const counts = within(opening()).getByText((held.blocks.model as { counts: string }).counts)
  expect(graph.parentElement).toHaveClass('flex-wrap', 'justify-between')
  expect(graph.parentElement).toContainElement(counts)
})

it('sets a rule with 1.5rem of air between the headline row and the graph', () => {
  renderAt('/', <ReportBody report={held} />)
  const rule = opening().querySelector('hr, [role="separator"]')
  expect(rule).not.toBeNull()
  expect(rule).toHaveClass('border-t')
  const headline = within(opening()).getByText('4.158')
  const graph = within(opening()).getByRole('list', { name: 'Widget stages' })
  expect(headline.compareDocumentPosition(rule!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(rule!.compareDocumentPosition(graph) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

it('reads the product image inside 18rem in its own proportions, with its alt and its credit', () => {
  renderAt('/', <ReportBody report={held} />)
  const image = screen.getByRole('img', { name: 'A red widget' })
  const record = held.document.images.photo
  expect(image).toHaveAttribute('src', '/api/reports/' + held.document.id + '/images/' + record.sha256)
  expect(image).toHaveAttribute('width', String(record.width))
  expect(image).toHaveAttribute('height', String(record.height))
  expect(image).toHaveClass('max-h-[18rem]', 'max-w-[18rem]', 'h-auto', 'w-auto')
  expect(within(opening()).getByRole('heading', { name: 'Finished widget' })).toHaveClass('text-base', 'font-semibold')
  expect(within(opening()).getByText('Fixture studio')).toHaveClass('text-muted-foreground')
})

it('leaves no grid cell, caption or credit for an image awaiting upload', () => {
  const photo: HydratedImage = { ...(held.blocks.photo as HydratedImage), awaiting: true, image: null }
  const value = { ...held, blocks: { ...held.blocks, photo } }
  renderAt('/', <ReportBody report={value} />)
  expect(screen.getByText('per one finished widget')).toBeInTheDocument()
  expect(document.querySelector('[data-block="photo"]')).toBeNull()
  expect(screen.queryByText('Finished widget')).toBeNull()
  expect(screen.queryByText('Fixture studio')).toBeNull()
})

it('names an untitled block of the opening by its caption without drawing it', () => {
  const blocks = { ...held.blocks, model: { ...held.blocks.model, title: '' } }
  const value: HydratedReport = { ...held, blocks }
  renderAt('/', <ReportBody report={value} />)
  expect(screen.getByRole('list', { name: 'Widget stages' })).toBeInTheDocument()
  expect(screen.queryByText('Widget stages')).toBeNull()
})

it('keeps the caption and the footnote of a table or a chart of the opening, with no number', () => {
  const found = (id: string): SectionItem => {
    const item = held.sections[0].items.find((one) => one.id === id)
    if (item === undefined) throw new Error('the fixture holds no block ' + id)
    return { ...item, number: null }
  }
  if (held.opening === null) throw new Error('the fixture holds no opening')
  const value: HydratedReport = {
    ...held,
    opening: { ...held.opening, items: [...held.opening.items, found('scores'), found('processes')] },
  }
  renderAt('/', <ReportBody report={value} />)
  const opened = within(opening())
  expect(opened.getByText('Scores of each source')).toBeInTheDocument()
  expect(opened.getByText('gwp \u00b7 fixture')).toBeInTheDocument()
  expect(opened.getByText('Climate change of widget, by process')).toBeInTheDocument()
  expect(opened.getByText('Total 4.16 kg CO2-Eq \u00b7 gwp: Climate change \u00b7 fixture')).toBeInTheDocument()
  expect(opened.queryByText(/^Table \d/)).toBeNull()
  expect(opened.queryByText(/^Figure \d/)).toBeNull()
})

it('draws the three deepest as other blocks are drawn, with their caption, number and footnote', () => {
  const items: SectionItem[] = [
    { id: 'result', number: null, label: null, caption: 'Carbon footprint of widget', footnote: 'gwp: Climate change · fixture', chart: null, table: false, width: 'full', gap: null, layout: null },
    { id: 'model', number: '1.1', label: 'figure', caption: 'Model by stage', footnote: 'gwp: Climate change · fixture', chart: null, table: false, width: 'full', gap: null, layout: null },
    { id: 'photo', number: null, label: null, caption: 'Finished widget', footnote: null, chart: null, table: false, width: 'full', gap: null, layout: null },
  ]
  const value: HydratedReport = {
    ...held,
    opening: null,
    sections: [{ id: 'results', number: '1', appendix: false, title: 'Results', description: '', items }],
  }
  renderAt('/', <ReportBody report={value} />)
  expect(screen.getByText('Carbon footprint of widget')).toBeInTheDocument()
  const figure = screen.getByText('Model by stage').closest('div') as HTMLElement
  expect(within(figure).getByText('Figure 1.1')).toBeInTheDocument()
  expect(within(figure).getByText((held.blocks.model as { counts: string }).counts)).toBeInTheDocument()
  expect(screen.getAllByText('gwp: Climate change · fixture')).toHaveLength(2)
  expect(screen.getByText('Finished widget')).toBeInTheDocument()
  expect(screen.getByText('Fixture studio')).toBeInTheDocument()
  expect(screen.getByRole('img', { name: 'A red widget' })).toBeInTheDocument()
})


it('prints the line of a headline naming a stage separate under what the result is per', () => {
  const value = structuredClone(held)
  const line = 'Outside the total: D (−2.00 kg CO2-Eq).'
  ;(value.blocks.result as HydratedHeadline).separate = line
  renderAt('/', <ReportBody report={value} />)
  const separate = within(opening()).getByText(line)
  expect(separate).toHaveClass('text-sm', 'text-muted-foreground')
  const per = within(opening()).getByText('per one finished widget')
  expect(per.compareDocumentPosition(separate) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})


it('dashes a stage separate, prints its words and reads them to the screen reader', () => {
  vi.mocked(useWidth).mockReturnValue(640)
  const value = structuredClone(held)
  const model = value.blocks.model as HydratedGraph
  const node = model.graph!.nodes[0]
  node.separate = true
  node.share = null
  node.label = 'Frame production (outside the total)'
  node.printed = '−2.000'
  model.layout!.roomy!.stages = model.layout!.roomy!.stages.map((stage) => (stage.key === node.key ? { ...stage, lines: [node.label] } : stage))
  model.layout!.close!.stages = model.layout!.close!.stages.map((stage) => (stage.key === node.key ? { ...stage, lines: [node.label] } : stage))
  renderAt('/', <ReportBody report={value} />)
  const drawing = screen.getByRole('img', { name: 'Widget stages' })
  const box = document.querySelector<HTMLElement>('[data-stage="' + node.key + '"]')
  expect(box).not.toBeNull()
  expect(box).toHaveClass('border-dashed')
  expect(box).toHaveTextContent(node.label)
  expect(box).toHaveTextContent(node.printed)
  expect(drawing).toHaveAccessibleDescription(expect.stringContaining('outside the total'))
})


it('draws a table row separate under a stronger rule', () => {
  const value = structuredClone(held)
  const table = value.blocks.scores as HydratedTable
  const row = structuredClone(table.rows[0])
  table.rows = [
    ...table.rows,
    { ...row, key: 'separate', label: 'D (outside the total)', cells: [-2.0], printed: ['−2.000'], terms: [null], separate: true },
  ]
  renderAt('/', <ReportBody report={value} />)
  const label = screen.getByText('D (outside the total)')
  const drawn = label.closest('tr')
  expect(drawn).toHaveClass('border-t-2')
  expect(within(drawn!).getByText('−2.000')).toBeInTheDocument()
})
