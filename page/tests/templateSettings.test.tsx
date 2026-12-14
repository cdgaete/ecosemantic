import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { api } from '@/api/client'
import type { HydratedReport, ReportAnswer, ReportDocument, ReportWritten } from '@/api/types'
import { TemplateSettings } from '@/editors/reports/TemplateSettings'
import report from './fixtures/report.json'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: { ...original.api, server: vi.fn(async () => ({ ...server, person: { id: 'carlos', name: 'Carlos' } })), updateReport: vi.fn() },
  }
})

const held = report as unknown as ReportAnswer
const LOST: HydratedReport = {
  ...held.value,
  document: { ...held.value.document, look: 'sepia' },
  look: { name: 'sepia', held: false, looks: held.value.look.looks },
}

function written(document: ReportDocument): ReportWritten<ReportDocument> {
  return {
    value: document,
    logged: { seq: 2, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'changed the report' },
    view_url: null,
    hint: null,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.updateReport).mockResolvedValue(written(held.value.document))
})

it('offers every look the server holds', () => {
  renderAt('/', <TemplateSettings report={held.value} />)
  const look = screen.getByLabelText('Look')
  expect(within(look).getAllByRole('option').map((option) => option.textContent)).toEqual(held.value.look.looks)
  expect(look).toHaveValue('plain')
})

it('marks the look a report names as one the server holds not', () => {
  renderAt('/', <TemplateSettings report={LOST} />)
  const look = screen.getByLabelText('Look')
  expect(look).toHaveValue('sepia')
  expect(within(look).getByRole('option', { name: 'sepia (not held)' })).toBeInTheDocument()
})

it('applies the look and a cover field', async () => {
  renderAt('/', <TemplateSettings report={held.value} />)
  fireEvent.change(screen.getByLabelText('Look'), { target: { value: 'technical' } })
  fireEvent.change(screen.getByLabelText('Client'), { target: { value: 'Codelco' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: null,
      base: held.value.seq,
      look: 'technical',
      cover: { client: 'Codelco', author: '', version: '', date: '' },
    }),
  )
})

it('links to the page the brand is set on', () => {
  renderAt('/', <TemplateSettings report={held.value} />)
  expect(screen.getByRole('link', { name: 'Set the brand\u2026' })).toHaveAttribute('href', '/brand')
})
