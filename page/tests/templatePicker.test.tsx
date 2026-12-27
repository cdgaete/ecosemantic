import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { api, ApiError } from '@/api/client'
import { clearUndoOffer, useUndoOffer } from '@/api/undoOffers'
import type {
  Answer,
  HydratedReport,
  ReportAnswer,
  ReportDocument,
  ReportWritten,
  TemplateSummary,
} from '@/api/types'
import { TemplatePicker } from '@/editors/reports/TemplatePicker'
import { paths } from '@/lib/paths'
import { useUi } from '@/store/ui'
import { expectNoAxeViolations } from './axe'
import report from './fixtures/report.json'
import reportTemplates from './fixtures/report_templates.json'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      server: vi.fn(async () => server),
      reportTemplates: vi.fn(),
      updateReport: vi.fn(),
      restoreReport: vi.fn(),
    },
  }
})

const held = report as unknown as ReportAnswer
const EMPTY = held.value.document.settings
const LISTING = reportTemplates as Answer<TemplateSummary[]>
const FIRM = LISTING.value.find((one) => one.name === 'Firm report') as TemplateSummary
const BRIEF = LISTING.value.find((one) => one.name === 'Brief report') as TemplateSummary

function summary(changes: Partial<TemplateSummary> = {}): TemplateSummary {
  return { ...FIRM, ...changes }
}

function listed(templates: TemplateSummary[]): Answer<TemplateSummary[]> {
  return { value: templates, hint: null, view_url: null }
}

function reportWith(changes: Partial<HydratedReport['document']>): HydratedReport {
  const copy = structuredClone(held.value)
  copy.document = { ...copy.document, ...changes }
  return copy
}

function withoutTemplate(changes: Partial<HydratedReport['document']> = {}): HydratedReport {
  return reportWith({ template: null, ...changes })
}

function written(document: ReportDocument, seq = 4): ReportWritten<ReportDocument> {
  return {
    value: document,
    logged: { seq, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'took the template' },
    view_url: null,
    hint: null,
  }
}

function UndoOffer({ reportId }: { reportId: string }) {
  const offer = useUndoOffer(reportId)
  if (offer === null) return <p>no undo offered</p>
  return (
    <button type="button" onClick={offer.undo}>
      {'undo offered: ' + offer.said + ' base ' + offer.base + ' seq ' + String(offer.seq)}
    </button>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  clearUndoOffer(held.value.document.id)
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([]))
  vi.mocked(api.updateReport).mockResolvedValue(written(held.value.document))
  vi.mocked(api.restoreReport).mockResolvedValue(written(held.value.document, 5))
})

it('draws no template kept yet and a link to the templates page when none is held', async () => {
  renderAt('/', <TemplatePicker report={withoutTemplate()} />)
  expect(await screen.findByText('No template is kept yet')).toBeInTheDocument()
  expect(screen.queryByText('Loading…')).toBeNull()
  expect(screen.getByRole('link', { name: 'Report templates\u2026' })).toHaveAttribute('href', '/templates')
  expect(paths.templates()).toBe('/templates')
  expect(paths.template('tpl-firm')).toBe('/templates/tpl-firm')
  expect(screen.queryByLabelText('Template')).toBeNull()
})

it('says Loading while the listing is read and no no-template line', async () => {
  vi.mocked(api.reportTemplates).mockImplementation(() => new Promise<never>(() => undefined))
  renderAt('/', <TemplatePicker report={withoutTemplate()} />)
  expect(await screen.findByText('Loading…')).toBeInTheDocument()
  expect(screen.queryByText('No template is kept yet')).toBeNull()
  expect(screen.queryByLabelText('Template')).toBeNull()
})

it('prints the listing error in place of no template kept yet', async () => {
  vi.mocked(api.reportTemplates).mockRejectedValue(
    new ApiError(500, { error: 'server', message: 'the templates could not be read', details: {} }),
  )
  renderAt('/', <TemplatePicker report={withoutTemplate()} />)
  expect(await screen.findByText('the templates could not be read')).toBeInTheDocument()
  expect(screen.queryByText('No template is kept yet')).toBeNull()
  expect(screen.queryByText('Loading…')).toBeNull()
})

it('prints the listing error while a template is held and says Loading while it is read', async () => {
  vi.mocked(api.reportTemplates).mockImplementation(() => new Promise<never>(() => undefined))
  const view = renderAt('/', <TemplatePicker report={held.value} />)
  expect(await screen.findByText('Loading…')).toBeInTheDocument()
  view.unmount()
  vi.mocked(api.reportTemplates).mockRejectedValue(
    new ApiError(500, { error: 'server', message: 'the templates could not be read', details: {} }),
  )
  renderAt('/', <TemplatePicker report={held.value} />)
  expect(await screen.findByText('the templates could not be read')).toBeInTheDocument()
})

