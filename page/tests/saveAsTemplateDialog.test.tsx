import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from 'react-router-dom'
import { api, ApiError } from '@/api/client'
import type { Answer, HydratedReport, ReportAnswer, ReportTemplate, StoredTemplate } from '@/api/types'
import { SaveAsTemplateDialog } from '@/editors/reports/SaveAsTemplateDialog'
import { useUi } from '@/store/ui'
import { expectNoAxeViolations } from './axe'
import report from './fixtures/report.json'
import reportTemplate from './fixtures/report_template.json'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      server: vi.fn(async () => server),
      createReportTemplate: vi.fn(),
    },
  }
})

const held = report as unknown as ReportAnswer
const ID = held.value.document.id
const SAVED = (reportTemplate as Answer<StoredTemplate>).value.document

function Place() {
  return <output data-testid="place">{useLocation().pathname}</output>
}

function savedTemplate(): ReportTemplate {
  return structuredClone(SAVED)
}

function untitled(): HydratedReport {
  const copy = structuredClone(held.value)
  const block = copy.document.groups.flatMap((group) => group.blocks).find((one) => one.kind === 'narrative')
  if (block === undefined || block.kind !== 'narrative') throw new Error('the recorded report holds no narrative')
  block.title = ''
  block.body = 'Electricity and steel make most of the footprint.'
  return copy
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.createReportTemplate).mockResolvedValue({
    value: savedTemplate(),
    logged: { seq: 1, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'created the template' },
    view_url: null,
    hint: null,
  })
})

function opens(reportValue: HydratedReport = held.value) {
  const view = renderAt(
    '/',
    <>
      <SaveAsTemplateDialog report={reportValue} />
      <Place />
    </>,
  )
  const trigger = screen.getByRole('button', { name: 'Save as a template…' })
  fireEvent.click(trigger)
  return { view, trigger }
}

it('checks no narrative by default and labels prose by its title', () => {
  opens()
  const titled = screen.getByRole('checkbox', { name: 'What the footprint is made of' })
  expect(titled).not.toBeChecked()
  expect(screen.getByText('Any other prose becomes a prompt with its title')).toBeInTheDocument()
})

it('labels an untitled narrative by the first words of its body', () => {
  opens(untitled())
  expect(screen.getByRole('checkbox', { name: /Electricity and steel make/ })).not.toBeChecked()
})

