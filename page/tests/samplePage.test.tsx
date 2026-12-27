import { useState } from 'react'
import { act, fireEvent, screen, within } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { ApiError, api } from '@/api/client'
import type { Answer, Brand, ListedReport, LookSettings, ReportTemplate, StoredTemplate } from '@/api/types'
import { SamplePage } from '@/editors/templates/SamplePage'
import { TemplatePage } from '@/editors/templates/TemplatePage'
import { useUi } from '@/store/ui'
import { expectNoAxeViolations } from './axe'
import server from './fixtures/server.json'
import { renderAt } from './render'
import { resizePage } from './setup'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      server: vi.fn(async () => server),
      brand: vi.fn(),
      reports: vi.fn(),
      previewReport: vi.fn(),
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

const ACTOR = { id: null, kind: 'person' as const, name: 'Carlos' }
const OLD: ListedReport = {
  id: 'report-old',
  title: 'Old study',
  seq: 1,
  updated_at: '2026-12-20T10:00:00Z',
  updated_by: ACTOR,
  sources: [],
  groups: [],
  block_count: 0,
  moved: [],
}
const NEW: ListedReport = {
  id: 'report-new',
  title: 'New study',
  seq: 2,
  updated_at: '2026-12-22T10:00:00Z',
  updated_by: ACTOR,
  sources: [],
  groups: [],
  block_count: 0,
  moved: [],
}
const BRAND: Brand = { name: 'Acme', primary: '#112233', accent: '#445566', logo: null }
const ID = 'tpl-firm'
const DOCUMENT: ReportTemplate = {
  id: ID,
  name: 'Firm report',
  description: '',
  language: 'en',
  look: 'plain',
  settings: EMPTY_SETTINGS,
  outline: { methods: [], groups: [] },
}
const LOGGED = {
  seq: 1,
  timestamp: '2026-12-25T04:05:25.464006Z',
  actor: ACTOR,
  message: 'created the template',
}
const STORED: StoredTemplate = { document: DOCUMENT, log: [LOGGED], retired: false }

function reportsAnswer(value: ListedReport[]): Answer<ListedReport[]> {
  return { value, hint: null, view_url: null }
}

function templateAnswer(value: StoredTemplate): Answer<StoredTemplate> {
  return { value, hint: null, view_url: null }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((settled, failed) => {
    resolve = settled
    reject = failed
  })
  return { promise, resolve, reject }
}

async function advance(ms = 0): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

let made = 0

function Host({ look = 'plain', settings = EMPTY_SETTINGS }: { look?: string; settings?: LookSettings }) {
  const [heldLook, setLook] = useState(look)
  const [heldSettings, setSettings] = useState(settings)
  return (
    <>
      <button type="button" onClick={() => setLook('editorial')}>
        Look editorial
      </button>
      <button type="button" onClick={() => setLook('technical')}>
        Look technical
      </button>
      <button type="button" onClick={() => setSettings((current) => ({ ...current, text_size: 'large' }))}>
        Larger
      </button>
      <SamplePage templateName="Firm report" look={heldLook} settings={heldSettings} />
    </>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.useFakeTimers()
  useUi.setState({ person: 'Carlos', collapsed: {} })
  made = 0
  URL.createObjectURL = vi.fn(() => 'blob:' + ++made)
  URL.revokeObjectURL = vi.fn()
  vi.mocked(api.reports).mockResolvedValue(reportsAnswer([OLD, NEW]))
  vi.mocked(api.previewReport).mockResolvedValue(new Blob(['%PDF'], { type: 'application/pdf' }))
  vi.mocked(api.brand).mockResolvedValue(BRAND)
  vi.mocked(api.reportTemplate).mockResolvedValue(templateAnswer(STORED))
  vi.mocked(api.updateReportTemplate).mockResolvedValue({} as never)
  vi.mocked(api.reportLooks).mockResolvedValue({ looks: ['briefing', 'declaration', 'editorial', 'plain', 'sheet', 'technical'] })
})

afterEach(() => {
  vi.useRealTimers()
  window.innerWidth = 1024
})

