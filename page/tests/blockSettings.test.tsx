import { useState } from 'react'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { api } from '@/api/client'
import type {
  Answer,
  AttributionBlock,
  CitedFigure,
  ComparisonBlock,
  ContributionBlock,
  GateBlock,
  Holding,
  HydratedReport,
  KeyResultBlock,
  MethodListing,
  ModelGraphBlock,
  NamedGroup,
  ParameterSpace,
  ParameterTableBlock,
  ProductImageBlock,
  ReportAnswer,
  ReportBlock,
  RunState,
  SensitivityBlock,
  StageMatrixBlock,
} from '@/api/types'
import { BlockSettings } from '@/editors/reports/BlockSettings'
import { KindPicker } from '@/editors/reports/KindPicker'
import { useBlockDraft } from '@/editors/reports/drafts'
import { ProseEditingContext, useProseTarget, type ProseTarget } from '@/editors/reports/selection'
import { formatAgo } from '@/lib/format'
import parametersFixture from './fixtures/parameters.json'
import report from './fixtures/report.json'
import runsFixture from './fixtures/runs.json'
import searchMethods from './fixtures/search_methods.json'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: { ...original.api, searchMethods: vi.fn(), runs: vi.fn(), version: vi.fn(), holding: vi.fn(), parameters: vi.fn(), server: vi.fn(async () => server), uploadReportImage: vi.fn() },
  }
})

const held = report as unknown as ReportAnswer
const listed = held.value.document.groups.flatMap((group) => group.blocks)
const parametersAnswer = parametersFixture as unknown as Answer<ParameterSpace>

function holdsWith(stages: string[]): Holding {
  return { avoided: [], stages, only_avoided: [], avoided_in: [], unstaged: false }
}

function numbered(document: HydratedReport['document']): NamedGroup {
  const found = document.groups.find((group) => group.place === 'section')
  if (found === undefined) throw new Error('the recorded report holds no numbered group')
  return found
}

function blockOf<T extends ReportBlock>(id: string): T {
  const found = listed.find((block) => block.id === id)
  if (found === undefined) throw new Error('the fixture holds no block ' + id)
  return found as T
}

const comparison = blockOf<ComparisonBlock>('scores')
const contribution = blockOf<ContributionBlock>('processes')
const gate = blockOf<GateBlock>('gate')

function holding(block: ReportBlock): HydratedReport {
  const document = structuredClone(held.value.document)
  for (const group of document.groups) group.blocks = group.blocks.filter((one) => one.id !== block.id)
  numbered(document).blocks.push(block)
  return { ...held.value, document }
}

function Panel({ shown, block, onApply }: { shown: HydratedReport; block: ReportBlock; onApply: (block: ReportBlock) => void }) {
  const draft = useBlockDraft(shown.document, shown.seq, block, true)
  return <BlockSettings report={shown} draft={draft} onApply={onApply} />
}

function shows(block: ReportBlock, onApply: (block: ReportBlock) => void) {
  return renderAt('/', <Panel shown={holding(block)} block={block} onApply={onApply} />)
}

function showsWith(block: ReportBlock, aliases: string[], onApply: (block: ReportBlock) => void) {
  const source = held.value.sources[0]
  const shown = { ...holding(block), sources: aliases.map((alias) => ({ ...source, alias, label: alias })) }
  return renderAt('/', <Panel shown={shown} block={block} onApply={onApply} />)
}

function opens(name: string) {
  fireEvent.pointerDown(byLabel(name), { button: 0, ctrlKey: false })
}

function byLabel(name: string): HTMLElement {
  const found = screen.getAllByRole('button').find((button) => {
    const label = button.getAttribute('aria-label')
    const text = (button.textContent ?? '').trim()
    return label === name || (label ?? '').startsWith(name + ': ') || text === name
  })
  if (found === undefined) throw new Error('no button is named ' + name)
  return found
}

function TargetFigure({ figure }: { figure: CitedFigure }) {
  const target = useProseTarget()
  if (target === null) return null
  return (
    <button type="button" onMouseDown={(event) => event.preventDefault()} onClick={() => target.insert(figure)}>
      {figure.printed}
    </button>
  )
}

function FigurePanel({
  shown,
  block,
  figure,
  onApply,
}: {
  shown: HydratedReport
  block: ReportBlock
  figure: CitedFigure
  onApply: (block: ReportBlock) => void
}) {
  const draft = useBlockDraft(shown.document, shown.seq, block, true)
  const [target, setTarget] = useState<ProseTarget | null>(null)
  return (
    <ProseEditingContext.Provider value={{ target, hold: setTarget }}>
      <BlockSettings report={shown} draft={draft} onApply={onApply} />
      <TargetFigure figure={figure} />
    </ProseEditingContext.Provider>
  )
}

