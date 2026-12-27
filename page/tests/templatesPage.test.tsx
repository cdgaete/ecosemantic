import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from 'react-router-dom'
import { ApiError, api } from '@/api/client'
import type { Answer, ReportTemplate, TemplateSummary } from '@/api/types'
import { TemplatesPage } from '@/editors/templates/TemplatesPage'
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
      reportTemplates: vi.fn(),
      createReportTemplate: vi.fn(),
      updateReportTemplate: vi.fn(),
    },
  }
})

function Place() {
  return <output data-testid="place">{useLocation().pathname}</output>
}

const FIRM: TemplateSummary = {
  id: 'bf97dcdc-7031-42a9-be61-d46d43baa8c5',
  name: 'Firm report',
  description: "The firm's sections",
  language: 'en',
  look: 'editorial',
  revision: 4,
  retired: false,
  updated_at: '2025-01-02T03:04:05Z',
  updated_by: { id: null, kind: 'person', name: 'Carlos' },
  groups: ['Opening', 'Findings'],
}

const MADE: ReportTemplate = {
  id: 'tpl-made',
  name: 'Mine',
  description: '',
  language: 'en',
  look: 'plain',
  settings: {
    text_size: null,
    margins: null,
    spacing: null,
    paper: null,
    primary: null,
    accent: null,
    contents: null,
    section_page: null,
    appendix: null,
  },
  outline: { methods: [], groups: [] },
}

const LOGGED = {
  seq: 1,
  timestamp: '2026-12-12T13:05:27.970449Z',
  actor: { id: null, kind: 'person' as const, name: 'Carlos' },
  message: 'created the template',
}

function answer(value: TemplateSummary[]): Answer<TemplateSummary[]> {
  return { value, hint: null, view_url: null }
}

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  vi.mocked(api.reportTemplates).mockImplementation(async (retired = false) => answer(retired ? [] : [FIRM]))
})

describe('the report templates page', () => {
  it('lists each template by name, look, language, revision, sections, writer and time, with Retire', async () => {
    renderAt('/templates', <TemplatesPage />)
    const link = await screen.findByRole('link', { name: 'Firm report' })
    expect(link).toHaveAttribute('href', '/templates/' + FIRM.id)
    const row = within(link.closest('li') as HTMLElement)
    expect(row.getByText('editorial')).toBeInTheDocument()
    expect(row.getByText('English')).toBeInTheDocument()
    expect(row.getByText('revision 4')).toBeInTheDocument()
    expect(row.getByText('2 sections')).toBeInTheDocument()
    expect(row.getByText('written by Carlos')).toBeInTheDocument()
    const time = row.getByText('2025-01-02')
    expect(time).toHaveAttribute('dateTime', FIRM.updated_at)
    expect(time).toHaveAttribute('title', FIRM.updated_at)
    expect(row.getByRole('button', { name: 'Retire Firm report' })).toBeEnabled()
  })

  it('says the one line while no template is held', async () => {
    vi.mocked(api.reportTemplates).mockResolvedValue(answer([]))
    renderAt('/templates', <TemplatesPage />)
    const line = 'A template keeps how reports look and the sections they start with. Save one from a report, or start one here.'
    await waitFor(() => expect(screen.queryByText('Loading…')).toBeNull())
    expect(screen.getByText(line)).toBeInTheDocument()
  })

  it('says Loading… while the listing has not answered', () => {
    vi.mocked(api.reportTemplates).mockImplementation(() => new Promise(() => undefined))
    renderAt('/templates', <TemplatesPage />)
    expect(screen.getByText('Loading…')).toBeInTheDocument()
    expect(screen.queryByText(/A template keeps how reports look/)).toBeNull()
  })

  it('counts the templates in the head only once they are read', async () => {
    let resolve!: (value: Answer<TemplateSummary[]>) => void
    vi.mocked(api.reportTemplates).mockImplementation((retired = false) =>
      retired ? Promise.resolve(answer([])) : new Promise((settled) => { resolve = settled }),
    )
    renderAt('/templates', <TemplatesPage />)
    const head = screen.getByRole('heading', { level: 1 })
    expect(head).not.toHaveTextContent(/\d/)
    resolve(answer([FIRM]))
    await screen.findByRole('link', { name: 'Firm report' })
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('1 template')
  })

  it('prints the error the listing answers', async () => {
    vi.mocked(api.reportTemplates).mockImplementation(async (retired = false) => {
      if (retired) return answer([])
      throw new ApiError(500, { error: 'server', message: 'the templates could not be read', details: {} })
    })
    renderAt('/templates', <TemplatesPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('the templates could not be read')
  })

  it('retires a template under Retired, closed until opened, and brings it back', async () => {
    let active: TemplateSummary[] = [FIRM]
    let retired: TemplateSummary[] = []
    vi.mocked(api.reportTemplates).mockImplementation(async (wantRetired = false) => answer(wantRetired ? retired : active))
    vi.mocked(api.updateReportTemplate).mockImplementation(async (_id, body) => {
      if (body.retired === true) {
        active = []
        retired = [{ ...FIRM, retired: true, revision: 5 }]
      } else if (body.retired === false) {
        active = [{ ...FIRM, retired: false, revision: 6 }]
        retired = []
      }
      return {} as never
    })
    renderAt('/templates', <TemplatesPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Retire Firm report' }))
    await waitFor(() =>
      expect(api.updateReportTemplate).toHaveBeenCalledWith(FIRM.id, { actor: 'Carlos', base: 4, retired: true }),
    )
    await waitFor(() => expect(screen.queryByRole('link', { name: 'Firm report' })).toBeNull())
    expect(screen.queryByRole('button', { name: 'Bring back Firm report' })).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: 'Retired' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Bring back Firm report' }))
    await waitFor(() =>
      expect(api.updateReportTemplate).toHaveBeenCalledWith(FIRM.id, { actor: 'Carlos', base: 5, retired: false }),
    )
    expect(await screen.findByRole('link', { name: 'Firm report' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Bring back Firm report' })).toBeNull()
  })

  it('makes a template with a name and opens its page', async () => {
    vi.mocked(api.reportTemplates).mockResolvedValue(answer([]))
    vi.mocked(api.createReportTemplate).mockResolvedValue({
      value: MADE,
      logged: LOGGED,
      view_url: null,
      hint: null,
    })
    renderAt(
      '/templates',
      <>
        <TemplatesPage />
        <Place />
      </>,
    )
    expect(screen.getByLabelText('Name').closest('form')).toHaveClass('grid-cols-[120px_minmax(0,1fr)]')
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByRole('button', { name: 'New template' }))
    await waitFor(() => expect(api.createReportTemplate).toHaveBeenCalledWith({ actor: 'Carlos', name: 'Mine' }))
    await waitFor(() => expect(screen.getByTestId('place')).toHaveTextContent('/templates/' + MADE.id))
  })

  it('keeps New template off with the page line while the profile has no name', async () => {
    useUi.setState({ person: null, collapsed: {} })
    vi.mocked(api.reportTemplates).mockResolvedValue(answer([]))
    renderAt('/templates', <TemplatesPage />)
    expect(await screen.findByText(/Add your name to the page to save a template/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Mine' } })
    expect(screen.getByRole('button', { name: 'New template' })).toBeDisabled()
  })

  it('draws the list with no axe violation', async () => {
    const view = renderAt('/templates', <TemplatesPage />)
    await screen.findByRole('link', { name: 'Firm report' })
    await expectNoAxeViolations(view.container)
  })
})
