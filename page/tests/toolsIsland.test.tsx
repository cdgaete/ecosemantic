import { act, waitFor } from '@testing-library/react'
import { useUi } from '@/store/ui'
import { clearanceOf, useClearance, type Box, type Clearance, type Measured } from '@/window/clearance'
import { SlotsProvider } from '@/window/slots'
import { ToolsIsland } from '@/window/ToolsIsland'
import { renderAt } from './render'

const FRAME: Box = { left: 0, top: 0, right: 1440, bottom: 900 }
const DOCKED: Box = { left: 520, top: 12, right: 920, bottom: 50 }
const NAME: Measured = { side: 'top', box: { left: 12, top: 12, right: 300, bottom: 110 } }

class Watching implements ResizeObserver {
  static all: Watching[] = []
  private readonly callback: ResizeObserverCallback
  private active = true
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
    Watching.all.push(this)
  }
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {
    this.active = false
  }
  fire(): void {
    if (this.active) this.callback([], this)
  }
}

function islandAt(island: HTMLElement, docked: Box): void {
  const laid = { offsetLeft: docked.left, offsetTop: docked.top, offsetWidth: docked.right - docked.left, offsetHeight: docked.bottom - docked.top }
  for (const [name, value] of Object.entries(laid)) Object.defineProperty(island, name, { value, configurable: true })
  act(() => useClearance.setState({ clearance: { ...useClearance.getState().clearance } }))
}

function measure(measured: Measured[]): Clearance {
  const clearance = clearanceOf(FRAME, measured)
  act(() => useClearance.getState().setClearance(clearance, measured))
  return clearance
}

function clearance(right: number): void {
  act(() => useClearance.setState({ clearance: { left: 12, top: 122, right, bottom: 12 } }))
}

function drawn(): HTMLElement {
  const island = document.querySelector('[data-tools]')
  if (!(island instanceof HTMLElement)) throw new Error('the tools island is not drawn')
  return island
}

describe('the island of the canvas tools', () => {
  beforeEach(() => {
    window.innerWidth = 1440
    Watching.all = []
    useUi.setState({ toolsOffset: null })
    useClearance.setState({ clearance: { left: 12, top: 12, right: 12, bottom: 12 }, measured: [] })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('stays at the top centre when the inspector shares its width but begins below it', async () => {
    renderAt('/', <SlotsProvider><ToolsIsland /></SlotsProvider>)
    islandAt(drawn(), DOCKED)
    const inspector: Measured = { side: 'right', box: { left: 500, top: 135, right: 1428, bottom: 900 } }
    measure([{ side: 'top', box: DOCKED, tools: true }, NAME, inspector])
    await waitFor(() => expect(drawn().style.transform).toBe(''))
    expect(drawn()).toHaveAttribute('data-clear', 'top')
    expect(inspector.box.left).toBeLessThan(DOCKED.right)
    expect(inspector.box.top).toBeGreaterThanOrEqual(DOCKED.bottom)
  })

  it('settles below the top clearance when an inspector covers the docked place', async () => {
    renderAt('/', <SlotsProvider><ToolsIsland /></SlotsProvider>)
    islandAt(drawn(), DOCKED)
    const inspector: Measured = { side: 'right', box: { left: 500, top: 0, right: 1428, bottom: 900 } }
    measure([{ side: 'top', box: DOCKED, tools: true }, NAME, inspector])
    await waitFor(() => expect(drawn().style.transform).toBe('translate(-432px, 110px)'))
    expect(drawn()).not.toHaveAttribute('data-clear')
    const box = { left: DOCKED.left - 432, top: DOCKED.top + 110, right: DOCKED.right - 432, bottom: DOCKED.bottom + 110 }
    expect(box.top).toBe(NAME.box.bottom + 12)
    expect(box.left).toBeLessThan(inspector.box.left)
  })

  it('runs a saved drop that asks for the dock through the covered-dock check', async () => {
    useUi.setState({ toolsOffset: { x: 0, y: -20 } })
    renderAt('/', <SlotsProvider><ToolsIsland /></SlotsProvider>)
    islandAt(drawn(), DOCKED)
    const inspector: Measured = { side: 'right', box: { left: 500, top: 0, right: 1428, bottom: 900 } }
    measure([NAME, inspector])
    await waitFor(() => expect(drawn().style.transform).toBe('translate(-432px, 110px)'))
    const box = { left: DOCKED.left - 432, top: DOCKED.top + 110, right: DOCKED.right - 432, bottom: DOCKED.bottom + 110 }
    expect(box.top).toBe(NAME.box.bottom + 12)
    expect(box.right).toBeLessThan(inspector.box.left)
  })

  it('holds a dropped island that fits left of the inspector', async () => {
    useUi.setState({ toolsOffset: { x: 600, y: 300 } })
    renderAt('/', <SlotsProvider><ToolsIsland /></SlotsProvider>)
    islandAt(drawn(), DOCKED)
    clearance(424)
    await waitFor(() => expect(drawn().style.transform).toBe('translate(96px, 300px)'))
    expect(drawn()).not.toHaveAttribute('data-clear')
  })

  it('docks when the inspector leaves the clear area too narrow to hold it', async () => {
    useUi.setState({ toolsOffset: { x: 600, y: 300 } })
    renderAt('/', <SlotsProvider><ToolsIsland /></SlotsProvider>)
    islandAt(drawn(), { left: 180, top: 12, right: 1260, bottom: 92 })
    clearance(424)
    await waitFor(() => expect(drawn().style.transform).toBe(''))
    expect(drawn()).toHaveAttribute('data-clear', 'top')
    expect(useUi.getState().toolsOffset).toEqual({ x: 600, y: 300 })
  })

  it('moves a kept place when the inspector opens over it, and restores it when the inspector closes', async () => {
    useUi.setState({ toolsOffset: { x: 600, y: 300 } })
    renderAt('/', <SlotsProvider><ToolsIsland /></SlotsProvider>)
    islandAt(drawn(), DOCKED)
    clearance(12)
    await waitFor(() => expect(drawn().style.transform).toBe('translate(508px, 300px)'))
    clearance(424)
    await waitFor(() => expect(drawn().style.transform).toBe('translate(96px, 300px)'))
    clearance(12)
    await waitFor(() => expect(drawn().style.transform).toBe('translate(508px, 300px)'))
    expect(useUi.getState().toolsOffset).toEqual({ x: 600, y: 300 })
  })

  it('re-settles a dropped island that changes width while the clearance stays the same', async () => {
    vi.stubGlobal('ResizeObserver', Watching)
    Watching.all = []
    useUi.setState({ toolsOffset: { x: 600, y: 300 } })
    renderAt('/', <SlotsProvider><ToolsIsland /></SlotsProvider>)
    const island = drawn()
    islandAt(island, DOCKED)
    clearance(424)
    await waitFor(() => expect(island.style.transform).toBe('translate(96px, 300px)'))
    Object.defineProperties(island, {
      offsetWidth: { value: 1080, configurable: true },
      offsetHeight: { value: 80, configurable: true },
    })
    act(() => Watching.all.forEach((observer) => observer.fire()))
    await waitFor(() => expect(island.style.transform).toBe(''))
    expect(island).toHaveAttribute('data-clear', 'top')
    Object.defineProperties(island, {
      offsetWidth: { value: DOCKED.right - DOCKED.left, configurable: true },
      offsetHeight: { value: DOCKED.bottom - DOCKED.top, configurable: true },
    })
    act(() => Watching.all.forEach((observer) => observer.fire()))
    await waitFor(() => expect(island.style.transform).toBe('translate(96px, 300px)'))
  })
})