it('offers a select of the templates held by name with the look in brackets and Take it', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(
    listed([...LISTING.value, summary({ id: 'tpl-old', name: 'Old', look: 'plain', retired: true })]),
  )
  renderAt('/', <TemplatePicker report={withoutTemplate()} />)
  const select = await screen.findByLabelText('Template')
  expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual([
    'Brief report (briefing)',
    'Firm report (plain)',
  ])
  expect(screen.getByRole('button', { name: 'Take it' })).toBeInTheDocument()
})

it('names the template held as a link with its revision and its controls', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed(LISTING.value))
  renderAt('/', <TemplatePicker report={held.value} />)
  const link = await screen.findByRole('link', { name: 'Firm report' })
  expect(link).toHaveAttribute('href', '/templates/' + FIRM.id)
  expect(screen.getByText('revision 1')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^Take revision/ })).toBeNull()
  expect(await screen.findByRole('button', { name: 'Take another\u2026' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Take it off' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Add its sections\u2026' })).toBeInTheDocument()
  expect(screen.queryByLabelText('Template')).toBeNull()
})

it('offers Take another only where the listing holds another template', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  const view = renderAt('/', <TemplatePicker report={held.value} />)
  await waitFor(() => expect(screen.queryByText('Loading…')).toBeNull())
  expect(screen.queryByRole('button', { name: 'Take another\u2026' })).toBeNull()
  view.unmount()
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary(), BRIEF]))
  renderAt('/', <TemplatePicker report={held.value} />)
  expect(await screen.findByRole('button', { name: 'Take another\u2026' })).toBeInTheDocument()
})

it('stands the clears line over the taking only while a later revision is offered or another is chosen', async () => {
  const line = 'Taking it clears the look and the settings this report states.'
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  const view = renderAt('/', <TemplatePicker report={reportWith({ look: 'technical' })} />)
  await waitFor(() => expect(screen.queryByText('Loading…')).toBeNull())
  expect(screen.queryByText(line)).toBeNull()
  view.unmount()
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary({ revision: 2 })]))
  const later = renderAt('/', <TemplatePicker report={reportWith({ look: 'technical' })} />)
  const revision = await screen.findByRole('button', { name: 'Take revision 2' })
  const aboveRevision = screen.getByText(line)
  expect(aboveRevision.compareDocumentPosition(revision) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  later.unmount()
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary(), BRIEF]))
  renderAt('/', <TemplatePicker report={reportWith({ look: 'technical' })} />)
  await screen.findByRole('button', { name: 'Take another\u2026' })
  expect(screen.queryByText(line)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Take another\u2026' }))
  const take = await screen.findByRole('button', { name: 'Take it' })
  const aboveTake = screen.getByText(line)
  expect(aboveTake.compareDocumentPosition(take) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

it('stands no clears line over a later revision when the report states neither look nor settings', async () => {
  const line = 'Taking it clears the look and the settings this report states.'
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary({ revision: 2 })]))
  renderAt('/', <TemplatePicker report={reportWith({ look: null, settings: EMPTY })} />)
  expect(await screen.findByRole('button', { name: 'Take revision 2' })).toBeInTheDocument()
  expect(screen.queryByText(line)).toBeNull()
})

it('puts the template select label in the 120 px column', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  renderAt('/', <TemplatePicker report={withoutTemplate()} />)
  const label = await screen.findByText('Template')
  expect(label.closest('div')).toHaveClass('grid-cols-[120px_minmax(0,1fr)]')
  expect(screen.getByLabelText('Template')).toHaveClass('truncate', 'pr-6')
})

it('offers a later revision, never an equal one nor a retired one', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary({ revision: 2 })]))
  const view = renderAt('/', <TemplatePicker report={held.value} />)
  expect(await screen.findByRole('button', { name: 'Take revision 2' })).toBeInTheDocument()
  view.unmount()
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary(), BRIEF]))
  const equal = renderAt('/', <TemplatePicker report={held.value} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Take another\u2026' }))
  await screen.findByRole('option', { name: 'Brief report (briefing)' })
  expect(screen.queryByRole('button', { name: /^Take revision/ })).toBeNull()
  equal.unmount()
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary({ revision: 2, retired: true }), BRIEF]))
  renderAt('/', <TemplatePicker report={held.value} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Take another\u2026' }))
  await screen.findByRole('option', { name: 'Brief report (briefing)' })
  expect(screen.queryByRole('button', { name: /^Take revision/ })).toBeNull()
})

