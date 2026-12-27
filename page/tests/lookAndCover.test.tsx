import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { api } from '@/api/client'
import type { Brand, HydratedReport, ReportAnswer, ReportDocument, ReportWritten } from '@/api/types'
import { LookAndCover } from '@/editors/reports/LookAndCover'
import { expectNoAxeViolations } from './axe'
import report from './fixtures/report.json'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      server: vi.fn(async () => ({ ...server, person: { id: 'carlos', name: 'Carlos' } })),
      brand: vi.fn(),
      updateReport: vi.fn(),
      reportTemplates: vi.fn(),
    },
  }
})

const BRAND: Brand = { name: 'Acme', primary: '#112233', accent: '#445566', logo: null }
const held = report as unknown as ReportAnswer
const EMPTY = held.value.document.settings

function written(document: ReportDocument): ReportWritten<ReportDocument> {
  return {
    value: document,
    logged: { seq: 2, timestamp: '2026-12-12T13:05:27.970449Z', actor: { id: null, kind: 'person', name: 'Carlos' }, message: 'changed the report' },
    view_url: null,
    hint: null,
  }
}

function withTemplate(template: { look: string; settings: typeof EMPTY }): HydratedReport {
  return {
    ...held.value,
    document: {
      ...held.value.document,
      template: { id: 'template-id', revision: 3, name: 'Firm report', look: template.look, settings: template.settings },
    },
    look: { ...held.value.look, name: template.look, held: true, under: template.look },
  }
}

function withoutTemplate(): HydratedReport {
  const copy = structuredClone(held.value)
  copy.document.template = null
  return copy
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.brand).mockResolvedValue(BRAND)
  vi.mocked(api.updateReport).mockResolvedValue(written(held.value.document))
  vi.mocked(api.reportTemplates).mockResolvedValue({ value: [], hint: null, view_url: null })
})

it('reads the unstated look as the core draws it with report.look.under and sends no look and no settings', async () => {
  renderAt('/', <LookAndCover report={withoutTemplate()} />)
  const look = await screen.findByLabelText('Look')
  expect(within(look).getByRole('option', { name: 'plain, as the core draws it' })).toBeInTheDocument()
  expect(within(look).queryByRole('option', { name: 'As the look has it' })).toBeNull()
  expect(look).toHaveValue('')
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: null,
      base: held.value.seq,
      language: 'en',
      look: '',
      cover: { client: '', author: '', version: '', date: '' },
      settings: EMPTY,
    }),
  )
})

it('reads the unstated look as the template has it with report.look.under when the report took a template', async () => {
  renderAt('/', <LookAndCover report={withTemplate({ look: 'briefing', settings: EMPTY })} />)
  const look = await screen.findByLabelText('Look')
  expect(within(look).getByRole('option', { name: 'briefing, as the template has it' })).toBeInTheDocument()
  expect(look).toHaveValue('')
  expect(within(look).queryByRole('option', { name: 'As the look has it' })).toBeNull()
})

it('adds not held to the unstated look where the server holds not report.look.under', async () => {
  const lost: HydratedReport = {
    ...withoutTemplate(),
    look: { ...held.value.look, under: 'archived', looks: held.value.look.looks },
  }
  const view = renderAt('/', <LookAndCover report={lost} />)
  const look = await screen.findByLabelText('Look')
  expect(within(look).getByRole('option', { name: 'archived (not held), as the core draws it' })).toBeInTheDocument()
  view.unmount()
  const templated: HydratedReport = {
    ...withTemplate({ look: 'briefing', settings: EMPTY }),
    look: { ...held.value.look, name: 'briefing', held: true, under: 'archived', looks: held.value.look.looks },
  }
  renderAt('/', <LookAndCover report={templated} />)
  const again = await screen.findByLabelText('Look')
  expect(within(again).getByRole('option', { name: 'archived (not held), as the template has it' })).toBeInTheDocument()
})

