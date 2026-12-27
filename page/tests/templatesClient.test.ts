import { api, withoutToken } from '@/api/client'

function respond(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
}

const SETTINGS = {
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

describe('the report template client calls', () => {
  afterEach(() => vi.restoreAllMocks())

  it('sends each template route its method and its body', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => respond(200, { value: [] }))
    await api.reportTemplates()
    await api.reportTemplates(true)
    await api.reportTemplate('t1')
    await api.reportTemplate('t1', 2)
    await api.createReportTemplate({ actor: 'Me', name: 'Firm' })
    await api.createReportTemplate({ actor: null, name: 'Anon' })
    await api.updateReportTemplate('t1', { actor: 'Me', base: 1, name: 'Renamed' })
    await api.addTemplateSections('r1', { actor: 'Me', base: 1, method_ids: ['m1'] })
    const calls = spy.mock.calls.map(([url, init]) => [withoutToken(String(url)), init?.method ?? 'GET'])
    expect(calls).toEqual([
      ['/api/report-templates', 'GET'],
      ['/api/report-templates?retired=true', 'GET'],
      ['/api/report-templates/t1', 'GET'],
      ['/api/report-templates/t1?revision=2', 'GET'],
      ['/api/report-templates', 'POST'],
      ['/api/report-templates', 'POST'],
      ['/api/report-templates/t1', 'POST'],
      ['/api/reports/r1/template-sections', 'POST'],
    ])
    expect(JSON.parse(String(spy.mock.calls[4][1]?.body))).toEqual({ actor: 'Me', name: 'Firm' })
    expect(JSON.parse(String(spy.mock.calls[5][1]?.body))).toEqual({ name: 'Anon' })
    expect(JSON.parse(String(spy.mock.calls[6][1]?.body))).toEqual({ actor: 'Me', base: 1, name: 'Renamed' })
    expect(JSON.parse(String(spy.mock.calls[7][1]?.body))).toEqual({ actor: 'Me', base: 1, method_ids: ['m1'] })
  })

  it('previewReport answers a Blob', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response(new Uint8Array([37, 80, 68, 70]), { status: 200, headers: { 'content-type': 'application/pdf' } }))
    const stop = new AbortController()
    const blob = await api.previewReport('r1', { look: 'editorial', settings: SETTINGS }, stop.signal)
    expect(blob).toBeInstanceOf(Blob)
    expect(await blob.text()).toBe('%PDF')
    expect(withoutToken(String(spy.mock.calls[0][0]))).toBe('/api/reports/r1/preview')
    expect((spy.mock.calls[0][1] as RequestInit).method).toBe('POST')
    expect((spy.mock.calls[0][1] as RequestInit).signal).toBe(stop.signal)
    expect(JSON.parse(String((spy.mock.calls[0][1] as RequestInit).body))).toEqual({ look: 'editorial', settings: SETTINGS })
  })

  it('reads the report looks route', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(respond(200, { looks: ['plain', 'sheet'] }))
    const held = await api.reportLooks()
    expect(held).toEqual({ looks: ['plain', 'sheet'] })
    expect(spy.mock.calls.map(([url, init]) => [withoutToken(String(url)), init?.method ?? 'GET'])).toEqual([['/api/report-looks', 'GET']])
  })
})
