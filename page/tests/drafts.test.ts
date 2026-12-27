import { act, renderHook } from '@testing-library/react'
import type { ReportBlock, ReportDocument } from '@/api/types'
import { freshId, sameValue, useBlockDraft, useDraft } from '@/editors/reports/drafts'

interface Section {
  title: string
}

interface Panel {
  current: Section
  seq: number
}

interface BlockPanel {
  document: ReportDocument
  seq: number
  start: ReportBlock
  placed: boolean
}

function documentOf(titles: string[]): ReportDocument {
  return {
    id: 'a-report',
    title: 'A report',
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
    template: null,
    cover: { client: '', author: '', version: '', date: '' },
    sources: [],
    images: {},
    title_pins: {},
    groups: [
      {
        id: 'findings',
        title: 'Findings',
        description: '',
        place: 'section',
        blocks: titles.map((title, at) => ({ kind: 'source_table', id: 'b' + at, title, width: 'full' }) as ReportBlock),
      },
    ],
  }
}

function blockAt(document: ReportDocument, at: number): ReportBlock {
  return document.groups[0].blocks[at]
}

function usePanel({ current, seq }: Panel): ReturnType<typeof useDraft<Section>> {
  return useDraft(current, seq)
}

function useBlockPanel({ document, seq, start, placed }: BlockPanel): ReturnType<typeof useBlockDraft> {
  return useBlockDraft(document, seq, start, placed)
}

describe('sameValue', () => {
  it('holds two blocks equal whatever order their keys stand in', () => {
    const written: ReportBlock = { kind: 'source_table', id: 'sources', title: 'Sources', width: 'full' }
    const read: ReportBlock = { width: 'full', title: 'Sources', id: 'sources', kind: 'source_table' }
    expect(sameValue(written, read)).toBe(true)
  })

  it('tells apart two comparisons whose methods stand in another order', () => {
    const comparison: ReportBlock = {
      kind: 'comparison_matrix',
      id: 'scores',
      title: '',
      show_as: 'chart',
      width: 'full',
      digits: 3,
      aliases: ['widget'],
      method_ids: ['m_one', 'm_two'],
      base: null,
      bands: [],
      order: 'given',
    }
    expect(sameValue(comparison, { ...comparison, method_ids: ['m_two', 'm_one'] })).toBe(false)
    expect(sameValue(comparison, { ...comparison, aliases: ['widget', 'widget'] })).toBe(false)
  })
})

describe('a side panel draws its fields from a draft', () => {
  it('follows a section the person has not touched', () => {
    const { result, rerender } = renderHook(usePanel, { initialProps: { current: { title: 'Findings' }, seq: 1 } })
    expect(result.current.draft.title).toBe('Findings')
    expect(result.current.edited).toBe(false)
    rerender({ current: { title: 'Results' }, seq: 2 })
    expect(result.current.draft.title).toBe('Results')
    expect(result.current.edited).toBe(false)
    expect(result.current.moved).toBeNull()
  })

  it('holds a touched section and names the value that moved under it', () => {
    const { result, rerender } = renderHook(usePanel, { initialProps: { current: { title: 'Findings' }, seq: 1 } })
    act(() => result.current.set({ title: 'What we found' }))
    expect(result.current.draft.title).toBe('What we found')
    expect(result.current.edited).toBe(true)
    rerender({ current: { title: 'Results' }, seq: 2 })
    expect(result.current.draft.title).toBe('What we found')
    expect(result.current.moved).toEqual({ title: 'Results' })
  })

  it('takes the current one and puts the base back', () => {
    const { result, rerender } = renderHook(usePanel, { initialProps: { current: { title: 'Findings' }, seq: 1 } })
    act(() => result.current.set({ title: 'What we found' }))
    rerender({ current: { title: 'Results' }, seq: 2 })
    act(() => result.current.takeCurrent())
    expect(result.current.draft.title).toBe('Results')
    expect(result.current.edited).toBe(false)
    act(() => result.current.set({ title: 'Mine again' }))
    act(() => result.current.reset())
    expect(result.current.draft.title).toBe('Results')
  })

  it('makes the current one the base and keeps what the person wrote', () => {
    const { result, rerender } = renderHook(usePanel, { initialProps: { current: { title: 'Findings' }, seq: 1 } })
    act(() => result.current.set({ title: 'What we found' }))
    rerender({ current: { title: 'Results' }, seq: 2 })
    act(() => result.current.keepMine())
    expect(result.current.draft.title).toBe('What we found')
    expect(result.current.moved).toBeNull()
  })

  it('keeps the field the person changed and takes the other from the version on screen', () => {
    interface Pair {
      title: string
      description: string
    }
    const usePair = ({ current, seq }: { current: Pair; seq: number }) => useDraft(current, seq)
    const { result, rerender } = renderHook(usePair, {
      initialProps: { current: { title: 'Findings', description: 'First' }, seq: 1 },
    })
    act(() => result.current.set({ title: 'Mine' }))
    rerender({ current: { title: 'Findings', description: 'Second' }, seq: 2 })
    act(() => result.current.keepMine())
    expect(result.current.draft).toEqual({ title: 'Mine', description: 'Second' })
    expect(result.current.moved).toBeNull()
  })

  it('catches a touched draft up to the version that holds exactly it', () => {
    const { result, rerender } = renderHook(usePanel, { initialProps: { current: { title: 'Findings' }, seq: 1 } })
    act(() => result.current.set({ title: 'What we found' }))
    expect(result.current.edited).toBe(true)
    rerender({ current: { title: 'What we found' }, seq: 2 })
    expect(result.current.moved).toBeNull()
    expect(result.current.edited).toBe(false)
    expect(result.current.draft.title).toBe('What we found')
  })
})

