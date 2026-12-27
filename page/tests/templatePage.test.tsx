import { useQueryClient } from '@tanstack/react-query'
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Link, Route, Routes } from 'react-router-dom'
import { ApiError, api } from '@/api/client'
import { keys } from '@/api/queries'
import type { Answer, Brand, ReportTemplate, StoredTemplate } from '@/api/types'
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

const ID = 'bf97dcdc-7031-42a9-be61-d46d43baa8c5'

const EMPTY_SETTINGS = {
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

const DOCUMENT: ReportTemplate = {
  id: ID,
  name: 'Firm report',
  description: "The firm's sections",
  language: 'en',
  look: 'plain',
  settings: EMPTY_SETTINGS,
  outline: {
    methods: [],
    groups: [
      { id: 'opening', title: 'Opening', description: '', place: 'opening', entries: [] },
      { id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] },
    ],
  },
}

const LOGGED = {
  seq: 1,
  timestamp: '2026-12-25T04:05:25.464006Z',
  actor: { id: null, kind: 'person' as const, name: 'Carlos' },
  message: 'created the template',
}

const STORED: StoredTemplate = { document: DOCUMENT, log: [LOGGED], retired: false }
const BRAND: Brand = { name: 'Acme', primary: '#112233', accent: '#445566', logo: null }

function answer(value: StoredTemplate): Answer<StoredTemplate> {
  return { value, hint: null, view_url: null }
}

function atTemplate(ui = <TemplatePage />) {
  return renderAt(
    '/templates/' + ID,
    <Routes>
      <Route path="/templates/:id" element={ui} />
    </Routes>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.brand).mockResolvedValue(BRAND)
  vi.mocked(api.reportTemplate).mockResolvedValue(answer(STORED))
  vi.mocked(api.updateReportTemplate).mockResolvedValue({} as never)
  vi.mocked(api.reportLooks).mockResolvedValue({ looks: ['briefing', 'declaration', 'editorial', 'plain', 'sheet', 'technical'] })
})

