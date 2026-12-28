import { useUi, type EditorTab } from '@/store/ui'
import { setDark } from './setup'

const tab = (id: string, path = `/systems/1/processes/${id}/general`): EditorTab => ({ id, kind: 'process', title: id, path })

describe('ui store', () => {
  beforeEach(() => {
    useUi.setState({ pinned: [], details: null, lastDetails: null, collapsed: {} })
    useUi.getState().setTheme('dark')
  })

  afterEach(() => {
    setDark(false)
    useUi.getState().setTheme('light')
    localStorage.removeItem('ecosemantic-page')
  })

  it('remembers what Details showed last', () => {
    useUi.getState().showDetails(tab('a'))
    useUi.getState().showDetails(tab('a'))
    expect(useUi.getState().details?.id).toBe('a')
    useUi.getState().showDetails(tab('b'))
    expect(useUi.getState().details?.id).toBe('b')
    useUi.getState().showActivity()
    expect(useUi.getState().details).toBeNull()
    expect(useUi.getState().lastDetails?.id).toBe('b')
  })

  it('leaves the inspector as it is when Details shows a thing', () => {
    useUi.setState({ inspector: 'closed', sheetOpen: false })
    useUi.getState().showDetails(tab('a'))
    expect(useUi.getState().inspector).toBe('closed')
    expect(useUi.getState().sheetOpen).toBe(false)
  })

  it.each([
    ['beside', 'open'],
    ['expanded', 'widened'],
    ['collapsed', 'closed'],
    [undefined, 'open'],
  ])('opens a state saved at version 4 with panel %s as inspector %s', async (panelMode, inspector) => {
    const pinned = [tab('p')]
    localStorage.setItem(
      'ecosemantic-page',
      JSON.stringify({
        state: { theme: 'dark', panelWidth: 640, panelMode, navDocked: true, navWidth: 300, pinned, minimapOpen: false },
        version: 4,
      }),
    )
    await useUi.persist.rehydrate()
    const state = useUi.getState()
    expect(state.inspector).toBe(inspector)
    expect(state.theme).toBe('dark')
    expect(state.pinned).toEqual(pinned)
    expect(state.minimapOpen).toBe(false)
    expect('panelWidth' in state).toBe(false)
    expect('panelMode' in state).toBe(false)
    expect('navDocked' in state).toBe(false)
    expect('navWidth' in state).toBe(false)
    localStorage.removeItem('ecosemantic-page')
  })

  it('pins what Details holds once, keeps its page, and unpins it', () => {
    useUi.getState().showDetails(tab('a'))
    useUi.getState().pin()
    useUi.getState().pin()
    expect(useUi.getState().pinned.map((t) => t.id)).toEqual(['a'])
    useUi.getState().showDetails(tab('a', '/systems/1/processes/a/exchanges'))
    expect(useUi.getState().pinned[0].path).toBe('/systems/1/processes/a/exchanges')
    useUi.getState().unpin('a')
    expect(useUi.getState().pinned).toEqual([])
  })

  it('keeps no token in what it holds', () => {
    useUi.getState().showDetails(tab('a', '/systems/1/processes/a/general?token=secret'))
    expect(useUi.getState().details?.path).toBe('/systems/1/processes/a/general')
  })

  it.each(['light', 'dark'] as const)('stamps the %s theme on the document', (theme) => {
    useUi.getState().setTheme(theme)
    expect(document.documentElement.getAttribute('data-theme')).toBe(theme)
  })

  it('opens on the light theme in a browser that has not chosen a theme', () => {
    expect(useUi.getInitialState().theme).toBe('light')
  })

  it('follows the computer while set to system and keeps system', () => {
    setDark(true)
    useUi.getState().setTheme('system')
    expect(useUi.getState().theme).toBe('system')
    expect(useUi.getState().shownTheme).toBe('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    setDark(false)
    expect(useUi.getState().theme).toBe('system')
    expect(useUi.getState().shownTheme).toBe('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
  })

  it.each(['light', 'dark'] as const)('moves nothing on %s when the computer changes', (choice) => {
    useUi.getState().setTheme(choice)
    const stamp = vi.spyOn(document.documentElement, 'setAttribute')
    const changed = vi.fn()
    const stop = useUi.subscribe(changed)
    setDark(true)
    setDark(false)
    expect(useUi.getState().theme).toBe(choice)
    expect(useUi.getState().shownTheme).toBe(choice)
    expect(document.documentElement.getAttribute('data-theme')).toBe(choice)
    expect(stamp).not.toHaveBeenCalled()
    expect(changed).not.toHaveBeenCalled()
    stop()
    stamp.mockRestore()
  })

  it('opens a state saved at version 5 as system on what the computer says', async () => {
    useUi.getState().setTheme('light')
    setDark(true)
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'system' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().theme).toBe('system')
    expect(useUi.getState().shownTheme).toBe('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    setDark(false)
    expect(useUi.getState().shownTheme).toBe('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
  })

  it('opens a state saved at version 5 as dark even while the computer is light', async () => {
    useUi.getState().setTheme('light')
    setDark(false)
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().theme).toBe('dark')
    expect(useUi.getState().shownTheme).toBe('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
  })

  it('never keeps shownTheme and does not believe one planted in storage', async () => {
    setDark(false)
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'light', shownTheme: 'dark' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().theme).toBe('light')
    expect(useUi.getState().shownTheme).toBe('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    useUi.getState().setTheme('dark')
    const saved = JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as { state: Record<string, unknown> }
    expect('shownTheme' in saved.state).toBe(false)
  })

  it('opens a state saved at version 0 in the light theme and keeps every other saved field', async () => {
    const pinned = [tab('p')]
    localStorage.setItem(
      'ecosemantic-page',
      JSON.stringify({
        state: {
          theme: 'ecosemantic',
          person: 'carlos',
          pinned,
          seen: { s1: 7 },
          collapsed: { general: true },
          formulaValues: true,
          minimapOpen: true,
        },
        version: 0,
      }),
    )
    await useUi.persist.rehydrate()
    expect(useUi.getState().theme).toBe('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    expect(useUi.getState().person).toBe('carlos')
    expect(useUi.getState().pinned).toEqual(pinned)
    expect(useUi.getState().seen).toEqual({ s1: 7 })
    expect(useUi.getState().collapsed).toEqual({ general: true })
    expect(useUi.getState().formulaValues).toBe(true)
    expect(useUi.getState().minimapOpen).toBe(true)
    localStorage.removeItem('ecosemantic-page')
  })

  it.each([
    ['cobalt', 'light'],
    ['ecosemantic', 'dark'],
    ['openlca', 'light'],
  ])('opens a theme saved at version 1 as %s in the %s theme and keeps every other saved field', async (saved, theme) => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: saved, person: 'carlos' }, version: 1 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().theme).toBe(theme)
    expect(document.documentElement.getAttribute('data-theme')).toBe(theme)
    expect(useUi.getState().person).toBe('carlos')
    localStorage.removeItem('ecosemantic-page')
  })

  it('opens a pinned tab of a page the explorer replaces on its explorer', async () => {
    const pinned = [
      { id: 'search:fixture:processes', kind: 'search', title: 'Processes · fixture', path: '/databases/fixture/search/processes' },
      { id: 'background:fixture:p1', kind: 'background', title: 'p1', path: '/databases/fixture/processes/p1' },
      { id: 'system:s1', kind: 'system', title: 's1', path: '/systems/s1' },
    ]
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { pinned }, version: 3 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().pinned.map((entry) => entry.kind)).toEqual(['explorer', 'explorer', 'system'])
    expect(useUi.getState().pinned.map((entry) => entry.path)).toEqual([
      '/databases/fixture/search/processes',
      '/databases/fixture/processes/p1',
      '/systems/s1',
    ])
    localStorage.removeItem('ecosemantic-page')
  })

  it('keeps a theme saved at version 2', async () => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 2 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().theme).toBe('dark')
    localStorage.removeItem('ecosemantic-page')
  })

  it('folds a section and unfolds it', () => {
    useUi.getState().setSectionCollapsed('general', true)
    expect(useUi.getState().collapsed.general).toBe(true)
    useUi.getState().setSectionCollapsed('general', false)
    expect(useUi.getState().collapsed.general).toBe(false)
  })

  it('persists the fold of the build timeline and the width the inspector was dragged to', async () => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().timelineOpen).toBe(true)
    expect(useUi.getState().inspectorWidth).toBeNull()
    useUi.getState().setTimelineOpen(false)
    useUi.getState().setInspectorWidth(612)
    const saved = JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as { state: { timelineOpen: boolean; inspectorWidth: number | null } }
    expect(saved.state.timelineOpen).toBe(false)
    expect(saved.state.inspectorWidth).toBe(612)
    useUi.setState({ timelineOpen: true, inspectorWidth: null })
    localStorage.removeItem('ecosemantic-page')
  })

  it('persists the width the result drawer was dragged to, apart from the inspector width', async () => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().resultWidth).toBeNull()
    useUi.getState().setInspectorWidth(480)
    useUi.getState().setResultWidth(880)
    const saved = JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as { state: { inspectorWidth: number | null; resultWidth: number | null } }
    expect(saved.state.inspectorWidth).toBe(480)
    expect(saved.state.resultWidth).toBe(880)
    useUi.setState({ inspectorWidth: null, resultWidth: null })
    localStorage.removeItem('ecosemantic-page')
  })

  it('persists the place the canvas tools were dropped at', async () => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().toolsOffset).toBeNull()
    useUi.getState().setToolsOffset({ x: -120, y: 340 })
    const saved = JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as { state: { toolsOffset: { x: number; y: number } | null } }
    expect(saved.state.toolsOffset).toEqual({ x: -120, y: 340 })
    useUi.setState({ toolsOffset: null })
    localStorage.removeItem('ecosemantic-page')
  })

  it('persists the databases a person folded and opened', async () => {
    useUi.setState({ navDatabases: {} })
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().navDatabases).toEqual({})
    useUi.getState().toggleNavDatabase('fixture')
    expect(useUi.getState().navDatabases).toEqual({ fixture: true })
    const saved = JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as { state: { navDatabases: Record<string, boolean> } }
    expect(saved.state.navDatabases).toEqual({ fixture: true })
    localStorage.removeItem('ecosemantic-page')
  })

  it('the chosen categories are persisted', async () => {
    useUi.setState({ resultCategories: {} })
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().resultCategories).toEqual({})
    useUi.getState().setResultCategory('s1', 'm_gwp')
    expect(useUi.getState().resultCategories).toEqual({ s1: 'm_gwp' })
    const saved = JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as { state: { resultCategories: Record<string, string> } }
    expect(saved.state.resultCategories).toEqual({ s1: 'm_gwp' })
    localStorage.removeItem('ecosemantic-page')
  })

  it('chooses an entry and a process, and forgets both when the canvas takes another system', () => {
    useUi.getState().setCanvasSystem('s1')
    useUi.getState().chooseEntry({ systemId: 's1', seq: 2, hash: 'h2' })
    useUi.getState().chooseProcess('p1')
    useUi.getState().setCanvasSystem('s1')
    expect(useUi.getState().chosenEntry?.seq).toBe(2)
    expect(useUi.getState().chosenProcess).toBe('p1')
    useUi.getState().setCanvasSystem('s2')
    expect(useUi.getState().chosenEntry).toBeNull()
    expect(useUi.getState().chosenProcess).toBeNull()
  })

  it('keeps the canvas state on the system it belongs to and clears it when the canvas takes another', () => {
    useUi.getState().setCanvasSystem('s1')
    useUi.getState().setCanvasVariant('heavy')
    useUi.getState().setCanvasSystem('s1')
    expect(useUi.getState().canvasVariant).toBe('heavy')
    useUi.getState().setCanvasSystem('s2')
    expect(useUi.getState().canvasVariant).toBeNull()
  })

  it('counts from the seq last seen, once a page load, and remembers the latest seen', () => {
    useUi.setState({ seen: { s1: 2 }, since: {} })
    useUi.getState().look('s1', 4)
    expect(useUi.getState().since.s1).toBe(2)
    expect(useUi.getState().seen.s1).toBe(4)
    useUi.getState().look('s1', 6)
    expect(useUi.getState().since.s1).toBe(2)
    expect(useUi.getState().seen.s1).toBe(6)
    useUi.getState().markSeen('s1', 6)
    expect(useUi.getState().since.s1).toBe(6)
  })

  it('finds nothing new in a system never seen', () => {
    useUi.setState({ seen: {}, since: {} })
    useUi.getState().look('s2', 3)
    expect(useUi.getState().since.s2).toBe(3)
  })

  it('starts scaled on every load, whatever an earlier visit left persisted', async () => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { scaledView: false, formulaValues: true }, version: 0 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().scaledView).toBe(true)
    expect(useUi.getState().formulaValues).toBe(true)
    localStorage.removeItem('ecosemantic-page')
  })

  it('opens the ordinary sheet on every load, whatever an earlier visit left saved', async () => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark', sheetShort: true }, version: 5 }))
    await useUi.persist.rehydrate()
    expect(useUi.getState().sheetShort).toBe(false)
    useUi.getState().setSheetShort(true)
    const saved = JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as { state: { sheetShort?: boolean } }
    expect(saved.state.sheetShort).toBeUndefined()
    useUi.setState({ sheetShort: false })
    localStorage.removeItem('ecosemantic-page')
  })
})