it('names a look the server lacks not held before the template it stands under', async () => {
  const lost: HydratedReport = {
    ...withTemplate({ look: 'briefing', settings: EMPTY }),
    look: { ...held.value.look, name: 'briefing', held: true, under: 'sepia', looks: held.value.look.looks },
  }
  renderAt('/', <LookAndCover report={lost} />)
  const look = await screen.findByLabelText('Look')
  expect(within(look).getByRole('option', { name: 'sepia (not held), as the template has it' })).toBeInTheDocument()
})

it('keeps the settings unstated option as the look has it with no template and the template has it with one', async () => {
  const view = renderAt('/', <LookAndCover report={withoutTemplate()} />)
  const size = await screen.findByLabelText('Text size')
  expect(within(size).getByRole('option', { name: 'As the look has it' })).toBeInTheDocument()
  view.unmount()
  renderAt('/', <LookAndCover report={withTemplate({ look: 'briefing', settings: EMPTY })} />)
  const sizeAgain = await screen.findByLabelText('Text size')
  expect(within(sizeAgain).getByRole('option', { name: 'As the template has it' })).toBeInTheDocument()
})

it('keeps the words of a look of its own that the server holds not', async () => {
  const lost: HydratedReport = {
    ...held.value,
    document: { ...held.value.document, look: 'sepia' },
    look: { name: 'sepia', held: false, under: 'plain', looks: held.value.look.looks, settings: held.value.look.settings },
  }
  renderAt('/', <LookAndCover report={lost} />)
  const look = await screen.findByLabelText('Look')
  expect(look).toHaveValue('sepia')
  expect(within(look).getByRole('option', { name: 'sepia (not held)' })).toBeInTheDocument()
})

it('lists the report sections and no opening under Appendix starts at', async () => {
  renderAt('/', <LookAndCover report={withoutTemplate()} />)
  const appendix = await screen.findByLabelText('Appendix starts at')
  expect(within(appendix).getAllByRole('option').map((option) => option.textContent)).toEqual([
    'As the look has it',
    '1 Findings',
  ])
  expect(within(appendix).queryByRole('option', { name: /Overview/ })).toBeNull()
})

