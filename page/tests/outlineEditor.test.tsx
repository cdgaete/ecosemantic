import { useState } from 'react'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { ApiError, api } from '@/api/client'
import type { Answer, Brand, ComparisonBlock, ContributionBlock, LookSettings, Outline, ReportTemplate, StoredTemplate, TemplateEntry } from '@/api/types'
import { KIND_NAMES } from '@/editors/reports/settings'
import { OutlineEditor } from '@/editors/templates/OutlineEditor'
import { TemplatePage } from '@/editors/templates/TemplatePage'
import { useUi } from '@/store/ui'
import { expectNoAxeViolations } from './axe'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      server: vi.fn(async () => server),
      brand: vi.fn(),
      reports: vi.fn(async () => ({ value: [], hint: null, view_url: null })),
      reportTemplate: vi.fn(),
      updateReportTemplate: vi.fn(),
      reportLooks: vi.fn(),
    },
  }
})

const EMPTY_SETTINGS: LookSettings = {
  text_size: null,
  margins: null,
  spacing: null,
  paper: null,
  primary: null,
  accent: null,
  contents: null,
  section_page: null,
  appendix: null,
}
const BRAND: Brand = { name: 'Acme', primary: '#112233', accent: '#445566', logo: null }
const ACTOR = { id: null, kind: 'person' as const, name: 'Carlos' }
const ID = 'tpl-outline'
const LOGGED = {
  seq: 1,
  timestamp: '2026-12-25T04:05:25.464006Z',
  actor: ACTOR,
  message: 'created the template',
}

const BASE_OUTLINE: Outline = {
  methods: ['Climate change'],
  groups: [
    { id: 'opening', title: 'Overview', description: '', place: 'opening', entries: [] },
    {
      id: 'findings',
      title: 'Findings',
      description: '',
      place: 'section',
      entries: [
        { kind: 'source_table', id: 'sources', title: 'Sources', width: 'full' },
        {
          kind: 'contribution',
          id: 'share',
          title: 'Share',
          show_as: 'chart',
          width: 'full',
          digits: 3,
          alias: '@base',
          method_id: '@method1',
          by: 'stage',
          stage: null,
          order: 'chain',
          top_n: 10,
          cutoff: 0.001,
          max_level: 3,
          max_nodes: 50,
        },
        {
          kind: 'narrative',
          id: 'prose',
          title: 'Prose',
          width: 'full',
          body: 'Electricity is the burden.',
          prompt: '',
          declared_ranks: [],
          declared_signs: [],
          pinned: {},
          pinned_hashes: {},
          pinned_sources: {},
        },
      ],
    },
    {
      id: 'other',
      title: 'Other',
      description: '',
      place: 'section',
      entries: [{ kind: 'source_table', id: 'tail', title: 'Tail', width: 'full' }],
    },
  ],
}

const EVERY: Outline = {
  methods: ['Climate change', 'Water use'],
  groups: [
    {
      id: 'opening',
      title: 'Overview',
      description: '',
      place: 'opening',
      entries: [
        { kind: 'key_result', id: 'headline', title: 'Headline', width: 'full', alias: '@base', method_id: '@method1', digits: 4, per: null, facts: [] },
        { kind: 'model_graph', id: 'graph', title: 'Graph', width: 'full', alias: '@base', method_id: '@method1' },
        { kind: 'product_image', id: 'image', title: 'Image', width: 'full', alt: 'Widget', credit: 'Photo' },
      ],
    },
    {
      id: 'findings',
      title: 'Findings',
      description: '',
      place: 'section',
      entries: [
        {
          kind: 'comparison_matrix',
          id: 'comparison',
          title: 'Comparison',
          show_as: 'both',
          width: 'full',
          digits: 5,
          aliases: ['@base', '@cases'],
          method_ids: ['@method1', '@method2'],
          base: '@base',
          bands: [],
          order: 'ranked',
        },
        { kind: 'portfolio_rollup', id: 'rollup', title: 'Roll-up', show_as: 'chart', width: 'half', digits: 3, aliases: ['@cases'], method_id: '@method1', by: 'stage', order: 'chain' },
        { kind: 'contribution', id: 'contribution', title: 'Contribution', show_as: 'table', width: 'full', digits: 2, alias: '@base', method_id: '@method2', by: 'stage', stage: null, order: 'ranked', top_n: 7, cutoff: 0.005, max_level: 2, max_nodes: 20 },
        { kind: 'difference_attribution', id: 'difference', title: 'Difference', show_as: 'chart', width: 'full', digits: 3, base_alias: '@base', other_alias: '@case', method_id: '@method2', by: 'stage' },
        { kind: 'sensitivity', id: 'sensitivity', title: 'Sensitivity', show_as: 'chart', width: 'full', digits: 3, alias: '@base', mode: 'curve', run_id: null, draw: 'distribution' },
        { kind: 'compliance_gate', id: 'gate', title: 'Gate', width: 'full', checks: [], required_metadata: {}, notices: [] },
        { kind: 'source_table', id: 'sources', title: 'Sources', width: 'full' },
      ],
    },
    {
      id: 'data',
      title: 'Data',
      description: '',
      place: 'section',
      entries: [
        { kind: 'stage_matrix', id: 'stages', title: 'Stages', width: 'full', digits: 3, alias: '@base', method_ids: ['@method1'], stages: null, labels: {}, total: false },
        { kind: 'parameter_table', id: 'parameters', title: 'Parameters', width: 'full', digits: 3, alias: '@base', names: null, only: 'uncertain', labels: {} },
        { kind: 'narrative', id: 'prose', title: 'Prose', width: 'full', body: 'Electricity is the burden.', prompt: '', declared_ranks: [], declared_signs: [], pinned: {}, pinned_hashes: {}, pinned_sources: {} },
        { kind: 'monte_carlo_entry', id: 'run', title: 'Run', width: 'full', show_as: 'chart', digits: 3, alias: '@base', draw: 'distribution' },
        { kind: 'stage_inputs_entry', id: 'inputs', title: 'Inputs', width: 'full', show_as: 'chart', digits: 3, alias: '@base', method_id: '@method2', top_n: 5, cutoff: 0.01 },
      ],
    },
  ],
}