beforeEach(() => {
  vi.mocked(api.searchMethods).mockResolvedValue(searchMethods as unknown as MethodListing)
  vi.mocked(api.runs).mockResolvedValue(runsFixture as unknown as Answer<RunState[]>)
  vi.mocked(api.holding).mockResolvedValue(holdsWith(['A1-A3', 'C4']))
  vi.mocked(api.parameters).mockResolvedValue(parametersAnswer)
})

describe("a block's settings", () => {
  it('names the kind and shows the comparison by its sources and its indicator', () => {
    shows(comparison, vi.fn())
    expect(screen.getByText('Comparison table — sources × indicators')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sources' })).toHaveTextContent('widget')
    expect(screen.getByText('Climate change')).toBeInTheDocument()
  })

  it('appends an indicator a search finds and applies the block', async () => {
    const answer = structuredClone(searchMethods) as unknown as MethodListing
    answer.items.push({ ...answer.items[0], id: 'm_water', short_label: 'Water use', impact_method: 'awaret', indicator: 'AWARE' })
    vi.mocked(api.searchMethods).mockResolvedValue(answer)
    const applied = vi.fn()
    shows(comparison, applied)
    fireEvent.click(screen.getByRole('button', { name: 'Indicator' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Search the indicators'), { target: { value: 'water' } })
    fireEvent.click(await within(dialog).findByRole('button', { name: /Water use/ }))
    expect(screen.getByText('Water use')).toBeInTheDocument()
    expect(screen.queryByText('m_water')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledTimes(1)
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ method_ids: ['m_bff077f3bd', 'm_water'] }))
  })

  it('shows Depth and Nodes for a contribution split by path', () => {
    shows(contribution, vi.fn())
    expect(screen.queryByLabelText('Depth')).toBeNull()
    opens('Split by')
    fireEvent.click(screen.getByRole('menuitem', { name: 'path' }))
    expect(screen.getByLabelText('Depth')).toBeInTheDocument()
    expect(screen.getByLabelText('Nodes')).toBeInTheDocument()
  })

  it('lists the source done runs at its hash before those at another version', async () => {
    const spread: SensitivityBlock = {
      kind: 'sensitivity',
      id: 'spread',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      alias: 'widget',
      mode: 'monte_carlo',
      run_id: null,
      draw: 'interval',
    }
    const answer = structuredClone(runsFixture) as unknown as Answer<RunState[]>
    const atHash = answer.value[0]
    const other = { ...atHash, id: 'another-run', at_hash: 'a'.repeat(64), posted_at: '2026-11-18T09:00:00Z' }
    const running = { ...atHash, id: 'a-running-run', status: 'running' as const, posted_at: '2026-12-01T09:00:00Z' }
    answer.value = [other, atHash, running]
    vi.mocked(api.runs).mockResolvedValue(answer)
    shows(spread, vi.fn())
    opens('Run')
    const items = await screen.findAllByRole('menuitem')
    expect(items.map((item) => item.textContent)).toEqual([formatAgo(atHash.posted_at), formatAgo(other.posted_at)])
    expect(screen.getByText('at another version')).toBeInTheDocument()
  })

  it('offers no sankey among the ways to split a score', () => {
    shows(contribution, vi.fn())
    opens('Split by')
    expect(screen.queryByRole('menuitem', { name: /sankey/i })).toBeNull()
    expect(screen.getByRole('menuitem', { name: 'stage' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'path' })).toBeInTheDocument()
  })

  it('offers Order for a contribution split by stage and writes it', () => {
    const applied = vi.fn()
    shows({ ...contribution, by: 'stage' }, applied)
    opens('Order')
    fireEvent.click(screen.getByRole('menuitem', { name: 'ranked' }))
    expect(screen.getByRole('button', { name: 'Order' })).toHaveTextContent('ranked')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ order: 'ranked' }))
  })

  it('offers no Order for a contribution split by process', () => {
    shows(contribution, vi.fn())
    expect(screen.queryByRole('button', { name: 'Order' })).toBeNull()
  })

  it('offers Order for a roll-up grouped by stage and writes it', () => {
    const rollup: ReportBlock = {
      kind: 'portfolio_rollup',
      id: 'rollup',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget'],
      method_id: 'm_bff077f3bd',
      by: 'stage',
      order: 'chain',
    }
    const applied = vi.fn()
    shows(rollup, applied)
    opens('Order')
    fireEvent.click(screen.getByRole('menuitem', { name: 'ranked' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ order: 'ranked' }))
  })

  it('shows a block that holds a way the server draws not yet as not drawn yet', () => {
    shows({ ...contribution, by: 'sankey' }, vi.fn())
    expect(screen.getByRole('button', { name: 'Split by' })).toHaveTextContent('not drawn yet')
  })

  it('applies a notice that fires only when a check fails', () => {
    const applied = vi.fn()
    shows(gate, applied)
    fireEvent.click(screen.getByRole('button', { name: 'Add a notice' }))
    fireEvent.change(screen.getByLabelText('Notice'), { target: { value: 'A source moved past its pin' } })
    opens('Notice when')
    fireEvent.click(screen.getByRole('menuitem', { name: 'failing' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ notices: [{ text: 'A source moved past its pin', when: 'failing' }] }))
  })

  it('keeps Apply disabled while a comparison holds no indicator', () => {
    shows({ ...comparison, method_ids: [] }, vi.fn())
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('applies the settings only once and resets them after', () => {
    const applied = vi.fn()
    shows(comparison, applied)
    opens('Width')
    fireEvent.click(screen.getByRole('menuitem', { name: 'half' }))
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ width: 'half' }))
    expect(screen.getByRole('button', { name: 'Width' })).toHaveTextContent('half')
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    expect(screen.getByRole('button', { name: 'Width' })).toHaveTextContent('full')
  })

  it('offers Figures from 1 to 6 and writes digits', () => {
    const applied = vi.fn()
    shows(comparison, applied)
    opens('Figures')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['1', '2', '3', '4', '5', '6'])
    fireEvent.click(screen.getByRole('menuitem', { name: '2' }))
    expect(screen.getByRole('button', { name: 'Figures' })).toHaveTextContent('2')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ digits: 2 }))
  })

  it('offers Stage and Nothing yet for what a difference is split by, and posts null for Nothing yet', () => {
    const difference: AttributionBlock = {
      kind: 'difference_attribution',
      id: 'difference',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      base_alias: 'widget',
      other_alias: 'other',
      method_id: 'm_bff077f3bd',
      by: 'stage',
    }
    const applied = vi.fn()
    shows(difference, applied)
    expect(screen.getByRole('button', { name: 'Split by' })).toHaveTextContent('Stage')
    opens('Split by')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['Stage', 'Nothing yet'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'Nothing yet' }))
    expect(screen.getByRole('button', { name: 'Split by' })).toHaveTextContent('Nothing yet')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ by: null }))
  })

  it('offers the difference block in the kind picker under its plain name', () => {
    renderAt('/', <KindPicker onPick={vi.fn()} />)
    opens('+ add a block')
    expect(screen.getByRole('menuitem', { name: 'Difference — what separates two cases' })).toBeInTheDocument()
  })

  it('posts the comparison base among its own sources and its order', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget', 'heavy', 'lighter'],
      method_ids: ['m_bff077f3bd'],
      base: 'widget',
      bands: [],
      order: 'given',
    }
    const applied = vi.fn()
    showsWith(compared, ['widget', 'heavy', 'lighter', 'stray'], applied)
    opens('Measured against')
    const offered = screen.getAllByRole('menuitem').map((item) => item.textContent)
    expect(offered[0]).toBe('No base')
    expect(offered).toHaveLength(4)
    expect(offered.some((item) => item?.includes('stray'))).toBe(false)
    fireEvent.click(screen.getByRole('menuitem', { name: /heavy/ }))
    opens('Order')
    fireEvent.click(screen.getByRole('menuitem', { name: 'ranked' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ base: 'heavy', order: 'ranked' }))
  })

  it('holds Apply back when a comparison base is not one of its sources', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget'],
      method_ids: ['m_bff077f3bd'],
      base: 'stray',
      bands: [],
      order: 'given',
    }
    showsWith(compared, ['widget', 'stray'], vi.fn())
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('asks for a base before it offers the bands of a comparison', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget', 'heavy'],
      method_ids: ['m_bff077f3bd'],
      base: null,
      bands: [],
      order: 'given',
    }
    showsWith(compared, ['widget', 'heavy'], vi.fn())
    expect(screen.getByText('Choose a base first.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add a band' })).toBeNull()
  })

  it('adds and removes a band, posts its title, note and ticked sources, and disables a source another band holds', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget', 'heavy', 'lighter'],
      method_ids: ['m_bff077f3bd'],
      base: 'widget',
      bands: [{ title: 'Operation', note: 'Physical side', aliases: ['heavy'] }],
      order: 'given',
    }
    const applied = vi.fn()
    showsWith(compared, ['widget', 'heavy', 'lighter'], applied)
    expect(screen.getByLabelText('Band title')).toHaveValue('Operation')
    expect(screen.getByLabelText('Band note')).toHaveValue('Physical side')
    fireEvent.click(screen.getByRole('button', { name: 'Add a band' }))
    const titles = screen.getAllByLabelText('Band title')
    expect(titles).toHaveLength(2)
    fireEvent.change(titles[1], { target: { value: 'Contracts' } })
    fireEvent.change(screen.getAllByLabelText('Band note')[1], { target: { value: 'Same scale' } })
    expect(screen.getByRole('checkbox', { name: /heavy in Operation/ })).toBeDisabled()
    const lighter = screen.getAllByRole('checkbox', { name: 'lighter' })[1]
    expect(lighter).not.toBeDisabled()
    fireEvent.click(lighter)
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({
      base: 'widget',
      bands: [
        { title: 'Operation', note: 'Physical side', aliases: ['heavy'] },
        { title: 'Contracts', note: 'Same scale', aliases: ['lighter'] },
      ],
    }))
    fireEvent.click(screen.getAllByRole('button', { name: 'Remove the band' })[1])
    expect(screen.getAllByLabelText('Band title')).toHaveLength(1)
  })

  it('stacks the band title, note and remove control, each field full width under its visible word', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget', 'heavy'],
      method_ids: ['m_bff077f3bd'],
      base: 'widget',
      bands: [{ title: 'Operation', note: 'Physical side', aliases: ['heavy'] }],
      order: 'given',
    }
    showsWith(compared, ['widget', 'heavy'], vi.fn())
    const title = screen.getByLabelText('Band title')
    const note = screen.getByLabelText('Band note')
    expect(title).toHaveClass('w-full')
    expect(note).toHaveClass('w-full')
    const titleLabel = title.closest('label') as HTMLElement
    const noteLabel = note.closest('label') as HTMLElement
    expect(titleLabel.firstElementChild?.textContent).toBe('Title')
    expect(noteLabel.firstElementChild?.textContent).toBe('Note')
    const stack = titleLabel.parentElement as HTMLElement
    expect(stack).toHaveClass('flex-col')
    expect(Array.from(stack.children).slice(0, 3)).toEqual([titleLabel, noteLabel, screen.getByRole('button', { name: 'Remove the band' })])
  })

  it('holds Apply back while a band has no title or no source', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget', 'heavy'],
      method_ids: ['m_bff077f3bd'],
      base: 'widget',
      bands: [{ title: ' ', note: '', aliases: ['heavy'] }],
      order: 'given',
    }
    showsWith(compared, ['widget', 'heavy'], vi.fn())
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('takes a source out of the block, its base and its band in one write and drops a band left with none', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget', 'heavy', 'lighter'],
      method_ids: ['m_bff077f3bd'],
      base: 'widget',
      bands: [{ title: 'Operation', note: '', aliases: ['heavy'] }, { title: 'Rest', note: '', aliases: ['lighter'] }],
      order: 'given',
    }
    const applied = vi.fn()
    showsWith(compared, ['widget', 'heavy', 'lighter'], applied)
    opens('Sources')
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: /heavy/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({
      aliases: ['widget', 'lighter'],
      base: 'widget',
      bands: [{ title: 'Rest', note: '', aliases: ['lighter'] }],
    }))
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    opens('Sources')
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: /widget/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenLastCalledWith(expect.objectContaining({ aliases: ['heavy', 'lighter'], base: null, bands: [] }))
  })

  it('empties the bands when no base is chosen', () => {
    const compared: ComparisonBlock = {
      kind: 'comparison_matrix',
      id: 'cases',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget', 'heavy'],
      method_ids: ['m_bff077f3bd'],
      base: 'widget',
      bands: [{ title: 'Operation', note: '', aliases: ['heavy'] }],
      order: 'given',
    }
    const applied = vi.fn()
    showsWith(compared, ['widget', 'heavy'], applied)
    opens('Measured against')
    fireEvent.click(screen.getByRole('menuitem', { name: 'No base' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ base: null, bands: [] }))
  })

  it('offers Draw with Interval and Distribution only for a Monte Carlo study and posts Distribution', () => {
    const spread: SensitivityBlock = {
      kind: 'sensitivity',
      id: 'spread',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      alias: 'widget',
      mode: 'monte_carlo',
      run_id: 'run-1',
      draw: 'interval',
    }
    const applied = vi.fn()
    shows(spread, applied)
    expect(screen.getByRole('button', { name: 'Draw' })).toHaveTextContent('Interval')
    opens('Draw')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['Interval', 'Distribution'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'Distribution' }))
    expect(screen.getByRole('button', { name: 'Draw' })).toHaveTextContent('Distribution')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ mode: 'monte_carlo', draw: 'distribution' }))
  })

  it('offers no Draw for another study', () => {
    const spread: SensitivityBlock = {
      kind: 'sensitivity',
      id: 'spread',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      alias: 'widget',
      mode: 'tornado',
      run_id: null,
      draw: 'interval',
    }
    shows(spread, vi.fn())
    expect(screen.queryByRole('button', { name: 'Draw' })).toBeNull()
  })
})

