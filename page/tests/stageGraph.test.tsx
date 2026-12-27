import { cleanup, screen, within } from '@testing-library/react'
import type { HydratedGraph, ReportAnswer } from '@/api/types'
import { ReportBody } from '@/editors/reports/blocks'
import { useWidth } from '@/window/useWidth'
import report from './fixtures/report.json'
import { renderAt } from './render'

vi.mock('@/window/useWidth', () => ({ useWidth: vi.fn() }))

const held = (report as unknown as ReportAnswer).value
const model = held.blocks.model as HydratedGraph

function box(key: string): HTMLElement {
  const found = document.querySelector<HTMLElement>('[data-stage="' + key + '"]')
  if (found === null) throw new Error('the drawing holds no box ' + key)
  return found
}

it('draws the roomy boxes and links from 640 px, with the supplied stages as a text alternative', () => {
  vi.mocked(useWidth).mockReturnValue(640)
  renderAt('/', <ReportBody report={held} />)
  const drawing = screen.getByRole('img', { name: 'Widget stages' })
  const graph = model.graph!
  const roomy = model.layout!.roomy!
  expect(graph.arrows.length).toBeGreaterThan(0)
  expect(drawing.querySelectorAll('[data-stage]')).toHaveLength(graph.nodes.length)
  expect(drawing).toHaveStyle({ height: roomy.height + 'pt' })
  for (const stage of roomy.stages) {
    const node = graph.nodes.find((one) => one.key === stage.key)!
    const drawn = box(stage.key)
    expect(drawn).toHaveStyle({ left: stage.x * 100 + '%', width: stage.width * 100 + '%', top: stage.y + 'pt', minHeight: stage.height + 'pt' })
    expect(within(drawn).getByText(stage.lines.join(' '))).toBeInTheDocument()
    expect(drawn.textContent).toContain(node.printed)
    expect(drawing).toHaveAccessibleDescription(expect.stringContaining(node.label))
  }
  expect(drawing).toHaveAccessibleDescription(/Supplies.*Assembly/)
  expect(drawing.querySelectorAll('svg')).toHaveLength(1)
  expect(drawing.querySelector('svg')).toHaveAttribute('preserveAspectRatio', 'none')
  const arrows = drawing.querySelectorAll('polyline')
  expect(arrows).toHaveLength(graph.arrows.length)
  expect(arrows[0]).toHaveAttribute('vector-effect', 'non-scaling-stroke')
  expect(drawing.querySelectorAll('polygon')).toHaveLength(graph.arrows.length)
  expect(screen.getByText(model.counts)).toBeInTheDocument()
  expect(screen.getByText(model.note)).toBeInTheDocument()
})

it('draws a pale box with a neutral border, its label centred above its figure, and a dashed border on a stage nobody named', () => {
  vi.mocked(useWidth).mockReturnValue(640)
  const unnamed: HydratedGraph = {
    ...model,
    graph: {
      ...model.graph!,
      nodes: model.graph!.nodes.map((node, at) => (at === 0 ? { ...node, named: false } : node)),
    },
  }
  renderAt('/', <ReportBody report={{ ...held, blocks: { ...held.blocks, model: unnamed } }} />)
  const first = box(unnamed.graph!.nodes[0].key)
  const second = box(unnamed.graph!.nodes[1].key)
  expect(first).toHaveClass('border', 'border-dashed', 'bg-muted', 'text-center')
  expect(first).not.toHaveClass('border-node-border')
  expect(second).toHaveClass('border', 'bg-muted', 'text-center')
  expect(second).not.toHaveClass('border-dashed')
  const figure = within(second).getByText(unnamed.graph!.nodes[1].printed)
  expect(figure).toHaveClass('text-xs', 'font-semibold', 'text-accent')
  const label = within(second).getByText(second.textContent!.replace(unnamed.graph!.nodes[1].printed, ''))
  expect(label).toHaveClass('text-[11px]', 'font-medium')
})

it.each([600, 1024])('lists the printed stages and supplies at %i px when narrow or listed by the server', (width) => {
  vi.mocked(useWidth).mockReturnValue(width)
  const block: HydratedGraph = width === 600 ? model : { ...model, layout: { form: 'listed', why: 'loop', roomy: null, close: null } }
  renderAt('/', <ReportBody report={{ ...held, blocks: { ...held.blocks, model: block } }} />)
  const list = screen.getByRole('list', { name: 'Widget stages' })
  expect(screen.queryByRole('img', { name: 'Widget stages' })).toBeNull()
  const rows = within(list).getAllByRole('listitem')
  expect(rows).toHaveLength(block.graph!.nodes.length)
  block.graph!.nodes.forEach((node, i) => {
    expect(rows[i]).toHaveTextContent(node.label)
    expect(rows[i].textContent).toContain(node.printed)
    if (block.supplies[node.key]) expect(rows[i]).toHaveTextContent('Supplies: ' + block.supplies[node.key])
  })
  expect(screen.getByText(model.counts)).toBeInTheDocument()
  expect(screen.getByText(model.note)).toBeInTheDocument()
})

it('prints a listed figure in the list and reads it to the screen reader while the box keeps printed', () => {
  const node = model.graph!.nodes[0]
  const separate = { ...node, separate: true, label: 'Frame production (outside the total)', printed: '−2.000', listed: '−2.000 kg CO2-Eq' }
  const block: HydratedGraph = { ...model, graph: { ...model.graph!, nodes: [separate, ...model.graph!.nodes.slice(1)] } }
  const answer = { ...held, blocks: { ...held.blocks, model: block } }
  vi.mocked(useWidth).mockReturnValue(640)
  renderAt('/', <ReportBody report={answer} />)
  expect(screen.getByRole('img', { name: 'Widget stages' })).toHaveAccessibleDescription(expect.stringContaining(separate.listed))
  expect(box(separate.key).textContent).toContain(separate.printed)
  expect(box(separate.key).textContent).not.toContain(separate.listed)
  cleanup()
  vi.mocked(useWidth).mockReturnValue(600)
  renderAt('/', <ReportBody report={answer} />)
  const list = screen.getByRole('list', { name: 'Widget stages' })
  const rows = within(list).getAllByRole('listitem')
  expect(rows[0]).toHaveTextContent(separate.listed)
})
