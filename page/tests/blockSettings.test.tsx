import { fireEvent, screen, within } from '@testing-library/react'
import { api } from '@/api/client'
import type {
  Answer,
  ComparisonBlock,
  ContributionBlock,
  GateBlock,
  HydratedReport,
  MethodListing,
  ReportAnswer,
  ReportBlock,
  RunState,
  SensitivityBlock,
} from '@/api/types'
import { BlockSettings } from '@/editors/reports/BlockSettings'
import { useBlockDraft } from '@/editors/reports/drafts'
import { formatAgo } from '@/lib/format'
import report from './fixtures/report.json'
import runsFixture from './fixtures/runs.json'
import searchMethods from './fixtures/search_methods.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: { ...original.api, searchMethods: vi.fn(), runs: vi.fn() },
  }
})

const held = report as unknown as ReportAnswer
const listed = held.value.document.groups[0].blocks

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
  document.groups[0].blocks = document.groups[0].blocks.map((one) => (one.id === block.id ? block : one))
  if (!document.groups[0].blocks.some((one) => one.id === block.id)) document.groups[0].blocks.push(block)
  return { ...held.value, document }
}

function Panel({ shown, block, onApply }: { shown: HydratedReport; block: ReportBlock; onApply: (block: ReportBlock) => void }) {
  const draft = useBlockDraft(shown.document, shown.seq, block, true)
  return <BlockSettings report={shown} draft={draft} onApply={onApply} />
}

function shows(block: ReportBlock, onApply: (block: ReportBlock) => void) {
  return renderAt('/', <Panel shown={holding(block)} block={block} onApply={onApply} />)
}

function opens(name: string) {
  fireEvent.pointerDown(screen.getByRole('button', { name }), { button: 0, ctrlKey: false })
}

beforeEach(() => {
  vi.mocked(api.searchMethods).mockResolvedValue(searchMethods as unknown as MethodListing)
  vi.mocked(api.runs).mockResolvedValue(runsFixture as unknown as Answer<RunState[]>)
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
      alias: 'widget',
      mode: 'monte_carlo',
      run_id: null,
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
})

describe('every kind of block', () => {
  const kinds: { named: string; block: ReportBlock }[] = [
    { named: 'a comparison', block: comparison },
    {
      named: 'a roll-up',
      block: { kind: 'portfolio_rollup', id: 'rollup', title: '', show_as: 'chart', width: 'full', aliases: ['widget'], method_id: 'm_bff077f3bd', by: 'source' },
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
        base_alias: 'widget',
        other_alias: 'widget',
        method_id: 'm_bff077f3bd',
      },
    },
    {
      named: 'a sensitivity',
      block: { kind: 'sensitivity', id: 'spread', title: '', show_as: 'chart', width: 'full', alias: 'widget', mode: 'monte_carlo', run_id: null },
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
        declared_ranks: [],
        declared_signs: [],
        pinned: {},
        pinned_hashes: {},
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