describe('every kind of block', () => {
  const kinds: { named: string; block: ReportBlock }[] = [
    { named: 'a comparison', block: comparison },
    {
      named: 'a roll-up',
      block: { kind: 'portfolio_rollup', id: 'rollup', title: '', show_as: 'chart', width: 'full', digits: 3, aliases: ['widget'], method_id: 'm_bff077f3bd', by: 'source', order: 'chain' },
    },
    { named: 'a contribution', block: contribution },
    {
      named: 'a difference',
      block: {
        kind: 'difference_attribution',
        id: 'difference',
        title: '',
        show_as: 'chart',
        width: 'full',
        digits: 3,
        base_alias: 'widget',
        other_alias: 'widget',
        method_id: 'm_bff077f3bd',
        by: null,
      },
    },
    {
      named: 'a sensitivity',
      block: { kind: 'sensitivity', id: 'spread', title: '', show_as: 'chart', width: 'full', digits: 3, alias: 'widget', mode: 'monte_carlo', run_id: null, draw: 'interval' },
    },
    { named: 'a gate', block: gate },
    { named: 'a sources table', block: { kind: 'source_table', id: 'sources', title: '', width: 'full' } },
    {
      named: 'prose',
      block: {
        kind: 'narrative',
        id: 'read',
        title: '',
        width: 'full',
        body: 'The widget scores {{score:widget:m_bff077f3bd}}.',
        prompt: '',
        declared_ranks: [],
        declared_signs: [],
        pinned: {},
        pinned_hashes: {},
        pinned_sources: {},
      },
    },
  ]

  it.each(kinds)('draws no textarea for $named', ({ block }) => {
    shows(block, vi.fn())
    expect(document.body.querySelector('textarea')).toBeNull()
  })

  it.each(kinds)('names the kind of $named', ({ block }) => {
    shows(block, vi.fn())
    expect(screen.getByLabelText('Caption')).toHaveValue(block.title)
  })
})