describe('the template sample page', () => {
  it('chooses the report updated last and asks one preview with the last values after 600 ms', async () => {
    renderAt('/', <Host />)
    await advance(0)
    const select = screen.getByLabelText('Shown on')
    expect(select).toHaveValue(NEW.id)
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['Old study', 'New study'])
    expect(screen.getByRole('status')).toHaveTextContent('Drawing…')
    fireEvent.click(screen.getByRole('button', { name: 'Look editorial' }))
    await advance(300)
    fireEvent.click(screen.getByRole('button', { name: 'Larger' }))
    await advance(300)
    expect(api.previewReport).not.toHaveBeenCalled()
    await advance(300)
    expect(api.previewReport).toHaveBeenCalledTimes(1)
    expect(api.previewReport).toHaveBeenCalledWith(
      NEW.id,
      { look: 'editorial', settings: { ...EMPTY_SETTINGS, text_size: 'large' } },
      expect.any(AbortSignal),
    )
  })

  it('aborts a question no longer asked and drops its late answer', async () => {
    const first = deferred<Blob>()
    const second = deferred<Blob>()
    let calls = 0
    vi.mocked(api.previewReport).mockImplementation(() => {
      calls += 1
      return calls === 1 ? first.promise : second.promise
    })
    renderAt('/', <Host />)
    await advance(0)
    await advance(600)
    expect(api.previewReport).toHaveBeenCalledTimes(1)
    const signal = vi.mocked(api.previewReport).mock.calls[0][2] as AbortSignal
    expect(signal.aborted).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Look technical' }))
    expect(signal.aborted).toBe(true)
    await advance(600)
    expect(api.previewReport).toHaveBeenCalledTimes(2)
    await act(async () => {
      first.resolve(new Blob(['%PDF-one']))
      await Promise.resolve()
    })
    expect(URL.createObjectURL).not.toHaveBeenCalled()
    expect(screen.queryByTitle('Sample of Firm report on New study')).toBeNull()
    await act(async () => {
      second.resolve(new Blob(['%PDF-two']))
      await Promise.resolve()
    })
    expect(screen.getByTitle('Sample of Firm report on New study')).toHaveAttribute('src', 'blob:1#toolbar=0&view=FitH')
  })

  it('keeps the old sample until the next lands, revokes its URL then, and revokes the last on leaving', async () => {
    const view = renderAt('/', <Host />)
    await advance(0)
    await advance(600)
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1)
    expect(screen.getByTitle('Sample of Firm report on New study')).toHaveAttribute('src', 'blob:1#toolbar=0&view=FitH')
    expect(URL.revokeObjectURL).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Look technical' }))
    expect(URL.revokeObjectURL).not.toHaveBeenCalled()
    expect(screen.getByTitle('Sample of Firm report on New study')).toHaveAttribute('src', 'blob:1#toolbar=0&view=FitH')
    expect(screen.getByRole('status')).toHaveTextContent('Drawing…')
    await advance(600)
    expect(URL.createObjectURL).toHaveBeenCalledTimes(2)
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:1')
    expect(screen.getByTitle('Sample of Firm report on New study')).toHaveAttribute('src', 'blob:2#toolbar=0&view=FitH')
    expect(screen.getByRole('status')).not.toHaveTextContent('Drawing…')
    view.unmount()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:2')
  })

  it('keeps the last sample and prints a refusal over it', async () => {
    const ok = new Blob(['%PDF'])
    const refusal = new ApiError(400, { error: 'invalid', message: 'the sample could not be drawn', details: {} })
    vi.mocked(api.previewReport).mockResolvedValueOnce(ok).mockRejectedValueOnce(refusal)
    renderAt('/', <Host />)
    await advance(0)
    await advance(600)
    expect(screen.getByTitle('Sample of Firm report on New study')).toHaveAttribute('src', 'blob:1#toolbar=0&view=FitH')
    fireEvent.click(screen.getByRole('button', { name: 'Look technical' }))
    await advance(600)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('the sample could not be drawn')
    const frame = screen.getByTitle('Sample of Firm report on New study')
    expect(frame).toHaveAttribute('src', 'blob:1#toolbar=0&view=FitH')
    expect(frame).toHaveClass('h-[640px]')
    expect(alert.parentElement).toContainElement(frame)
    expect(URL.revokeObjectURL).not.toHaveBeenCalled()
    expect(screen.getByRole('status')).not.toHaveTextContent('Drawing…')
  })

  it('says no report is held and asks nothing', async () => {
    vi.mocked(api.reports).mockResolvedValue(reportsAnswer([]))
    renderAt('/', <SamplePage templateName="Firm report" look="plain" settings={EMPTY_SETTINGS} />)
    await advance(0)
    expect(screen.getByText('No report to show it on yet')).toBeInTheDocument()
    expect(screen.queryByLabelText('Shown on')).toBeNull()
    await advance(2000)
    expect(api.previewReport).not.toHaveBeenCalled()
  })

  it('says Loading… before the reports answer and prints their error', async () => {
    vi.mocked(api.reports).mockImplementation(() => new Promise(() => undefined))
    const first = renderAt('/', <SamplePage templateName="Firm report" look="plain" settings={EMPTY_SETTINGS} />)
    expect(screen.getByText('Loading…')).toBeInTheDocument()
    first.unmount()
    vi.mocked(api.reports).mockRejectedValue(
      new ApiError(500, { error: 'server', message: 'the reports could not be read', details: {} }),
    )
    renderAt('/', <SamplePage templateName="Firm report" look="plain" settings={EMPTY_SETTINGS} />)
    await advance(0)
    expect(screen.getByRole('alert')).toHaveTextContent('the reports could not be read')
  })

  it('asks again with the report chosen and names the frame for it', async () => {
    vi.mocked(api.reports).mockResolvedValue(reportsAnswer([NEW, OLD]))
    renderAt('/', <SamplePage templateName="Firm report" look="plain" settings={EMPTY_SETTINGS} />)
    await advance(0)
    const select = screen.getByLabelText('Shown on')
    expect(select).toHaveValue(NEW.id)
    await advance(600)
    expect(api.previewReport).toHaveBeenLastCalledWith(NEW.id, { look: 'plain', settings: EMPTY_SETTINGS }, expect.any(AbortSignal))
    expect(screen.getByTitle('Sample of Firm report on New study')).toHaveAttribute('src', 'blob:1#toolbar=0&view=FitH')
    fireEvent.change(select, { target: { value: OLD.id } })
    await advance(600)
    expect(api.previewReport).toHaveBeenLastCalledWith(OLD.id, { look: 'plain', settings: EMPTY_SETTINGS }, expect.any(AbortSignal))
    expect(screen.getByTitle('Sample of Firm report on Old study')).toHaveAttribute('src', 'blob:2#toolbar=0&view=FitH')
    expect(screen.getByText("The sample shows the look. Its sections are the report's own.")).toBeInTheDocument()
  })

  it('asks nothing below 1024 px until Show a sample is pressed', async () => {
    resizePage(700)
    renderAt('/', <SamplePage templateName="Firm report" look="plain" settings={EMPTY_SETTINGS} />)
    await advance(0)
    expect(screen.getByRole('button', { name: 'Show a sample' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Shown on')).toBeNull()
    await advance(2000)
    expect(api.previewReport).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Show a sample' }))
    await advance(0)
    expect(screen.getByLabelText('Shown on')).toBeInTheDocument()
    await advance(600)
    expect(api.previewReport).toHaveBeenCalledTimes(1)
  })

  it('previews the draft look and settings from the template page', async () => {
    renderAt(
      '/templates/' + ID,
      <Routes>
        <Route path="/templates/:id" element={<TemplatePage />} />
      </Routes>,
    )
    await advance(1)
    await advance(1)
    await advance(1)
    await advance(1)
    expect(screen.getByRole('region', { name: 'Sample' }).parentElement).toHaveClass(
      'grid-cols-[minmax(0,1fr)_minmax(0,1fr)]',
    )
    const look = screen.getByLabelText('Look')
    const size = screen.getByLabelText('Text size')
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Renamed report' } })
    fireEvent.change(look, { target: { value: 'editorial' } })
    fireEvent.change(size, { target: { value: 'large' } })
    await advance(600)
    expect(api.previewReport).toHaveBeenCalledWith(
      NEW.id,
      { look: 'editorial', settings: { ...EMPTY_SETTINGS, text_size: 'large' } },
      expect.any(AbortSignal),
    )
    expect(screen.getByTitle('Sample of Renamed report on New study')).toBeInTheDocument()
  })

  it('puts the sample under the form below 1024 px, asking nothing until it is opened', async () => {
    resizePage(700)
    renderAt(
      '/templates/' + ID,
      <Routes>
        <Route path="/templates/:id" element={<TemplatePage />} />
      </Routes>,
    )
    await advance(1)
    await advance(1)
    await advance(1)
    await advance(1)
    const sample = screen.getByRole('region', { name: 'Sample' })
    expect(sample.parentElement).toHaveClass('flex-col')
    await advance(2000)
    expect(api.previewReport).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Show a sample' }))
    await advance(600)
    expect(api.previewReport).toHaveBeenCalledTimes(1)
  })

  it('draws the sample with no axe violation', async () => {
    const view = renderAt('/', <SamplePage templateName="Firm report" look="plain" settings={EMPTY_SETTINGS} />)
    await advance(0)
    expect(screen.getByRole('status')).toHaveTextContent('Drawing…')
    vi.useRealTimers()
    await expectNoAxeViolations(view.container)
  })
})