describe('freshId', () => {
  it('answers a thousand distinct ids in one tick', () => {
    const ids = Array.from({ length: 1000 }, () => freshId('b'))
    expect(new Set(ids).size).toBe(1000)
    expect(ids.every((id) => /^b_[0-9a-z]+$/.test(id))).toBe(true)
    expect(freshId('g').startsWith('g_')).toBe(true)
  })
})

describe("a block's draft stands against the version on screen", () => {
  it('reseeds an untouched draft on a version that changes the block', () => {
    const first = documentOf(['Sources'])
    const { result, rerender } = renderHook(useBlockPanel, {
      initialProps: { document: first, seq: 1, start: blockAt(first, 0), placed: true },
    })
    expect(result.current.draft.title).toBe('Sources')
    rerender({ document: documentOf(['The sources this report pins']), seq: 2, start: blockAt(first, 0), placed: true })
    expect(result.current.draft.title).toBe('The sources this report pins')
    expect(result.current.edited).toBe(false)
    expect(result.current.standing).toEqual({ kind: 'current' })
  })

  it('answers moved for a touched draft a later version changed', () => {
    const first = documentOf(['Sources'])
    const { result, rerender } = renderHook(useBlockPanel, {
      initialProps: { document: first, seq: 1, start: blockAt(first, 0), placed: true },
    })
    act(() => result.current.set({ title: 'Sources, as I word them' }))
    expect(result.current.edited).toBe(true)
    rerender({ document: documentOf(['The sources this report pins']), seq: 2, start: blockAt(first, 0), placed: true })
    expect(result.current.draft.title).toBe('Sources, as I word them')
    expect(result.current.standing).toEqual({ kind: 'moved', current: expect.objectContaining({ title: 'The sources this report pins' }) })
  })

  it('answers removed with the group and the place the block stood at', () => {
    const first = documentOf(['Sources', 'The gate'])
    const { result, rerender } = renderHook(useBlockPanel, {
      initialProps: { document: first, seq: 1, start: blockAt(first, 1), placed: true },
    })
    act(() => result.current.set({ title: 'The checks' }))
    rerender({ document: documentOf(['Sources']), seq: 2, start: blockAt(first, 1), placed: true })
    expect(result.current.standing).toEqual({ kind: 'removed', groupId: 'findings', position: 1 })
  })

  it('makes the current block the base on keepMine and both on takeCurrent', () => {
    const first = documentOf(['Sources'])
    const { result, rerender } = renderHook(useBlockPanel, {
      initialProps: { document: first, seq: 1, start: blockAt(first, 0), placed: true },
    })
    act(() => result.current.set({ title: 'Sources, as I word them' }))
    rerender({ document: documentOf(['The sources this report pins']), seq: 2, start: blockAt(first, 0), placed: true })
    act(() => result.current.keepMine())
    expect(result.current.draft.title).toBe('Sources, as I word them')
    expect(result.current.edited).toBe(true)
    expect(result.current.standing).toEqual({ kind: 'current' })
    act(() => result.current.takeCurrent())
    expect(result.current.draft.title).toBe('The sources this report pins')
    expect(result.current.edited).toBe(false)
    act(() => result.current.set({ title: 'Mine once more' }))
    act(() => result.current.reset())
    expect(result.current.draft.title).toBe('The sources this report pins')
  })

  it('answers current for a new block until a version holds its id', () => {
    const made: ReportBlock = { kind: 'source_table', id: 'b_made', title: 'The sources', width: 'full' }
    const { result, rerender } = renderHook(useBlockPanel, {
      initialProps: { document: documentOf(['Sources']), seq: 1, start: made, placed: false },
    })
    expect(result.current.standing).toEqual({ kind: 'current' })
    act(() => result.current.set({ title: 'The sources I pinned' }))
    expect(result.current.standing).toEqual({ kind: 'current' })
    const holding = documentOf(['Sources'])
    holding.groups[0].blocks.push({ ...made })
    rerender({ document: holding, seq: 2, start: made, placed: false })
    expect(result.current.standing).toEqual({ kind: 'current' })
    expect(result.current.draft.title).toBe('The sources I pinned')
  })
})