it('sends null when a setting is set back to As the template has it', async () => {
  renderAt('/', <LookAndCover report={withTemplate({ look: 'editorial', settings: EMPTY })} />)
  const size = await screen.findByLabelText('Text size')
  fireEvent.change(size, { target: { value: 'large' } })
  fireEvent.change(size, { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(held.value.document.id, {
      actor: null,
      base: held.value.seq,
      language: 'en',
      look: '',
      cover: { client: '', author: '', version: '', date: '' },
      settings: EMPTY,
    }),
  )
})

it('applies the language, look, cover and settings as one write', async () => {
  renderAt('/', <LookAndCover report={held.value} />)
  const language = await screen.findByLabelText('Language')
  expect(within(language).getAllByRole('option').map((option) => option.textContent)).toEqual(['English', 'Español'])
  fireEvent.change(language, { target: { value: 'es' } })
  fireEvent.change(screen.getByLabelText('Look'), { target: { value: 'technical' } })
  fireEvent.change(screen.getByLabelText('Text size'), { target: { value: 'large' } })
  fireEvent.change(screen.getByLabelText('Client'), { target: { value: 'Codelco' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() => expect(api.updateReport).toHaveBeenCalledTimes(1))
  expect(api.updateReport).toHaveBeenCalledWith(held.value.document.id, {
    actor: null,
    base: held.value.seq,
    language: 'es',
    look: 'technical',
    cover: { client: 'Codelco', author: '', version: '', date: '' },
    settings: { ...EMPTY, text_size: 'large' },
  })
})

it('offers Keep mine when a version arrives while a setting is touched', async () => {
  const first = held.value
  const advanced: HydratedReport = {
    ...first,
    seq: first.seq + 1,
    document: { ...first.document, cover: { ...first.document.cover, client: 'Another' } },
  }
  function Host() {
    const [current, setCurrent] = useState(first)
    return (
      <>
        <LookAndCover report={current} />
        <button type="button" onClick={() => setCurrent(advanced)}>
          Advance
        </button>
      </>
    )
  }
  renderAt('/', <Host />)
  fireEvent.change(await screen.findByLabelText('Text size'), { target: { value: 'large' } })
  fireEvent.click(screen.getByRole('button', { name: 'Advance' }))
  expect(await screen.findByText('This look and cover changed while you edited it')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Keep mine' }))
  expect(screen.queryByText('This look and cover changed while you edited it')).toBeNull()
  expect(screen.getByLabelText('Text size')).toHaveValue('large')
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(first.document.id, {
      actor: null,
      base: first.seq + 1,
      language: 'en',
      look: '',
      cover: { client: 'Another', author: '', version: '', date: '' },
      settings: { ...EMPTY, text_size: 'large' },
    }),
  )
})

it('keeps the typed client and takes the look and settings of a template taken meanwhile', async () => {
  const first = withoutTemplate()
  const advanced: HydratedReport = {
    ...first,
    seq: first.seq + 1,
    document: {
      ...first.document,
      template: held.value.document.template,
      settings: { ...EMPTY, text_size: 'large' },
    },
    look: { ...first.look, name: 'plain', held: true, under: 'plain' },
  }
  function Host() {
    const [current, setCurrent] = useState(first)
    return (
      <>
        <LookAndCover report={current} />
        <button type="button" onClick={() => setCurrent(advanced)}>
          Advance
        </button>
      </>
    )
  }
  renderAt('/', <Host />)
  fireEvent.change(await screen.findByLabelText('Client'), { target: { value: 'Codelco' } })
  fireEvent.click(screen.getByRole('button', { name: 'Advance' }))
  expect(await screen.findByText('This look and cover changed while you edited it')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Keep mine' }))
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(api.updateReport).toHaveBeenCalledWith(first.document.id, {
      actor: null,
      base: first.seq + 1,
      language: 'en',
      look: '',
      cover: { client: 'Codelco', author: '', version: '', date: '' },
      settings: { ...EMPTY, text_size: 'large' },
    }),
  )
})

it('names the panel Look and cover and reads no word Template', async () => {
  renderAt('/', <LookAndCover report={held.value} />)
  const panel = await screen.findByRole('region', { name: 'Look and cover' })
  expect(within(panel).getByText('Look and cover')).toBeInTheDocument()
  await screen.findByLabelText('Look')
  expect(screen.queryAllByText(/Template/)).toEqual([])
})

it('draws the template picker at the top of the panel', async () => {
  renderAt('/', <LookAndCover report={withoutTemplate()} />)
  expect(await screen.findByText('No template is kept yet')).toBeInTheDocument()
})

it('draws the panel with no axe violation', async () => {
  const view = renderAt('/', <LookAndCover report={held.value} />)
  await screen.findByLabelText('Look')
  await expectNoAxeViolations(view.container)
})

it('puts the labels of the form, the language and the cover fields in one 120 px column', async () => {
  renderAt('/', <LookAndCover report={withoutTemplate()} />)
  await screen.findByLabelText('Look')
  for (const name of ['Language', 'Look', 'Text size', 'Client', 'Author', 'Version', 'Date', 'Appendix starts at']) {
    const label = screen.getByText(name)
    const row = label.closest('.grid')
    expect(row).toHaveClass('grid-cols-[120px_minmax(0,1fr)]')
  }
})

it('cuts a look too long with an ellipsis and leaves room at the right for the arrow', async () => {
  renderAt('/', <LookAndCover report={withoutTemplate()} />)
  expect(await screen.findByLabelText('Look')).toHaveClass('truncate', 'pr-6')
  expect(screen.getByLabelText('Text size')).toHaveClass('truncate', 'pr-6')
})

it('links to the page the brand is set on', async () => {
  renderAt('/', <LookAndCover report={held.value} />)
  await screen.findByLabelText('Look')
  expect(screen.getByRole('link', { name: 'Set the brand\u2026' })).toHaveAttribute('href', '/brand')
})