it('names an untitled narrative of one bound figure by the words its block prints', () => {
  const copy = structuredClone(held.value)
  const block = copy.document.groups.flatMap((group) => group.blocks).find((one) => one.kind === 'narrative')
  const drawn = block === undefined ? undefined : copy.blocks[block.id]
  if (block === undefined || drawn === undefined || drawn.form !== 'prose' || drawn.runs === null) {
    throw new Error('the recorded report holds no hydrated narrative')
  }
  block.title = ''
  block.body = '{{score:widget:m_bff077f3bd}}'
  drawn.runs = [
    {
      kind: 'figure',
      text: '4.16 kg CO2-Eq',
      term: 'score:widget:m_bff077f3bd',
      derivation: 'the footprint',
      cites: [],
    },
  ]
  opens(copy)
  expect(screen.getByRole('checkbox', { name: '4.16 kg CO2-Eq' })).toBeInTheDocument()
  expect(screen.queryByRole('checkbox', { name: /\{\{/ })).toBeNull()
})

it('names an untitled narrative whose runs are null by the text its parts hold', () => {
  const copy = structuredClone(held.value)
  const block = copy.document.groups.flatMap((group) => group.blocks).find((one) => one.kind === 'narrative')
  const drawn = block === undefined ? undefined : copy.blocks[block.id]
  if (block === undefined || drawn === undefined || drawn.form !== 'prose') {
    throw new Error('the recorded report holds no hydrated narrative')
  }
  block.title = ''
  block.body = '{{score:widget:m_bff077f3bd}}'
  drawn.runs = null
  drawn.parts = [{ kind: 'text', text: 'One two three four five six seven' }]
  opens(copy)
  expect(screen.getByRole('checkbox', { name: 'One two three four five six' })).toBeInTheDocument()
})

it('names an untitled narrative of no drawn or part text by its kind name', () => {
  const copy = structuredClone(held.value)
  const block = copy.document.groups.flatMap((group) => group.blocks).find((one) => one.kind === 'narrative')
  const drawn = block === undefined ? undefined : copy.blocks[block.id]
  if (block === undefined || drawn === undefined || drawn.form !== 'prose') {
    throw new Error('the recorded report holds no hydrated narrative')
  }
  block.title = ''
  block.body = '{{score:widget:m_bff077f3bd}}'
  drawn.runs = null
  drawn.parts = [{ kind: 'placeholder', source: '{{score:widget:m_bff077f3bd}}', term: 'score:widget:m_bff077f3bd', printed: null }]
  opens(copy)
  expect(screen.getByRole('checkbox', { name: 'Text — prose with live figures' })).toBeInTheDocument()
  expect(screen.queryByRole('checkbox', { name: '' })).toBeNull()
})

it('draws no prose group where the report holds no prose written', () => {
  const copy = structuredClone(held.value)
  for (const group of copy.document.groups) {
    for (const block of group.blocks) if (block.kind === 'narrative') block.body = ''
  }
  opens(copy)
  expect(screen.queryByText('Prose to keep as it stands')).toBeNull()
  expect(screen.queryByText('Any other prose becomes a prompt with its title')).toBeNull()
})

it('stands each check level with its words', () => {
  opens()
  const checkbox = screen.getByRole('checkbox', { name: 'What the footprint is made of' })
  expect(checkbox.closest('label')).toHaveClass('items-center')
})

it('lists no narrative without a body', () => {
  const copy = structuredClone(held.value)
  const group = copy.document.groups.find((one) => one.place === 'section')
  const prose = copy.document.groups.flatMap((one) => one.blocks).find((one) => one.kind === 'narrative')
  if (group === undefined || prose === undefined || prose.kind !== 'narrative') throw new Error('the fixture holds no narrative')
  group.blocks.push({ ...prose, id: 'empty', title: 'Empty note', body: '' })
  opens(copy)
  expect(screen.queryByRole('checkbox', { name: 'Empty note' })).toBeNull()
})

it('requires a name and sends the checked ids with the report id, going to the template page', async () => {
  opens()
  const save = screen.getByRole('button', { name: 'Save' })
  expect(screen.getByLabelText('Name')).toBeRequired()
  expect(save).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Firm report' } })
  fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Standing' } })
  fireEvent.click(screen.getByRole('checkbox', { name: 'What the footprint is made of' }))
  expect(save).toBeEnabled()
  fireEvent.click(save)
  await waitFor(() =>
    expect(api.createReportTemplate).toHaveBeenCalledWith({
      actor: 'Carlos',
      name: 'Firm report',
      description: 'Standing',
      report_id: ID,
      standing: ['read'],
    }),
  )
  await waitFor(() => expect(screen.getByTestId('place')).toHaveTextContent('/templates/' + SAVED.id))
})

it('sends an empty standing list where no prose is checked', async () => {
  opens()
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Firm report' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() =>
    expect(api.createReportTemplate).toHaveBeenCalledWith({
      actor: 'Carlos',
      name: 'Firm report',
      description: '',
      report_id: ID,
      standing: [],
    }),
  )
})

it('shows a refusal at the foot of the dialog and beside the narrative whose id it names', async () => {
  const refused = 'read: the figure names a row, a parameter or a run, which belong to one report'
  vi.mocked(api.createReportTemplate).mockRejectedValue(
    new ApiError(400, { error: 'invalid', message: refused, details: {} }),
  )
  opens()
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Firm report' } })
  fireEvent.click(screen.getByRole('checkbox', { name: 'What the footprint is made of' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  const checkbox = screen.getByRole('checkbox', { name: 'What the footprint is made of' })
  const row = checkbox.closest('li') as HTMLElement
  expect(await within(row).findByText(refused)).toBeInTheDocument()
  expect(await screen.findByRole('alert')).toHaveTextContent(refused)
})

it('keeps the dialog no higher than the screen and scrolls inside it', () => {
  opens()
  expect(screen.getByRole('dialog')).toHaveClass('max-h-[calc(100dvh-2rem)]', 'overflow-y-auto')
})

it('says beside the off Save button that the page needs a name', async () => {
  useUi.setState({ person: null })
  opens()
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Firm report' } })
  expect(await screen.findByText('Add your name to the page to change a report.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
})

it('says nothing of a name beside Save while the page has one', () => {
  opens()
  expect(screen.queryByText('Add your name to the page to change a report.')).toBeNull()
})

it('closes on Escape and gives the focus back to its trigger', async () => {
  const { trigger } = opens()
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' })
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  await waitFor(() => expect(trigger).toHaveFocus())
})

it('draws the dialog and a refusal with no axe violation', async () => {
  const refused = 'read: the figure names a row, a parameter or a run, which belong to one report'
  vi.mocked(api.createReportTemplate).mockRejectedValue(
    new ApiError(400, { error: 'invalid', message: refused, details: {} }),
  )
  const { view } = opens()
  await expectNoAxeViolations(view.container)
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Firm report' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await screen.findByRole('alert')
  await expectNoAxeViolations(view.container)
})