describe('the settings of an opening block', () => {
  const headline = blockOf<KeyResultBlock>('result')
  const model = blockOf<ModelGraphBlock>('model')
  const photo = blockOf<ProductImageBlock>('photo')

  it('names a headline result, its source, its indicator and its figures', () => {
    shows(headline, vi.fn())
    expect(screen.getByText('Headline result')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Source' })).toHaveTextContent('widget')
    expect(screen.getByText('Climate change')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Figures' })).toHaveTextContent('4')
  })

  it('picks what the result is per from the keys the source holds', () => {
    const applied = vi.fn()
    shows({ ...headline, per: null }, applied)
    opens('Per')
    const offered = screen.getAllByRole('menuitem').map((item) => item.textContent)
    expect(offered).toEqual(['From the demand', 'boundary', 'declared_unit'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'declared_unit' }))
    expect(screen.getByRole('button', { name: 'Per' })).toHaveTextContent('declared_unit')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ per: 'declared_unit' }))
  })

  it('adds a fact from those keys under the label the author writes', () => {
    const applied = vi.fn()
    shows({ ...headline, facts: [] }, applied)
    fireEvent.click(screen.getByRole('button', { name: 'Add a fact' }))
    fireEvent.change(screen.getByLabelText('Fact label'), { target: { value: 'Boundary' } })
    opens('Fact key')
    fireEvent.click(screen.getByRole('menuitem', { name: 'boundary' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ facts: [{ label: 'Boundary', key: 'boundary' }] }))
  })

  it('holds a fact with no label or no key back from Apply', () => {
    shows({ ...headline, facts: [{ label: '', key: 'boundary' }] }, vi.fn())
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('adds no fourth fact', () => {
    const facts = [
      { label: 'Boundary', key: 'boundary' },
      { label: 'Unit', key: 'declared_unit' },
      { label: 'Owner', key: 'owner' },
    ]
    shows({ ...headline, facts }, vi.fn())
    expect(screen.getAllByLabelText('Fact label')).toHaveLength(3)
    expect(screen.getByRole('button', { name: 'Add a fact' })).toBeDisabled()
  })

  it('names a model by stage with its source and its indicator', () => {
    shows(model, vi.fn())
    expect(screen.getByText('Model by stage')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Source' })).toHaveTextContent('widget')
    expect(screen.getByRole('button', { name: 'Indicator' })).toHaveTextContent('Climate change')
  })

  it('names a product image by its alt and its credit, and holds the upload to a PNG or a JPEG of 10 MB', () => {
    shows(photo, vi.fn())
    expect(screen.getByText('Product image')).toBeInTheDocument()
    expect(screen.getByLabelText('Alt')).toHaveValue('A red widget')
    expect(screen.getByLabelText('Credit')).toHaveValue('Fixture studio')
    expect(screen.getByLabelText('Upload image')).toHaveAttribute('accept', 'image/png,image/jpeg')
    expect(screen.getByText('A PNG or a JPEG of at most 10 MB.')).toBeInTheDocument()
  })

  it('holds Apply back until a product image says what a reader hears in its place', () => {
    shows({ ...photo, alt: '' }, vi.fn())
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })
})

describe('the stage inside a contribution and the split of a difference', () => {
  async function readyButton(name: string): Promise<HTMLElement> {
    await waitFor(() => expect(byLabel(name)).toBeEnabled())
    return byLabel(name)
  }

  it('sets Inside the stage on a contribution by process, clears it to the whole model, and leaves it with by', async () => {
    const applied = vi.fn()
    shows({ ...contribution, by: 'process', stage: null }, applied)
    await readyButton('Inside the stage')
    expect(byLabel('Inside the stage')).toHaveTextContent('The whole model')
    opens('Inside the stage')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['The whole model', 'A1-A3', 'C4'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'A1-A3' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenLastCalledWith({ ...contribution, by: 'process', stage: 'A1-A3' })
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    opens('Inside the stage')
    fireEvent.click(screen.getByRole('menuitem', { name: 'C4' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenLastCalledWith({ ...contribution, by: 'process', stage: 'C4' })
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    opens('Split by')
    fireEvent.click(screen.getByRole('menuitem', { name: 'path' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenLastCalledWith(expect.objectContaining({ by: 'path', stage: null }))
  })

  it('clears Inside the stage with a split other than process even when one was stored', async () => {
    const applied = vi.fn()
    shows({ ...contribution, by: 'process', stage: 'C4' }, applied)
    opens('Split by')
    fireEvent.click(screen.getByRole('menuitem', { name: 'flow' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ by: 'flow', stage: null }))
  })

  it('changes a difference from a split by stage to no split', () => {
    const applied = vi.fn()
    const difference: AttributionBlock = {
      kind: 'difference_attribution',
      id: 'difference',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      base_alias: 'widget',
      other_alias: 'lighter',
      method_id: 'm_bff077f3bd',
      by: 'stage',
    }
    shows(difference, applied)
    opens('Split by')
    fireEvent.click(screen.getByRole('menuitem', { name: 'Nothing yet' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ by: null }))
  })

  it('leaves a field as it was in the block the write sends', () => {
    const applied = vi.fn()
    const heldBlock: ContributionBlock = { ...contribution, by: 'process', stage: 'C4' }
    shows(heldBlock, applied)
    opens('Width')
    fireEvent.click(screen.getByRole('menuitem', { name: 'half' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith({ ...heldBlock, width: 'half' })
  })
})

describe('the two new blocks', () => {
  const matrix = blockOf<StageMatrixBlock>('matrix')
  const table = blockOf<ParameterTableBlock>('parameters')

  async function enabled(name: string): Promise<HTMLElement> {
    await waitFor(() => expect(byLabel(name)).toBeEnabled())
    return byLabel(name)
  }

  it('offers the two new kinds after the difference under their plain names', () => {
    renderAt('/', <KindPicker onPick={vi.fn()} />)
    opens('+ add a block')
    const names = screen.getAllByRole('menuitem').map((item) => item.textContent)
    const at = names.indexOf('Difference — what separates two cases')
    expect(names.slice(at + 1, at + 3)).toEqual(['Results by stage — indicators × stages', 'Parameters — what the model assumes'])
  })

  it('sets and applies a matrix as one write', async () => {
    const applied = vi.fn()
    shows({ ...matrix, stages: null, total: true, digits: 3, labels: {} }, applied)
    expect(screen.getByRole('checkbox', { name: 'Every stage of the model' })).toBeChecked()
    const total = screen.getByRole('switch', { name: 'Total' })
    expect(total).toBeChecked()
    fireEvent.click(total)
    expect(total).not.toBeChecked()
    opens('Figures')
    fireEvent.click(screen.getByRole('menuitem', { name: '2' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Every stage of the model' }))
    const stages = await enabled('Stages')
    fireEvent.pointerDown(stages, { button: 0, ctrlKey: false })
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'A1-A3' }))
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'C4' }))
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    fireEvent.change(screen.getByLabelText('Climate change'), { target: { value: 'GWP' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith({
      ...matrix,
      stages: ['A1-A3', 'C4'],
      total: false,
      digits: 2,
      labels: { m_bff077f3bd: 'GWP' },
    })
  })

  it('offers a matrix no half width', () => {
    shows({ ...matrix, stages: null, total: true, digits: 3, labels: {}, width: 'full' }, vi.fn())
    opens('Width')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['full'])
  })

  it('sets and applies a parameter table as one write, with no half width', async () => {
    const applied = vi.fn()
    shows({ ...table, names: null, only: null, labels: {}, digits: 3, width: 'full' }, applied)
    expect(screen.getByRole('button', { name: 'Which' })).toHaveTextContent('All')
    opens('Which')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['All', 'With a distribution', 'Changed by a case'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'With a distribution' }))
    opens('Figures')
    fireEvent.click(screen.getByRole('menuitem', { name: '4' }))
    opens('Width')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['full'])
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    const every = screen.getByRole('checkbox', { name: 'Every parameter' })
    expect(every).toBeChecked()
    fireEvent.click(every)
    expect(every).not.toBeChecked()
    const picker = await enabled('Parameters')
    fireEvent.click(picker)
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('checkbox', { name: 'frame_mass' }))
    fireEvent.keyDown(dialog, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.change(screen.getByLabelText('frame_mass'), { target: { value: 'Frame mass' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith({
      ...table,
      names: ['frame_mass'],
      only: 'uncertain',
      labels: { frame_mass: 'Frame mass' },
      digits: 4,
      width: 'full',
    })
  })

  it('holds Apply back for a matrix without source, indicator or a declared stage', () => {
    const applied = vi.fn()
    const base: StageMatrixBlock = { ...matrix, stages: null }
    let view = shows({ ...base, method_ids: [] }, applied)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    view.unmount()
    view = shows({ ...base, alias: '' }, applied)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    view.unmount()
    view = shows({ ...base, stages: [] }, applied)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    view.unmount()
    shows({ ...base, stages: ['A1-A3'] }, applied)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
  })

  it('holds Apply back for a parameter table with no source or empty names and lets it go otherwise', () => {
    const applied = vi.fn()
    let view = shows({ ...table, alias: '' }, applied)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    view.unmount()
    view = shows({ ...table, names: [] }, applied)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    view.unmount()
    shows({ ...table, names: null }, applied)
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
  })

  it('writes a label, leaves labels when emptied, and takes it out with its indicator', () => {
    const applied = vi.fn()
    let view = shows({ ...matrix, method_ids: ['m_bff077f3bd'], labels: {} }, applied)
    const field = screen.getByLabelText('Climate change')
    expect(field).toHaveValue('')
    fireEvent.change(field, { target: { value: 'GWP' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenLastCalledWith(expect.objectContaining({ labels: { m_bff077f3bd: 'GWP' } }))
    view.unmount()
    view = shows({ ...matrix, method_ids: ['m_bff077f3bd'], labels: { m_bff077f3bd: 'GWP' } }, applied)
    const filled = screen.getByLabelText('Climate change')
    expect(filled).toHaveValue('GWP')
    fireEvent.change(filled, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenLastCalledWith(expect.objectContaining({ labels: {} }))
    view.unmount()
    shows({ ...matrix, method_ids: ['m_bff077f3bd', 'm_extra'], labels: { m_bff077f3bd: 'GWP', m_extra: 'Water' } }, applied)
    expect(screen.getByLabelText('m_extra')).toHaveValue('Water')
    fireEvent.click(screen.getByRole('button', { name: 'Remove m_extra' }))
    expect(screen.queryByLabelText('m_extra')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenLastCalledWith(expect.objectContaining({ method_ids: ['m_bff077f3bd'], labels: { m_bff077f3bd: 'GWP' } }))
  })

  it('takes a parameter label out with its name', async () => {
    const applied = vi.fn()
    shows({ ...table, names: ['frame_mass', 'frame_steel'], labels: { frame_mass: 'Mass', frame_steel: 'Steel' } }, applied)
    await enabled('Parameters')
    expect(screen.getByLabelText('frame_steel')).toHaveValue('Steel')
    fireEvent.click(screen.getByRole('button', { name: 'Remove frame_mass' }))
    expect(screen.queryByLabelText('frame_mass')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ names: ['frame_steel'], labels: { frame_steel: 'Steel' } }))
  })

  it('keeps parameter labels when Every parameter is ticked and shows fields for the names labels holds', async () => {
    const applied = vi.fn()
    shows({ ...table, names: ['frame_mass'], labels: { frame_mass: 'Mass' } }, applied)
    await enabled('Parameters')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Every parameter' }))
    expect(screen.getByRole('checkbox', { name: 'Every parameter' })).toBeChecked()
    expect(screen.getByLabelText('frame_mass')).toHaveValue('Mass')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(applied).toHaveBeenCalledWith(expect.objectContaining({ names: null, labels: { frame_mass: 'Mass' } }))
  })

})

describe("a block's title that cites figures", () => {
  const figure = held.value.figures.find((one) => one.key === 'total:processes')
  if (figure === undefined) throw new Error('the fixture holds no total:processes figure')

  it('shows the printed title under a stored one that cites', () => {
    const titled = { ...comparison, title: 'Score {{score:widget:m_bff077f3bd}}' }
    const shown = holding(titled)
    shown.blocks = {
      ...shown.blocks,
      scores: { ...shown.blocks.scores, title: 'Score 4.16 kg CO2-Eq' },
    }
    renderAt('/', <Panel shown={shown} block={titled} onApply={vi.fn()} />)
    expect(screen.getByLabelText('Caption')).toHaveValue('Score {{score:widget:m_bff077f3bd}}')
    expect(screen.getByText('Score 4.16 kg CO2-Eq')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Caption'), { target: { value: 'Another title' } })
    expect(screen.queryByText('Score 4.16 kg CO2-Eq')).toBeNull()
  })

  it('shows the caption and reason of a stored title that does not resolve', () => {
    const titled = { ...comparison, title: 'Total {{total:nope}}' }
    const reason = 'total:nope: the report holds no value for total:nope'
    const shown = holding(titled)
    shown.blocks = { ...shown.blocks, scores: { ...shown.blocks.scores, title: '' } }
    shown.check = {
      ...shown.check,
      incomplete: [
        {
          block_id: 'scores',
          kind: 'comparison_matrix',
          state: 'ok',
          causes: ['figure_missing'],
          reason,
        },
      ],
    }
    renderAt('/', <Panel shown={shown} block={titled} onApply={vi.fn()} />)
    expect(screen.getByText('Scores of each source')).toBeInTheDocument()
    expect(screen.getByText(reason)).toBeInTheDocument()
  })

  it('shows nothing for a title that cites nothing', () => {
    const titled = { ...comparison, title: 'Resultados 2024' }
    const shown = holding(titled)
    shown.blocks = { ...shown.blocks, scores: { ...shown.blocks.scores, title: 'Resultados 2024' } }
    renderAt('/', <Panel shown={shown} block={titled} onApply={vi.fn()} />)
    expect(screen.queryByLabelText('Title preview')).toBeNull()
  })

  it('puts a figure clicked while the caption has focus into the raw title', () => {
    const block = { ...comparison, title: 'Total ' }
    renderAt('/', <FigurePanel shown={holding(block)} block={block} figure={figure} onApply={vi.fn()} />)
    const caption = screen.getByLabelText('Caption')
    fireEvent.change(caption, { target: { value: 'Total ' } })
    fireEvent.focus(caption)
    fireEvent.select(caption)
    const cell = screen.getByRole('button', { name: figure.printed })
    fireEvent.mouseDown(cell)
    fireEvent.click(cell)
    expect(caption).toHaveValue('Total {{total:processes}}')
  })

  it('puts a figure at the caret and replaces a selection', () => {
    const block = { ...comparison, title: 'AB' }
    renderAt('/', <FigurePanel shown={holding(block)} block={block} figure={figure} onApply={vi.fn()} />)
    const caption = screen.getByLabelText('Caption') as HTMLInputElement
    fireEvent.change(caption, { target: { value: 'AB' } })
    fireEvent.focus(caption)
    caption.setSelectionRange(1, 1)
    fireEvent.select(caption)
    const cell = screen.getByRole('button', { name: figure.printed })
    fireEvent.mouseDown(cell)
    fireEvent.click(cell)
    expect(caption).toHaveValue('A{{total:processes}}B')
    fireEvent.change(caption, { target: { value: 'AB' } })
    caption.setSelectionRange(0, 2)
    fireEvent.select(caption)
    fireEvent.mouseDown(cell)
    fireEvent.click(cell)
    expect(caption).toHaveValue('{{total:processes}}')
  })

  it('clears the caption target when the caption loses focus', () => {
    const block = { ...comparison, title: 'Total ' }
    renderAt('/', <FigurePanel shown={holding(block)} block={block} figure={figure} onApply={vi.fn()} />)
    const caption = screen.getByLabelText('Caption')
    fireEvent.focus(caption)
    fireEvent.select(caption)
    const cell = screen.getByRole('button', { name: figure.printed })
    fireEvent.blur(caption, { relatedTarget: document.body })
    expect(screen.queryByRole('button', { name: figure.printed })).toBeNull()
    fireEvent.click(cell)
    expect(caption).toHaveValue('Total ')
  })

  it("shows an opening block's caption when its stored title does not resolve", () => {
    const raw = 'Total {{total:nope}}'
    const reason = 'total:nope: the report holds no value for total:nope'
    const shown = structuredClone(held.value)
    const documentBlock = shown.document.groups.flatMap((group) => group.blocks).find((one) => one.id === 'result')
    if (documentBlock === undefined) throw new Error('the fixture holds no result block')
    documentBlock.title = raw
    shown.blocks = { ...shown.blocks, result: { ...shown.blocks.result, title: '' } }
    const item = shown.opening?.items.find((one) => one.id === 'result')
    if (item === undefined) throw new Error('the fixture holds no result opening item')
    item.caption = 'The headline caption'
    shown.check = {
      ...shown.check,
      incomplete: [
        {
          block_id: 'result',
          kind: 'key_result',
          state: 'ok',
          causes: ['figure_missing'],
          reason,
        },
      ],
    }
    const block = { ...blockOf<KeyResultBlock>('result'), title: raw }
    renderAt('/', <Panel shown={shown} block={block} onApply={vi.fn()} />)
    expect(screen.getByText('The headline caption')).toBeInTheDocument()
    expect(screen.getByText(reason)).toBeInTheDocument()
  })
})