function templateAnswer(document: ReportTemplate, retired = false): Answer<StoredTemplate> {
  return { value: { document, log: [LOGGED], retired }, hint: null, view_url: null }
}

function documentWith(outline: Outline): ReportTemplate {
  return { id: ID, name: 'Firm report', description: '', language: 'en', look: 'plain', settings: EMPTY_SETTINGS, outline }
}

function atTemplate(outline: Outline) {
  vi.mocked(api.reportTemplate).mockResolvedValue(templateAnswer(documentWith(outline)))
  return renderAt(
    '/templates/' + ID,
    <Routes>
      <Route path="/templates/:id" element={<TemplatePage />} />
    </Routes>,
  )
}

function Harness({ initial, seen }: { initial: Outline; seen?: (outline: Outline) => void }) {
  const [outline, setOutline] = useState(initial)
  return (
    <>
      <OutlineEditor
        outline={outline}
        refusal={null}
        onChange={(next) => {
          setOutline(next)
          seen?.(next)
        }}
      />
      <output data-testid="outline">{JSON.stringify(outline)}</output>
    </>
  )
}

function currentOutline(): Outline {
  return JSON.parse(screen.getByTestId('outline').textContent ?? '{}') as Outline
}

function idsOf(outline: Outline, groupId: string): string[] {
  return (outline.groups.find((group) => group.id === groupId)?.entries ?? []).map((entry) => entry.id)
}

function carried(): DataTransfer {
  const data = new Map<string, string>()
  return {
    dropEffect: 'move',
    effectAllowed: 'move',
    getData: (format: string) => data.get(format) ?? '',
    setData: (format: string, value: string) => {
      data.set(format, value)
    },
  } as unknown as DataTransfer
}

function entryRow(group: HTMLElement, title: string): HTMLElement {
  const input = within(group).getByDisplayValue(title)
  const row = input.closest('li')
  if (row === null) throw new Error('no entry holds ' + title)
  return row
}

const ADDED: [TemplateEntry['kind'], string, Record<string, unknown>][] = [
  ['comparison_matrix', 'Comparison table — sources × indicators', { kind: 'comparison_matrix', title: '', show_as: 'table', width: 'full', digits: 3, aliases: ['@base', '@cases'], method_ids: ['@method1'], base: null, bands: [], order: 'given' }],
  ['contribution', 'Contribution — split one score', { kind: 'contribution', title: '', show_as: 'chart', width: 'full', digits: 3, alias: '@base', method_id: '@method1', by: 'process', stage: null, order: 'chain', top_n: 10, cutoff: 0.001, max_level: 3, max_nodes: 50 }],
  ['portfolio_rollup', 'Roll-up — sum sources by role or stage', { kind: 'portfolio_rollup', title: '', show_as: 'chart', width: 'full', digits: 3, aliases: ['@base', '@cases'], method_id: '@method1', by: 'stage', order: 'chain' }],
  ['difference_attribution', 'Difference — what separates two cases', { kind: 'difference_attribution', title: '', show_as: 'chart', width: 'full', digits: 3, base_alias: '@base', other_alias: '@case', method_id: '@method1', by: 'stage' }],
  ['stage_matrix', 'Results by stage — indicators × stages', { kind: 'stage_matrix', title: '', width: 'full', digits: 3, alias: '@base', method_ids: ['@method1'], stages: null, labels: {}, total: true }],
  ['parameter_table', 'Parameters — what the model assumes', { kind: 'parameter_table', title: '', width: 'full', digits: 3, alias: '@base', names: null, only: null, labels: {} }],
  ['sensitivity', 'Uncertainty — Monte Carlo spread', { kind: 'sensitivity', title: '', show_as: 'chart', width: 'full', digits: 3, alias: '@base', mode: 'monte_carlo', run_id: null, draw: 'interval' }],
  ['narrative', 'Text — prose with live figures', { kind: 'narrative', title: '', width: 'full', body: '', prompt: '', declared_ranks: [], declared_signs: [], pinned: {}, pinned_hashes: {}, pinned_sources: {} }],
  ['source_table', 'Sources table', { kind: 'source_table', title: '', width: 'full' }],
  ['compliance_gate', 'Consistency check', { kind: 'compliance_gate', title: '', width: 'full', checks: [], required_metadata: {}, notices: [] }],
  ['key_result', 'Headline result', { kind: 'key_result', title: '', width: 'full', alias: '@base', method_id: '@method1', digits: 4, per: null, facts: [] }],
  ['model_graph', 'Model by stage', { kind: 'model_graph', title: '', width: 'full', alias: '@base', method_id: '@method1' }],
  ['product_image', 'Product image', { kind: 'product_image', title: '', width: 'full', alt: '', credit: '' }],
  ['monte_carlo_entry', 'Monte Carlo run', { kind: 'monte_carlo_entry', title: '', width: 'full', show_as: 'chart', digits: 3, alias: '@base', draw: 'interval' }],
  ['stage_inputs_entry', 'Stage inputs', { kind: 'stage_inputs_entry', title: '', width: 'full', show_as: 'chart', digits: 3, alias: '@base', method_id: '@method1', top_n: 10, cutoff: 0.001 }],
]

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.brand).mockResolvedValue(BRAND)
  vi.mocked(api.reportTemplate).mockResolvedValue(templateAnswer(documentWith(BASE_OUTLINE)))
  vi.mocked(api.updateReportTemplate).mockResolvedValue({} as never)
  vi.mocked(api.reportLooks).mockResolvedValue({ looks: ['briefing', 'declaration', 'editorial', 'plain', 'sheet', 'technical'] })
})