it('shows the select of other templates under Take another and takes the chosen one', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed(LISTING.value))
  renderAt('/', <TemplatePicker report={held.value} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Take another\u2026' }))
  const select = await screen.findByLabelText('Template')
  expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['Brief report (briefing)'])
  fireEvent.click(screen.getByRole('button', { name: 'Take it' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      template: BRIEF.id,
    }),
  )
})

it('takes a template from the select at the seq on screen', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  renderAt('/', <TemplatePicker report={withoutTemplate()} />)
  await screen.findByLabelText('Template')
  fireEvent.click(screen.getByRole('button', { name: 'Take it' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      template: FIRM.id,
    }),
  )
})

it('takes a later revision at the seq on screen and takes it off with an empty template', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary({ revision: 2 })]))
  renderAt('/', <TemplatePicker report={held.value} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Take revision 2' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      template: FIRM.id,
    }),
  )
  fireEvent.click(screen.getByRole('button', { name: 'Take it off' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenLastCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: held.value.seq,
      template: '',
    }),
  )
})

it('offers Undo for a taking and restores the seq before', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  vi.mocked(api.updateReport).mockResolvedValue(written(held.value.document, 7))
  renderAt(
    '/',
    <>
      <TemplatePicker report={withoutTemplate()} />
      <UndoOffer reportId={held.value.document.id} />
    </>,
  )
  fireEvent.click(await screen.findByRole('button', { name: 'Take it' }))
  const offered = await screen.findByRole('button', { name: 'undo offered: Took the template Firm report base 7 seq 6' })
  fireEvent.click(offered)
  await waitFor(() =>
    expect(api.restoreReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: 'Carlos',
      base: 7,
      seq: 6,
    }),
  )
})

it('names the taking off in the Undo it offers', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  vi.mocked(api.updateReport).mockResolvedValue(written(held.value.document, 7))
  renderAt(
    '/',
    <>
      <TemplatePicker report={held.value} />
      <UndoOffer reportId={held.value.document.id} />
    </>,
  )
  fireEvent.click(await screen.findByRole('button', { name: 'Take it off' }))
  expect(
    await screen.findByRole('button', { name: 'undo offered: Took the template off base 7 seq 6' }),
  ).toBeInTheDocument()
})

it('says what a taking clears with a look of its own, with a setting of its own, and not without either', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  const line = 'Taking it clears the look and the settings this report states.'
  const look = renderAt('/', <TemplatePicker report={withoutTemplate({ look: 'technical' })} />)
  expect(await screen.findByText(line)).toBeInTheDocument()
  look.unmount()
  const setting = renderAt('/', <TemplatePicker report={withoutTemplate({ settings: { ...EMPTY, text_size: 'large' } })} />)
  expect(await screen.findByText(line)).toBeInTheDocument()
  setting.unmount()
  renderAt('/', <TemplatePicker report={withoutTemplate({ look: null, settings: EMPTY })} />)
  await screen.findByLabelText('Template')
  expect(screen.queryByText(line)).toBeNull()
})

it('shows the refusal of a template retired meanwhile under the picker', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([summary()]))
  vi.mocked(api.updateReport).mockRejectedValue(
    new ApiError(409, { error: 'conflict', message: 'the template was retired', details: {} }),
  )
  renderAt('/', <TemplatePicker report={withoutTemplate()} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Take it' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('the template was retired')
})

it('reads the listing again when the panel opens', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed([]))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  function Opening() {
    const [open, setOpen] = useState(true)
    return (
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <button type="button" onClick={() => setOpen((was) => !was)}>
            Toggle
          </button>
          {open ? <TemplatePicker report={withoutTemplate()} /> : null}
        </MemoryRouter>
      </QueryClientProvider>
    )
  }
  render(<Opening />)
  await waitFor(() => expect(api.reportTemplates).toHaveBeenCalledTimes(1))
  fireEvent.click(screen.getByRole('button', { name: 'Toggle' }))
  fireEvent.click(screen.getByRole('button', { name: 'Toggle' }))
  await waitFor(() => expect(api.reportTemplates).toHaveBeenCalledTimes(2))
})

it('draws the picker with no axe violation', async () => {
  vi.mocked(api.reportTemplates).mockResolvedValue(listed(LISTING.value))
  const view = renderAt('/', <TemplatePicker report={reportWith({ look: 'technical' })} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Take another\u2026' }))
  await screen.findByLabelText('Template')
  await expectNoAxeViolations(view.container)
})
