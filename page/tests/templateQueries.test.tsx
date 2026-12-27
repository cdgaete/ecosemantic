import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { api } from '@/api/client'
import { keys, useCreateReportTemplate, useReportTemplate, useReportTemplateWrite, useReportTemplates, useReportWrite } from '@/api/queries'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      reportTemplates: vi.fn(),
      reportTemplate: vi.fn(),
      createReportTemplate: vi.fn(),
      updateReportTemplate: vi.fn(),
      addTemplateSections: vi.fn(),
    },
  }
})

function clientFor(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

function wrapperFor(queryClient: QueryClient) {
  return ({ children }: { children: ReactNode }) => <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
}

describe('the report template queries', () => {
  beforeEach(() => {
    vi.mocked(api.reportTemplates).mockReset()
    vi.mocked(api.reportTemplate).mockReset()
    vi.mocked(api.createReportTemplate).mockReset()
    vi.mocked(api.updateReportTemplate).mockReset()
    vi.mocked(api.addTemplateSections).mockReset()
  })

  it('reads the listing again each time a page that draws it opens', async () => {
    vi.mocked(api.reportTemplates).mockResolvedValue({ value: [], hint: null, view_url: null })
    const queryClient = clientFor()
    const first = renderHook(() => useReportTemplates(), { wrapper: wrapperFor(queryClient) })
    await waitFor(() => expect(first.result.current.isSuccess).toBe(true))
    first.unmount()
    const second = renderHook(() => useReportTemplates(), { wrapper: wrapperFor(queryClient) })
    await waitFor(() => expect(api.reportTemplates).toHaveBeenCalledTimes(2))
    second.unmount()
  })

  it('reads a template again each time a page that draws it opens', async () => {
    vi.mocked(api.reportTemplate).mockResolvedValue({ value: {}, hint: null, view_url: null } as never)
    const queryClient = clientFor()
    const first = renderHook(() => useReportTemplate('t1'), { wrapper: wrapperFor(queryClient) })
    await waitFor(() => expect(first.result.current.isSuccess).toBe(true))
    first.unmount()
    const second = renderHook(() => useReportTemplate('t1'), { wrapper: wrapperFor(queryClient) })
    await waitFor(() => expect(api.reportTemplate).toHaveBeenCalledTimes(2))
    second.unmount()
  })

  it('re-reads the template listing after each template write', async () => {
    const queryClient = clientFor()
    const spy = vi.spyOn(queryClient, 'invalidateQueries')
    vi.mocked(api.createReportTemplate).mockResolvedValue({} as never)
    const created = renderHook(() => useCreateReportTemplate(), { wrapper: wrapperFor(queryClient) })
    await act(async () => {
      await created.result.current.mutateAsync({ actor: null, name: 'Firm' })
    })
    expect(api.createReportTemplate).toHaveBeenCalledWith({ actor: null, name: 'Firm' })
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.reportTemplates })
    spy.mockClear()
    vi.mocked(api.updateReportTemplate).mockResolvedValue({} as never)
    const changed = renderHook(() => useReportTemplateWrite('t1'), { wrapper: wrapperFor(queryClient) })
    await act(async () => {
      await changed.result.current.mutateAsync(() => api.updateReportTemplate('t1', { actor: null, base: 1, name: 'Renamed' }))
    })
    expect(api.updateReportTemplate).toHaveBeenCalledWith('t1', { actor: null, base: 1, name: 'Renamed' })
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.reportTemplates })
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.reportTemplate('t1') })
  })

  it('sends adding template sections as a write of the report, re-reading it and the listing', async () => {
    const queryClient = clientFor()
    const spy = vi.spyOn(queryClient, 'invalidateQueries')
    vi.mocked(api.addTemplateSections).mockResolvedValue({} as never)
    const added = renderHook(() => useReportWrite('r1'), { wrapper: wrapperFor(queryClient) })
    await act(async () => {
      await added.result.current.mutateAsync(() => api.addTemplateSections('r1', { actor: null, base: 1, method_ids: ['m1'] }))
    })
    expect(api.addTemplateSections).toHaveBeenCalledWith('r1', { actor: null, base: 1, method_ids: ['m1'] })
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.report('r1') })
    expect(spy).toHaveBeenCalledWith({ queryKey: keys.reports })
  })
})