describe('hosted page store', () => {
  const stored = <T,>(): T => JSON.parse(localStorage.getItem('ecosemantic-page') ?? '{}') as T

  function hostWindow(): void {
    vi.stubGlobal('name', 'ecosemantic-hosted')
    vi.stubGlobal('parent', { postMessage: vi.fn() })
  }

  beforeEach(() => {
    vi.resetModules()
    localStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    localStorage.clear()
  })

  it('opens with the inspector closed and the build strip folded when hosted', async () => {
    hostWindow()
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { inspector: 'widened', timelineOpen: true, theme: 'dark' }, version: 5 }))
    const { useUi: hostedUi } = await import('@/store/ui')
    const state = hostedUi.getState()
    expect(state.inspector).toBe('closed')
    expect(state.timelineOpen).toBe(false)
    expect(state.theme).toBe('dark')
  })

  it('keeps what the page remembers elsewhere', async () => {
    hostWindow()
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { inspector: 'widened', timelineOpen: true, theme: 'dark' }, version: 5 }))
    const { useUi: hostedUi } = await import('@/store/ui')
    hostedUi.getState().setInspector('open')
    hostedUi.getState().setFormulaValues(true)
    expect(hostedUi.getState().inspector).toBe('open')
    const saved = stored<{ state: { inspector: string; timelineOpen: boolean; formulaValues: boolean } }>()
    expect(saved.state.inspector).toBe('widened')
    expect(saved.state.timelineOpen).toBe(true)
    expect(saved.state.formulaValues).toBe(true)
  })

  it('takes a panel another tab changed', async () => {
    hostWindow()
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { inspector: 'widened', timelineOpen: true, theme: 'dark' }, version: 5 }))
    const { useUi: hostedUi } = await import('@/store/ui')
    const saved = stored<{ state: Record<string, unknown>; version: number }>()
    localStorage.setItem('ecosemantic-page', JSON.stringify({ ...saved, state: { ...saved.state, inspector: 'closed' } }))
    hostedUi.getState().setFormulaValues(true)
    expect(stored<{ state: { inspector: string } }>().state.inspector).toBe('closed')
  })

  it('leaves out a panel nothing is stored for', async () => {
    hostWindow()
    const { useUi: hostedUi } = await import('@/store/ui')
    hostedUi.getState().setFormulaValues(true)
    const saved = stored<{ state: Record<string, unknown> }>()
    expect('inspector' in saved.state).toBe(false)
    expect('timelineOpen' in saved.state).toBe(false)
  })

  it.each([
    ['collapsed', 'closed'],
    ['expanded', 'widened'],
  ])('carries a panel saved at version 4 over for the bare page: %s', async (panelMode, inspector) => {
    hostWindow()
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { panelMode, theme: 'dark' }, version: 4 }))
    await import('@/store/ui')
    const saved = stored<{ version: number; state: { inspector: string } }>()
    expect(saved.version).toBe(5)
    expect(saved.state.inspector).toBe(inspector)
  })

  it('stores its panels as before when not hosted', async () => {
    const { useUi: bareUi } = await import('@/store/ui')
    bareUi.getState().setInspector('closed')
    expect(stored<{ state: { inspector: string } }>().state.inspector).toBe('closed')
  })
})