describe('the report template page', () => {
  it('holds the name, description, language, look and settings with a look always stated', async () => {
    atTemplate()
    expect(await screen.findByLabelText('Name')).toHaveValue('Firm report')
    expect(screen.getByLabelText('Description')).toHaveValue("The firm's sections")
    const language = screen.getByLabelText('Language')
    expect(language).toHaveValue('en')
    expect(within(language).getAllByRole('option').map((option) => option.textContent)).toEqual(['English', 'Español'])
    const look = screen.getByLabelText('Look')
    expect(look).toHaveValue('plain')
    expect(within(look).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'briefing',
      'declaration',
      'editorial',
      'plain',
      'sheet',
      'technical',
    ])
    expect(within(screen.getByLabelText('Text size')).getByRole('option', { name: 'As the look has it' })).toBeInTheDocument()
    const appendix = screen.getByLabelText('Appendix starts at')
    expect(within(appendix).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'As the look has it',
      'Findings',
    ])
  })

  it('sends three changed fields in one write with the revision on screen as base', async () => {
    atTemplate()
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Firm report 2026' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Standing sections' } })
    fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'es' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReportTemplate).toHaveBeenCalledTimes(1))
    expect(api.updateReportTemplate).toHaveBeenCalledWith(ID, {
      actor: 'Carlos',
      base: 1,
      name: 'Firm report 2026',
      description: 'Standing sections',
      language: 'es',
    })
  })

  it('sends a changed look and changed settings with only those fields', async () => {
    atTemplate()
    await screen.findByLabelText('Look')
    fireEvent.change(screen.getByLabelText('Look'), { target: { value: 'editorial' } })
    fireEvent.change(screen.getByLabelText('Text size'), { target: { value: 'large' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() =>
      expect(api.updateReportTemplate).toHaveBeenCalledWith(ID, {
        actor: 'Carlos',
        base: 1,
        look: 'editorial',
        settings: { ...EMPTY_SETTINGS, text_size: 'large' },
      }),
    )
  })

  it('offers Keep mine and Take the current one when a revision is written meanwhile, and Keep mine writes on its base', async () => {
    function Host() {
      const client = useQueryClient()
      return (
        <>
          <TemplatePage />
          <button
            type="button"
            onClick={() =>
              client.setQueryData(
                keys.reportTemplate(ID),
                answer({
                  ...STORED,
                  document: { ...DOCUMENT, name: 'Firm report v2' },
                  log: [LOGGED, { ...LOGGED, seq: 2, message: 'changed the template' }],
                }),
              )
            }
          >
            Advance
          </button>
        </>
      )
    }
    atTemplate(<Host />)
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByRole('button', { name: 'Advance' }))
    expect(await screen.findByText('This template changed while you edited it')).toBeInTheDocument()
    const bar = screen.getByRole('button', { name: 'Apply' }).parentElement as HTMLElement
    expect(within(bar).getByText('This template changed while you edited it')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Keep mine' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Keep mine' }))
    expect(screen.queryByText('This template changed while you edited it')).toBeNull()
    expect(screen.getByLabelText('Name')).toHaveValue('Mine')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() =>
      expect(api.updateReportTemplate).toHaveBeenCalledWith(ID, { actor: 'Carlos', base: 2, name: 'Mine' }),
    )
  })

  it('takes the current one when a revision is written meanwhile and leaves nothing to write', async () => {
    function Host() {
      const client = useQueryClient()
      return (
        <>
          <TemplatePage />
          <button
            type="button"
            onClick={() =>
              client.setQueryData(
                keys.reportTemplate(ID),
                answer({
                  ...STORED,
                  document: { ...DOCUMENT, name: 'Firm report v2' },
                  log: [LOGGED, { ...LOGGED, seq: 2, message: 'changed the template' }],
                }),
              )
            }
          >
            Advance
          </button>
        </>
      )
    }
    atTemplate(<Host />)
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByRole('button', { name: 'Advance' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Take the current one' }))
    expect(screen.queryByText('This template changed while you edited it')).toBeNull()
    expect(screen.getByLabelText('Name')).toHaveValue('Firm report v2')
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    expect(api.updateReportTemplate).not.toHaveBeenCalled()
  })

  it('says a retired template is retired, offers no form to write and brings it back', async () => {
    let retired = true
    vi.mocked(api.reportTemplate).mockImplementation(async () => answer({ ...STORED, retired }))
    vi.mocked(api.updateReportTemplate).mockImplementation(async () => {
      retired = false
      return {} as never
    })
    atTemplate()
    expect(await screen.findByText('This template is retired')).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toBeDisabled()
    expect(screen.getByLabelText('Description')).toBeDisabled()
    expect(screen.getByLabelText('Language')).toBeDisabled()
    expect(screen.getByLabelText('Look')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Apply' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Bring back Firm report' }))
    await waitFor(() =>
      expect(api.updateReportTemplate).toHaveBeenCalledWith(ID, { actor: 'Carlos', base: 1, retired: false }),
    )
    await waitFor(() => expect(screen.getByLabelText('Name')).toBeEnabled())
    expect(screen.getByRole('button', { name: 'Apply' })).toBeInTheDocument()
  })

  it('says so when no template has the id and links back to the list', async () => {
    vi.mocked(api.reportTemplate).mockRejectedValue(
      new ApiError(404, { error: 'not_found', message: 'no report template is held at this address', details: {} }),
    )
    atTemplate()
    expect(await screen.findByRole('alert')).toHaveTextContent('no report template is held at this address')
    expect(screen.getByRole('link', { name: 'Back to report templates' })).toHaveAttribute('href', '/templates')
  })

  it('says Loading… while the template has not answered', async () => {
    let brandAnswered = false
    vi.mocked(api.brand).mockImplementation(async () => {
      brandAnswered = true
      return BRAND
    })
    vi.mocked(api.reportTemplate).mockImplementation(() => new Promise(() => undefined))
    atTemplate()
    await waitFor(() => expect(brandAnswered).toBe(true))
    await act(async () => {
      await new Promise((settled) => setTimeout(settled, 0))
    })
    expect(screen.getAllByText('Loading…').length).toBeGreaterThan(0)
  })

  it('prints the error a failed brand read answers', async () => {
    vi.mocked(api.brand).mockRejectedValue(
      new ApiError(500, { error: 'server', message: 'the brand could not be read', details: {} }),
    )
    atTemplate()
    expect(await screen.findByRole('alert')).toHaveTextContent('the brand could not be read')
  })

  it('prints the refusal of a write beside the form', async () => {
    vi.mocked(api.updateReportTemplate).mockRejectedValue(
      new ApiError(409, { error: 'conflict', message: 'the template changed since it was read', details: {} }),
    )
    atTemplate()
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('the template changed since it was read')
  })

  it('puts Settings and Outline in two sections over one draft and keeps Apply and Reset in a sticky foot bar', async () => {
    atTemplate()
    await screen.findByLabelText('Name')
    expect(screen.getByRole('button', { name: 'Settings' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Outline' })).toBeInTheDocument()
    const apply = screen.getByRole('button', { name: 'Apply' })
    const reset = screen.getByRole('button', { name: 'Reset' })
    const bar = apply.parentElement as HTMLElement
    expect(bar).toHaveClass('sticky', 'bottom-0', 'bg-background', 'border-t')
    expect(bar).toContainElement(reset)
    expect(reset).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Changed name' } })
    expect(reset).toBeEnabled()
    fireEvent.click(reset)
    expect(screen.getByLabelText('Name')).toHaveValue('Firm report')
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('keeps the missing name line and the refusal in the foot bar', async () => {
    vi.mocked(api.updateReportTemplate).mockRejectedValue(
      new ApiError(400, { error: 'invalid', message: 'the template was refused', details: {} }),
    )
    atTemplate()
    const bar = (await screen.findByRole('button', { name: 'Apply' })).parentElement as HTMLElement
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Changed name' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await within(bar).findByRole('alert')).toHaveTextContent('the template was refused')
    useUi.setState({ person: null, collapsed: {} })
    expect(await within(bar).findByText('Add your name to the page to change a template.')).toBeInTheDocument()
  })

  it('applies settings and outline changes together as one draft', async () => {
    atTemplate()
    await screen.findByLabelText('Name')
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Combined' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add a section' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add a section' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReportTemplate).toHaveBeenCalledTimes(1))
    const body = vi.mocked(api.updateReportTemplate).mock.calls[0][1]
    expect(body.name).toBe('Combined')
    expect(body.outline?.groups.map((group) => group.title)).toEqual(['Opening', 'Findings', 'New section', 'New section'])
  })

  it('keeps Apply off with the page line while the profile has no name', async () => {
    useUi.setState({ person: null, collapsed: {} })
    atTemplate()
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    expect(await screen.findByText('Add your name to the page to change a template.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  it('puts the labels of its form in one 120 px column', async () => {
    atTemplate()
    await screen.findByLabelText('Name')
    for (const name of ['Name', 'Description', 'Language', 'Look', 'Text size', 'Appendix starts at']) {
      const row = screen.getByText(name).closest('.grid')
      expect(row).toHaveClass('grid-cols-[120px_minmax(0,1fr)]')
    }
  })

  it('offers a seventh look the server answers', async () => {
    vi.mocked(api.reportLooks).mockResolvedValue({ looks: ['briefing', 'declaration', 'editorial', 'plain', 'sheet', 'technical', 'seventh'] })
    atTemplate()
    const look = await screen.findByLabelText('Look')
    expect(within(look).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'briefing',
      'declaration',
      'editorial',
      'plain',
      'sheet',
      'technical',
      'seventh',
    ])
  })

  it('keeps the look of a template the server does not hold marked as not held', async () => {
    vi.mocked(api.reportLooks).mockResolvedValue({ looks: ['briefing', 'declaration', 'editorial', 'sheet', 'technical'] })
    atTemplate()
    const look = await screen.findByLabelText('Look')
    expect(look).toHaveValue('plain')
    expect(within(look).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'plain (not held)',
      'briefing',
      'declaration',
      'editorial',
      'sheet',
      'technical',
    ])
  })

  it('says Loading… while the looks are read and prints the error of a refused read', async () => {
    vi.mocked(api.reportLooks).mockImplementation(() => new Promise(() => undefined))
    const first = atTemplate()
    await waitFor(() => expect(api.reportLooks).toHaveBeenCalled())
    expect(screen.getByText('Loading…')).toBeInTheDocument()
    expect(screen.queryByLabelText('Name')).toBeNull()
    expect(screen.queryByLabelText('Look')).toBeNull()
    first.unmount()
    vi.mocked(api.reportLooks).mockRejectedValue(
      new ApiError(500, { error: 'server', message: 'the looks could not be read', details: {} }),
    )
    atTemplate()
    expect(await screen.findByRole('alert')).toHaveTextContent('the looks could not be read')
    expect(screen.queryByLabelText('Look')).toBeNull()
  })

  it('lists the sections of the draft outline for Appendix starts at, both added and removed', async () => {
    atTemplate()
    await screen.findByLabelText('Look')
    fireEvent.click(screen.getByRole('button', { name: 'Add a section' }))
    const appendix = screen.getByLabelText('Appendix starts at')
    const added = within(appendix).getByRole('option', { name: 'New section' }) as HTMLOptionElement
    fireEvent.change(appendix, { target: { value: added.value } })
    expect(appendix).toHaveValue(added.value)
    expect(within(appendix).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'As the look has it',
      'Findings',
      'New section',
    ])
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(findings).getByRole('button', { name: 'Remove Findings' }))
    expect(within(appendix).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'As the look has it',
      'New section',
    ])
  })

  it('shows an appendix whose section was removed as not a section and sends the unstated choice', async () => {
    vi.mocked(api.reportTemplate).mockResolvedValue(
      answer({
        ...STORED,
        document: {
          ...DOCUMENT,
          settings: { ...EMPTY_SETTINGS, appendix: 'findings' },
          outline: {
            methods: [],
            groups: [
              DOCUMENT.outline.groups[0],
              DOCUMENT.outline.groups[1],
              { id: 'data', title: 'Data', description: '', place: 'section', entries: [] },
            ],
          },
        },
      }),
    )
    atTemplate()
    await screen.findByLabelText('Look')
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.click(within(findings).getByRole('button', { name: 'Remove Findings' }))
    const appendix = screen.getByLabelText('Appendix starts at')
    expect(appendix).toHaveValue('findings')
    expect(within(appendix).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'As the look has it',
      'findings (not a section)',
      'Data',
    ])
    fireEvent.change(appendix, { target: { value: '' } })
    expect(appendix).toHaveValue('')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReportTemplate).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.updateReportTemplate).mock.calls[0][1].settings).toEqual({ ...EMPTY_SETTINGS, appendix: null })
  })

  it('shows an appendix whose section became the opening as not a section and sends another section', async () => {
    vi.mocked(api.reportTemplate).mockResolvedValue(
      answer({
        ...STORED,
        document: {
          ...DOCUMENT,
          settings: { ...EMPTY_SETTINGS, appendix: 'findings' },
          outline: {
            methods: [],
            groups: [
              { id: 'findings', title: 'Findings', description: '', place: 'section', entries: [] },
              { id: 'data', title: 'Data', description: '', place: 'section', entries: [] },
            ],
          },
        },
      }),
    )
    atTemplate()
    await screen.findByLabelText('Look')
    const findings = screen.getByRole('region', { name: 'Findings' })
    fireEvent.change(within(findings).getByLabelText('Place'), { target: { value: 'opening' } })
    const appendix = screen.getByLabelText('Appendix starts at')
    expect(appendix).toHaveValue('findings')
    expect(within(appendix).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'As the look has it',
      'findings (not a section)',
      'Data',
    ])
    fireEvent.change(appendix, { target: { value: 'data' } })
    expect(appendix).toHaveValue('data')
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReportTemplate).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.updateReportTemplate).mock.calls[0][1].settings).toEqual({ ...EMPTY_SETTINGS, appendix: 'data' })
  })

  it('draws the template page with no axe violation', async () => {
    const view = atTemplate()
    await screen.findByLabelText('Name')
    await screen.findByText('No report to show it on yet')
    await expectNoAxeViolations(view.container)
  })

  it('keeps Apply off while a later revision waits for a choice and writes nothing until Keep mine', async () => {
    function Host() {
      const client = useQueryClient()
      return (
        <>
          <TemplatePage />
          <button
            type="button"
            onClick={() =>
              client.setQueryData(
                keys.reportTemplate(ID),
                answer({
                  ...STORED,
                  document: { ...DOCUMENT, name: 'Firm report v2' },
                  log: [LOGGED, { ...LOGGED, seq: 2, message: 'changed the template' }],
                }),
              )
            }
          >
            Advance
          </button>
        </>
      )
    }
    atTemplate(<Host />)
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByRole('button', { name: 'Advance' }))
    expect(await screen.findByText('This template changed while you edited it')).toBeInTheDocument()
    const apply = screen.getByRole('button', { name: 'Apply' })
    expect(apply).toBeDisabled()
    fireEvent.click(apply)
    expect(api.updateReportTemplate).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Keep mine' }))
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.updateReportTemplate).toHaveBeenCalledTimes(1))
    expect(api.updateReportTemplate).toHaveBeenCalledWith(ID, { actor: 'Carlos', base: 2, name: 'Mine' })
  })

  it('sends the renamed name alone when a revision changes the description and the look meanwhile', async () => {
    function Host() {
      const client = useQueryClient()
      return (
        <>
          <TemplatePage />
          <button
            type="button"
            onClick={() =>
              client.setQueryData(
                keys.reportTemplate(ID),
                answer({
                  ...STORED,
                  document: { ...DOCUMENT, description: 'Another description', look: 'editorial' },
                  log: [LOGGED, { ...LOGGED, seq: 2, message: 'changed the template' }],
                }),
              )
            }
          >
            Advance
          </button>
        </>
      )
    }
    atTemplate(<Host />)
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByRole('button', { name: 'Advance' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Keep mine' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() =>
      expect(api.updateReportTemplate).toHaveBeenCalledWith(ID, { actor: 'Carlos', base: 2, name: 'Mine' }),
    )
  })

  it('gives each template its own fields with Apply off, and the first its own again', async () => {
    const otherId = 'tpl-brief'
    const other: StoredTemplate = {
      document: {
        ...DOCUMENT,
        id: otherId,
        name: 'Brief report',
        description: 'The short one',
        language: 'es',
        look: 'editorial',
      },
      log: [LOGGED],
      retired: false,
    }
    vi.mocked(api.reportTemplate).mockImplementation(async (wanted) => answer(wanted === ID ? STORED : other))
    renderAt(
      '/templates/' + ID,
      <>
        <Routes>
          <Route path="/templates/:id" element={<TemplatePage />} />
        </Routes>
        <Link to={'/templates/' + ID}>A</Link>
        <Link to={'/templates/' + otherId}>B</Link>
      </>,
    )
    fireEvent.click(await screen.findByRole('link', { name: 'B' }))
    await waitFor(() => expect(screen.getByLabelText('Name')).toHaveValue('Brief report'))
    fireEvent.click(screen.getByRole('link', { name: 'A' }))
    await waitFor(() => expect(screen.getByLabelText('Name')).toHaveValue('Firm report'))
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    expect(screen.getByRole('button', { name: 'Apply' })).toBeEnabled()
    fireEvent.click(screen.getByRole('link', { name: 'B' }))
    await waitFor(() => expect(screen.getByLabelText('Name')).toHaveValue('Brief report'))
    expect(screen.getByLabelText('Description')).toHaveValue('The short one')
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
    fireEvent.click(screen.getByRole('link', { name: 'A' }))
    await waitFor(() => expect(screen.getByLabelText('Name')).toHaveValue('Firm report'))
    expect(screen.getByLabelText('Description')).toHaveValue("The firm's sections")
    expect(screen.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })
})