describe('the outline editor of a template', () => {
  it('moves an entry by keyboard within its section, into the next one and past the last place', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    const sources = entryRow(findings, 'Sources')
    fireEvent.keyDown(within(sources).getByRole('button', { name: 'Drag Sources' }), { key: 'ArrowDown', altKey: true })
    expect(idsOf(currentOutline(), 'findings')).toEqual(['share', 'sources', 'prose'])
    const prose = entryRow(findings, 'Prose')
    fireEvent.keyDown(within(prose).getByRole('button', { name: 'Drag Prose' }), { key: 'ArrowDown', altKey: true })
    expect(idsOf(currentOutline(), 'findings')).toEqual(['share', 'sources'])
    expect(idsOf(currentOutline(), 'other')).toEqual(['prose', 'tail'])
    const other = screen.getByRole('region', { name: 'Other' })
    const tail = entryRow(other, 'Tail')
    fireEvent.keyDown(within(tail).getByRole('button', { name: 'Drag Tail' }), { key: 'ArrowDown', altKey: true })
    expect(idsOf(currentOutline(), 'other')).toEqual(['prose', 'tail'])
  })

  it('keeps the handle focused when the last entry of a section is stepped twice by keyboard', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    const handle = within(entryRow(findings, 'Prose')).getByRole('button', { name: 'Drag Prose' })
    handle.focus()
    fireEvent.keyDown(handle, { key: 'ArrowDown', altKey: true })
    expect(idsOf(currentOutline(), 'findings')).toEqual(['sources', 'share'])
    expect(idsOf(currentOutline(), 'other')).toEqual(['prose', 'tail'])
    const other = screen.getByRole('region', { name: 'Other' })
    const moved = within(entryRow(other, 'Prose')).getByRole('button', { name: 'Drag Prose' })
    expect(moved).toHaveFocus()
    fireEvent.keyDown(moved, { key: 'ArrowDown', altKey: true })
    expect(idsOf(currentOutline(), 'other')).toEqual(['tail', 'prose'])
    const again = within(entryRow(screen.getByRole('region', { name: 'Other' }), 'Prose')).getByRole('button', { name: 'Drag Prose' })
    expect(again).toHaveFocus()
  })

  it('keeps focus on Move down at the new place an entry is moved to', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(entryRow(findings, 'Prose')).getByRole('button', { name: 'Move down Prose' }))
    const other = screen.getByRole('region', { name: 'Other' })
    expect(within(entryRow(other, 'Prose')).getByRole('button', { name: 'Move down Prose' })).toHaveFocus()
  })

  it('puts focus on the handle when a section stepped to the last place has Move down off', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(findings).getByRole('button', { name: 'Move down Findings' }))
    const moved = screen.getByRole('region', { name: 'Findings' })
    expect(within(moved).getByRole('button', { name: 'Drag section Findings' })).toHaveFocus()
  })

  it('tells two untitled entries apart by their place and has no duplicate control name', async () => {
    const entry = (id: string): TemplateEntry => ({
      kind: 'narrative',
      id,
      title: '',
      width: 'full',
      body: '',
      prompt: '',
      declared_ranks: [],
      declared_signs: [],
      pinned: {},
      pinned_hashes: {},
      pinned_sources: {},
    })
    const initial: Outline = {
      methods: [],
      groups: [
        {
          id: 'findings',
          title: 'Alcance',
          description: '',
          place: 'section',
          entries: [entry('one'), entry('two')],
        },
      ],
    }
    const view = renderAt('/', <Harness initial={initial} />)
    expect(screen.getByRole('group', { name: 'Text — prose with live figures 1 of Alcance' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Text — prose with live figures 2 of Alcance' })).toBeInTheDocument()
    const names = screen.getAllByRole('button').map((button) => button.getAttribute('aria-label') ?? button.textContent)
    expect(new Set(names).size).toBe(names.length)
    await expectNoAxeViolations(view.container)
  })

  it('moves an entry dropped by mouse into another section', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.dragStart(within(entryRow(findings, 'Sources')).getByRole('button', { name: 'Drag Sources' }), { dataTransfer: carried() })
    const place = document.querySelector('[data-place="outline:other:0"]')
    if (place === null) throw new Error('no drop place')
    fireEvent.drop(place, { dataTransfer: carried() })
    expect(idsOf(currentOutline(), 'other')).toEqual(['sources', 'tail'])
  })

  it('adds a contribution with @base, @method1 and its kind defaults', async () => {
    const initial: Outline = {
      methods: ['Climate change'],
      groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] }],
    }
    renderAt('/', <Harness initial={initial} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.pointerDown(within(findings).getByRole('button', { name: 'Add an entry' }), { button: 0, ctrlKey: false })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Contribution — split one score' }))
    const entry = currentOutline().groups[0].entries[0] as ContributionBlock
    expect(entry).toMatchObject({
      kind: 'contribution',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      alias: '@base',
      method_id: '@method1',
      by: 'process',
      stage: null,
      order: 'chain',
      top_n: 10,
      cutoff: 0.001,
      max_level: 3,
      max_nodes: 50,
    })
  })

  for (const [kind, label, expected] of ADDED) {
    it('adds an outline entry of ' + kind + ' over the outline slots', async () => {
      const initial: Outline = {
        methods: ['Climate change'],
        groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] }],
      }
      renderAt('/', <Harness initial={initial} />)
      const findings = screen.getByRole('region', { name: 'Findings' })
      fireEvent.pointerDown(within(findings).getByRole('button', { name: 'Add an entry' }), { button: 0, ctrlKey: false })
      fireEvent.click(await screen.findByRole('menuitem', { name: label }))
      const entry = currentOutline().groups[0].entries[0]
      expect(entry.id).toMatch(/^b_/)
      expect({ ...entry, id: 'b' }).toEqual({ ...expected, id: 'b' })
    })
  }

  it('offers no kind that names a method while the outline has none and says why', async () => {
    const initial: Outline = {
      methods: [],
      groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] }],
    }
    renderAt('/', <Harness initial={initial} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    expect(within(findings).getByText('Add a method to offer a kind that names one.')).toBeInTheDocument()
    fireEvent.pointerDown(within(findings).getByRole('button', { name: 'Add an entry' }), { button: 0, ctrlKey: false })
    expect(await screen.findByRole('menuitem', { name: 'Sources table' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Monte Carlo run' })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Contribution — split one score' })).toBeNull()
    expect(screen.queryByRole('menuitem', { name: 'Stage inputs' })).toBeNull()
  })

  it('offers the picker kinds and the two entries after them in order', async () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.pointerDown(within(findings).getByRole('button', { name: 'Add an entry' }), { button: 0, ctrlKey: false })
    const items = await screen.findAllByRole('menuitem')
    expect(items.map((item) => item.textContent)).toEqual([
      'Comparison table — sources × indicators',
      'Contribution — split one score',
      'Roll-up — sum sources by role or stage',
      'Difference — what separates two cases',
      'Results by stage — indicators × stages',
      'Parameters — what the model assumes',
      'Uncertainty — Monte Carlo spread',
      'Text — prose with live figures',
      'Sources table',
      'Consistency check',
      'Headline result',
      'Model by stage',
      'Product image',
      'Monte Carlo run',
      'Stage inputs',
    ])
  })

  it('offers with no methods only the kinds whose new entry holds no method slot', async () => {
    const initial: Outline = {
      methods: [],
      groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] }],
    }
    renderAt('/', <Harness initial={initial} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.pointerDown(within(findings).getByRole('button', { name: 'Add an entry' }), { button: 0, ctrlKey: false })
    const items = await screen.findAllByRole('menuitem')
    expect(items.map((item) => item.textContent)).toEqual([
      'Parameters — what the model assumes',
      'Uncertainty — Monte Carlo spread',
      'Text — prose with live figures',
      'Sources table',
      'Consistency check',
      'Product image',
      'Monte Carlo run',
    ])
  })

  it('keeps the last method off while an entry names it and says which', () => {
    const initial: Outline = {
      methods: ['Climate change', 'Water use'],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            { kind: 'source_table', id: 'sources', title: 'Sources', width: 'full' },
            { kind: 'model_graph', id: 'named', title: 'Named', width: 'full', alias: '@base', method_id: '@method2' },
          ],
        },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    const last = screen.getByLabelText('Method 2').closest('div') as HTMLElement
    expect(within(last).getByRole('button', { name: 'Remove' })).toBeDisabled()
    expect(within(last).getByText('Named by Named')).toBeInTheDocument()
    const first = screen.getByLabelText('Method 1').closest('div') as HTMLElement
    expect(within(first).queryByRole('button', { name: 'Remove' })).toBeNull()
  })

  it('removes the last method when no entry names it, keeping the others', () => {
    const initial: Outline = {
      methods: ['Climate change', 'Water use'],
      groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] }],
    }
    renderAt('/', <Harness initial={initial} />)
    const last = screen.getByLabelText('Method 2').closest('div') as HTMLElement
    fireEvent.click(within(last).getByRole('button', { name: 'Remove' }))
    expect(currentOutline().methods).toEqual(['Climate change'])
  })

  it('keeps the numbers of the methods when the last entry naming one is removed', () => {
    const initial: Outline = {
      methods: ['Climate change', 'Water use'],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            { kind: 'source_table', id: 'sources', title: 'Sources', width: 'full' },
            { kind: 'model_graph', id: 'named', title: 'Named', width: 'full', alias: '@base', method_id: '@method2' },
          ],
        },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(entryRow(findings, 'Named')).getByRole('button', { name: 'Remove Named' }))
    expect(currentOutline().methods).toEqual(['Climate change', 'Water use'])
    expect(idsOf(currentOutline(), 'findings')).toEqual(['sources'])
  })

  it('stands the numbers of the methods in one column, whatever their digits', () => {
    const initial: Outline = {
      methods: Array.from({ length: 10 }, (_, at) => 'Method ' + (at + 1)),
      groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] }],
    }
    renderAt('/', <Harness initial={initial} />)
    const label = screen.getByLabelText('Method 10').closest('label') as HTMLElement
    expect(label).toHaveClass('grid-cols-[72px_minmax(0,1fr)]')
    expect(within(label).getByText('Method 10')).toHaveClass('tabular-nums')
    const first = screen.getByLabelText('Method 1').closest('label') as HTMLElement
    expect(first).toHaveClass('grid-cols-[72px_minmax(0,1fr)]')
  })

  it('adds a section and an opening where none stands', () => {
    const initial: Outline = {
      methods: [],
      groups: [{ id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] }],
    }
    renderAt('/', <Harness initial={initial} />)
    fireEvent.click(screen.getByRole('button', { name: 'Add a section' }))
    expect(currentOutline().groups.map((group) => group.title)).toEqual(['Findings', 'New section'])
    fireEvent.click(screen.getByRole('button', { name: 'Add the opening' }))
    expect(currentOutline().groups[0]).toMatchObject({ title: 'Opening', place: 'opening' })
    expect(screen.queryByRole('button', { name: 'Add the opening' })).toBeNull()
  })

  it('adds a method and moves with the two buttons', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    fireEvent.click(screen.getByRole('button', { name: 'Add a method' }))
    expect(currentOutline().methods).toEqual(['Climate change', ''])
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(entryRow(findings, 'Sources')).getByRole('button', { name: 'Move down Sources' }))
    expect(idsOf(currentOutline(), 'findings')).toEqual(['share', 'sources', 'prose'])
    fireEvent.click(within(findings).getByRole('button', { name: 'Move down Findings' }))
    expect(currentOutline().groups.map((group) => group.id)).toEqual(['opening', 'other', 'findings'])
  })

  it('turns prose to a prompt with an empty body and back', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    const prose = entryRow(findings, 'Prose')
    expect(within(prose).getByText('Cite with @base and @method1, as {{score:@base:@method1}}')).toBeInTheDocument()
    expect(within(prose).getByLabelText('Prose text')).toHaveValue('Electricity is the burden.')
    fireEvent.click(within(prose).getByRole('radio', { name: 'Prompt' }))
    const turned = currentOutline().groups[1].entries[2]
    expect(turned).toMatchObject({ kind: 'narrative', body: '', prompt: 'Electricity is the burden.' })
    fireEvent.click(within(prose).getByRole('radio', { name: 'Text' }))
    expect(currentOutline().groups[1].entries[2]).toMatchObject({
      kind: 'narrative',
      body: 'Electricity is the burden.',
      prompt: '',
    })
  })

  it('keeps a loaded prompt a prompt when its text is emptied and written again', () => {
    const initial: Outline = {
      methods: [],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            {
              kind: 'narrative',
              id: 'prose',
              title: 'Prose',
              width: 'full',
              body: '',
              prompt: 'Write what electricity carries.',
              declared_ranks: [],
              declared_signs: [],
              pinned: {},
              pinned_hashes: {},
              pinned_sources: {},
            },
          ],
        },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    const prose = entryRow(screen.getByRole('region', { name: 'Findings' }), 'Prose')
    fireEvent.change(within(prose).getByLabelText('Prose prompt'), { target: { value: '' } })
    expect(within(prose).getByLabelText('Prose prompt')).toHaveValue('')
    fireEvent.change(within(prose).getByLabelText('Prose prompt'), { target: { value: 'New prompt' } })
    expect(currentOutline().groups[0].entries[0]).toMatchObject({ kind: 'narrative', body: '', prompt: 'New prompt' })
  })

  it('clears a comparison base whose source is unchecked and says when it stands against the base', () => {
    const initial: Outline = {
      methods: [],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            {
              kind: 'comparison_matrix',
              id: 'c',
              title: 'Compare',
              show_as: 'table',
              width: 'full',
              digits: 3,
              aliases: ['@base', '@cases'],
              method_ids: [],
              base: '@base',
              bands: [{ title: 'Other', note: '', aliases: ['@cases'] }],
              order: 'given',
            },
          ],
        },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    const card = screen.getByDisplayValue('Compare').closest('div.rounded-md') as HTMLElement
    expect(within(card).getByText('Shown as a table, change against the base, 3 digits')).toBeInTheDocument()
    fireEvent.click(within(card).getByRole('checkbox', { name: 'The base' }))
    const entry = currentOutline().groups[0].entries[0] as ComparisonBlock
    expect(entry).toMatchObject({ aliases: ['@cases'], base: null, bands: [] })
    expect(within(card).queryByText(/change against the base/)).toBeNull()
  })

  it('asks once before removing a section that holds entries', async () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const findings = screen.getByRole('region', { name: 'Findings' })
    const remove = within(findings).getByRole('button', { name: 'Remove Findings' })
    expect(remove).toHaveClass('inline-flex', 'border', 'h-8', 'rounded-md', 'px-3')
    fireEvent.click(remove)
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Findings')
    expect(idsOf(currentOutline(), 'findings')).toEqual(['sources', 'share', 'prose'])
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    fireEvent.click(within(findings).getByRole('button', { name: 'Remove Findings' }))
    const again = await screen.findByRole('alertdialog')
    fireEvent.click(within(again).getByRole('button', { name: 'Remove' }))
    expect(currentOutline().groups.some((group) => group.id === 'findings')).toBe(false)
  })

  it('draws each kind of a hand-written outline and sends back untouched what it did not change', async () => {
    atTemplate(EVERY)
    await screen.findByLabelText('Name')
    for (const name of Object.values(KIND_NAMES)) expect(screen.getAllByText(name).length).toBeGreaterThan(0)
    const findingsRegion = screen.getByRole('region', { name: 'Findings' })
    const rollup = entryRow(findingsRegion, 'Roll-up')
    expect(within(rollup).getByText('Shown as a chart, by stage, 3 digits')).toBeInTheDocument()
    const contribution = entryRow(findingsRegion, 'Contribution')
    expect(within(within(contribution).getByLabelText('Source')).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'The base',
      'The one other source',
    ])
    expect(within(within(contribution).getByLabelText('Method')).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Climate change',
      'Water use',
    ])
    const sources = entryRow(findingsRegion, 'Sources')
    expect(within(sources).getByLabelText('Width')).toHaveValue('full')
    const stages = entryRow(screen.getByRole('region', { name: 'Data' }), 'Stages')
    expect(within(stages).queryByLabelText('Width')).toBeNull()
    fireEvent.change(screen.getByLabelText('Method 1'), { target: { value: 'Climate' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReportTemplate).toHaveBeenCalledTimes(1))
    expect(api.updateReportTemplate).toHaveBeenCalledWith(ID, {
      actor: 'Carlos',
      base: 1,
      outline: { ...EVERY, methods: ['Climate', 'Water use'] },
    })
  })

  it('sends prose turned to a prompt as an empty body', async () => {
    atTemplate(BASE_OUTLINE)
    await screen.findByLabelText('Name')
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(entryRow(findings, 'Prose')).getByRole('radio', { name: 'Prompt' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReportTemplate).toHaveBeenCalledTimes(1))
    const body = vi.mocked(api.updateReportTemplate).mock.calls[0][1]
    const prose = body.outline?.groups.flatMap((group) => group.entries).find((entry) => entry.id === 'prose')
    expect(prose).toMatchObject({ kind: 'narrative', body: '', prompt: 'Electricity is the burden.' })
  })

  it('stands a refusal over the outline and at the entry it names', async () => {
    const refusal = 'entry share names @method3, and the outline holds 1 methods'
    vi.mocked(api.updateReportTemplate).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message: refusal, details: {} }),
    )
    atTemplate(BASE_OUTLINE)
    await screen.findByLabelText('Name')
    fireEvent.change(screen.getByLabelText('Method 1'), { target: { value: 'Climate' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(refusal)
    const findings = screen.getByRole('region', { name: 'Findings' })
    expect(within(entryRow(findings, 'Share')).getByText(refusal)).toBeInTheDocument()
    const outline = screen.getByRole('region', { name: 'Outline' })
    expect(within(outline).getAllByText(refusal)).toHaveLength(1)
    const bar = screen.getByRole('button', { name: 'Apply' }).parentElement as HTMLElement
    expect(within(bar).getByRole('alert')).toHaveTextContent(refusal)
  })

  it('prints a refusal that names no entry in the bar alone', async () => {
    const refusal = 'the outline holds more entries than a template may'
    vi.mocked(api.updateReportTemplate).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message: refusal, details: {} }),
    )
    atTemplate(BASE_OUTLINE)
    await screen.findByLabelText('Name')
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Climate' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    const bar = screen.getByRole('button', { name: 'Apply' }).parentElement as HTMLElement
    expect(await within(bar).findByRole('alert')).toHaveTextContent(refusal)
    const outline = screen.getByRole('region', { name: 'Outline' })
    expect(within(outline).queryByText(refusal)).toBeNull()
  })

  describe('the methods of an entry that takes several', () => {
    const METHODS = ['Climate change', 'Water use', 'Land use', 'Eutrophication', 'Ozone depletion', 'Acidification', 'Summer smog']
    const outlineWith = (method_ids: string[]): Outline => ({
      methods: METHODS,
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            {
              kind: 'comparison_matrix',
              id: 'c',
              title: 'Compare',
              show_as: 'table',
              width: 'full',
              digits: 3,
              aliases: ['@base', '@cases'],
              method_ids,
              base: null,
              bands: [],
              order: 'given',
            },
          ],
        },
      ],
    })

    it('names one chosen method on one line', () => {
      const view = renderAt('/', <Harness initial={outlineWith(['@method1'])} />)
      const details = view.container.querySelector('details') as HTMLDetailsElement
      expect(details).not.toBeNull()
      expect(details.open).toBe(false)
      expect(details.querySelector('summary')).toHaveTextContent('Climate change')
      view.unmount()
    })

    it('names three chosen methods on one line', () => {
      const view = renderAt('/', <Harness initial={outlineWith(['@method1', '@method2', '@method3'])} />)
      const details = view.container.querySelector('details') as HTMLDetailsElement
      expect(details.querySelector('summary')).toHaveTextContent('Climate change, Water use, Land use')
      view.unmount()
    })

    it('names at most three chosen methods and then and 4 more', () => {
      const view = renderAt(
        '/',
        <Harness initial={outlineWith(['@method1', '@method2', '@method3', '@method4', '@method5', '@method6', '@method7'])} />,
      )
      const details = view.container.querySelector('details') as HTMLDetailsElement
      expect(details.querySelector('summary')).toHaveTextContent('Climate change, Water use, Land use and 4 more')
      view.unmount()
    })

    it('names Every method when every method is chosen', () => {
      const view = renderAt('/', <Harness initial={outlineWith(['@methods'])} />)
      const details = view.container.querySelector('details') as HTMLDetailsElement
      expect(details.querySelector('summary')).toHaveTextContent('Every method')
      view.unmount()
    })

    it('says Sources and Methods and opens the checks under the summary', () => {
      const view = renderAt('/', <Harness initial={outlineWith(['@method1'])} />)
      const details = view.container.querySelector('details') as HTMLDetailsElement
      const card = details.closest('div.rounded-md') as HTMLElement
      expect(within(card).getByText('Sources')).not.toHaveClass('sr-only')
      expect(within(card).getByText('Methods')).not.toHaveClass('sr-only')
      const summary = details.querySelector('summary') as HTMLElement
      fireEvent.click(summary)
      expect(details.open).toBe(true)
      expect(within(card).getByRole('checkbox', { name: 'Climate change' })).toBeInTheDocument()
      view.unmount()
    })

    it('orders checked methods last and leaves the others as they stood', () => {
      const initial: Outline = {
        methods: ['Climate change', 'Water use', 'Land use'],
        groups: [
          {
            id: 'findings',
            title: 'Findings',
            description: '',
            place: 'section',
            entries: [
              {
                kind: 'comparison_matrix',
                id: 'c',
                title: 'Compare',
                show_as: 'table',
                width: 'full',
                digits: 3,
                aliases: ['@base', '@cases'],
                method_ids: ['@method2', '@method1'],
                base: null,
                bands: [],
                order: 'given',
              },
            ],
          },
        ],
      }
      renderAt('/', <Harness initial={initial} />)
      const card = screen.getByDisplayValue('Compare').closest('div.rounded-md') as HTMLElement
      fireEvent.click(card.querySelector('summary') as HTMLElement)
      fireEvent.click(within(card).getByRole('checkbox', { name: 'Land use' }))
      expect((currentOutline().groups[0].entries[0] as ComparisonBlock).method_ids).toEqual(['@method2', '@method1', '@method3'])
      fireEvent.click(within(card).getByRole('checkbox', { name: 'Water use' }))
      expect((currentOutline().groups[0].entries[0] as ComparisonBlock).method_ids).toEqual(['@method1', '@method3'])
    })
  })

  it('offers Opening on page 1 to one section alone and puts the opening first', () => {
    const initial: Outline = {
      methods: [],
      groups: [
        { id: 'a', title: 'First', description: '', place: 'section', entries: [] },
        { id: 'b', title: 'Second', description: '', place: 'section', entries: [] },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    const second = screen.getByRole('region', { name: 'Second' })
    const place = within(second).getByLabelText('Place')
    expect(within(place).getAllByRole('option').map((option) => option.textContent)).toEqual(['Section', 'Opening on page 1'])
    fireEvent.change(place, { target: { value: 'opening' } })
    expect(currentOutline().groups.map((group) => group.id)).toEqual(['b', 'a'])
    expect(currentOutline().groups[0].place).toBe('opening')
    expect(within(screen.getByRole('region', { name: 'Second' })).getByLabelText('Place')).toContainElement(screen.getByRole('option', { name: 'Opening on page 1' }))
    expect(within(screen.getByRole('region', { name: 'First' })).getByLabelText('Place').querySelectorAll('option')).toHaveLength(1)
    expect(within(screen.getByRole('region', { name: 'First' })).getByLabelText('Place')).toHaveTextContent('Section')
  })

  it('writes what an entry holds in the readable labels of the block settings', () => {
    const initial: Outline = {
      methods: ['Climate change'],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            { kind: 'comparison_matrix', id: 'both', title: 'Both', show_as: 'both', width: 'full', digits: 2, aliases: ['@base'], method_ids: [], base: null, bands: [], order: 'given' },
            { kind: 'portfolio_rollup', id: 'direct', title: 'Direct', show_as: 'chart', width: 'full', digits: 3, aliases: ['@base'], method_id: '@method1', by: 'direct_vs_upstream', order: 'chain' },
            { kind: 'contribution', id: 'split', title: 'Split', show_as: 'table', width: 'full', digits: 2, alias: '@base', method_id: '@method1', by: 'process', stage: null, order: 'ranked', top_n: 7, cutoff: 0.005, max_level: 2, max_nodes: 20 },
            { kind: 'contribution', id: 'sankey', title: 'Sankey', show_as: 'chart', width: 'full', digits: 1, alias: '@base', method_id: '@method1', by: 'sankey', stage: null, order: 'chain', top_n: 10, cutoff: 0.001, max_level: 3, max_nodes: 50 },
            { kind: 'sensitivity', id: 'spread', title: 'Spread', show_as: 'chart', width: 'full', digits: 3, alias: '@base', mode: 'monte_carlo', run_id: null, draw: 'interval' },
            { kind: 'sensitivity', id: 'curve', title: 'Curve', show_as: 'table', width: 'full', digits: 1, alias: '@base', mode: 'curve', run_id: null, draw: 'distribution' },
            { kind: 'parameter_table', id: 'params', title: 'Params', width: 'full', digits: 3, alias: '@base', names: null, only: 'uncertain', labels: {} },
            { kind: 'parameter_table', id: 'changed', title: 'Changed', width: 'full', digits: 1, alias: '@base', names: null, only: 'changed', labels: {} },
            { kind: 'stage_matrix', id: 'stages', title: 'Stages', width: 'full', digits: 3, alias: '@base', method_ids: ['@method1'], stages: null, labels: {}, total: true },
            { kind: 'stage_matrix', id: 'nototal', title: 'NoTotal', width: 'full', digits: 1, alias: '@base', method_ids: ['@method1'], stages: null, labels: {}, total: false },
            { kind: 'key_result', id: 'headline', title: 'Headline', width: 'full', alias: '@base', method_id: '@method1', digits: 4, per: 'unit', facts: [{ label: 'x', key: 'k' }] },
            { kind: 'compliance_gate', id: 'gate', title: 'Gate', width: 'full', checks: ['hash_currency', 'method_consistency'], required_metadata: {}, notices: [{ text: 'note', when: 'always' }] },
            { kind: 'difference_attribution', id: 'difference', title: 'Difference', show_as: 'chart', width: 'full', digits: 3, base_alias: '@base', other_alias: '@case', method_id: '@method1', by: 'stage' },
          ],
        },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    const lines: [string, string][] = [
      ['Both', 'Shown as a chart and a table, 2 digits'],
      ['Direct', 'Shown as a chart, by direct vs upstream, 3 digits'],
      ['Split', 'Shown as a table, by process, ordered ranked, 2 digits, top 7, cut-off 0.005, 2 levels, 20 nodes'],
      ['Sankey', 'Shown as a chart, by sankey diagram, 1 digit, top 10, cut-off 0.001, 3 levels, 50 nodes'],
      ['Spread', 'Shown as a chart, 3 digits, Monte Carlo, interval draw'],
      ['Curve', 'Shown as a table, 1 digit, a curve, distribution draw'],
      ['Params', '3 digits, only with a distribution'],
      ['Changed', '1 digit, only changed by a case'],
      ['Stages', '3 digits, with total'],
      ['NoTotal', '1 digit, without total'],
      ['Headline', '4 digits, per unit, 1 fact'],
      ['Gate', '2 checks'],
      ['Difference', 'Shown as a chart, by stage, 3 digits'],
    ]
    for (const [title, line] of lines) {
      const input = screen.getByDisplayValue(title)
      const card = input.closest('div.rounded-md') as HTMLElement
      expect(within(card).getByText(line)).toBeInTheDocument()
    }
  })

  it('places the section fields and entry controls side by side from 768 px of its own width', () => {
    renderAt('/', <Harness initial={BASE_OUTLINE} />)
    const outline = screen.getByRole('region', { name: 'Outline' })
    expect(outline).toHaveClass('@container')
    const title = screen.getAllByLabelText('Title of the section')[0]
    expect(title.closest('.grid')?.parentElement).toHaveClass('@3xl:grid-cols-2')
    const entryTitle = screen.getAllByLabelText('Title of the entry')[0]
    const card = entryTitle.closest('div.rounded-md') as HTMLElement
    expect(card.querySelector('[class*="@3xl:grid-cols-[repeat(auto-fit"]')).not.toBeNull()
  })

  it('draws the editor with no axe violation', async () => {
    const view = renderAt('/', <OutlineEditor outline={BASE_OUTLINE} refusal={null} onChange={vi.fn()} />)
    await expectNoAxeViolations(view.container)
  })

  it('prints each gate notice in full and removes only the notice pressed', async () => {
    const initial: Outline = {
      methods: [],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            {
              kind: 'compliance_gate',
              id: 'gate',
              title: 'Gate',
              width: 'full',
              checks: ['hash_currency'],
              required_metadata: {},
              notices: [
                { text: 'Este informe no ha sido revisado por un tercero.', when: 'always' },
                { text: 'Second notice text', when: 'failing' },
              ],
            },
          ],
        },
      ],
    }
    const view = renderAt('/', <Harness initial={initial} />)
    expect(screen.getByText('Prints in every report:')).toBeInTheDocument()
    expect(screen.getByText('Este informe no ha sido revisado por un tercero.')).toBeInTheDocument()
    expect(screen.getByText('Second notice text')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Remove the notice Este informe no ha…' }))
    expect(screen.queryByText('Este informe no ha sido revisado por un tercero.')).toBeNull()
    expect(screen.getByText('Second notice text')).toBeInTheDocument()
    expect(currentOutline().groups[0].entries[0]).toMatchObject({
      kind: 'compliance_gate',
      notices: [{ text: 'Second notice text', when: 'failing' }],
    })
    await expectNoAxeViolations(view.container)
  })

  it('draws no notice line nor button for a gate that holds none', () => {
    const initial: Outline = {
      methods: [],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            { kind: 'compliance_gate', id: 'gate', title: 'Gate', width: 'full', checks: [], required_metadata: {}, notices: [] },
          ],
        },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    expect(screen.queryByText('Prints in every report:')).toBeNull()
    expect(screen.queryByRole('button', { name: /Remove the notice/ })).toBeNull()
  })

  it('keeps the last method off while an entry names every method alone and lets it go when the entry is gone', () => {
    const initial: Outline = {
      methods: ['Climate change', 'Water use'],
      groups: [
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            {
              kind: 'comparison_matrix',
              id: 'every',
              title: 'Comparison',
              show_as: 'both',
              width: 'full',
              digits: 3,
              aliases: ['@base'],
              method_ids: ['@methods'],
              base: null,
              bands: [],
              order: 'given',
            },
          ],
        },
      ],
    }
    renderAt('/', <Harness initial={initial} />)
    const last = screen.getByLabelText('Method 2').closest('div') as HTMLElement
    expect(within(last).getByRole('button', { name: 'Remove' })).toBeDisabled()
    expect(within(last).getByText('Named by Comparison')).toBeInTheDocument()
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(entryRow(findings, 'Comparison')).getByRole('button', { name: 'Remove Comparison' }))
    expect(within(last).getByRole('button', { name: 'Remove' })).toBeEnabled()
  })
})
