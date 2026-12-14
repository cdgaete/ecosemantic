import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { api } from '@/api/client'
import type { ServerInfo } from '@/api/types'
import { useUi } from '@/store/ui'
import { Dock } from '@/window/Dock'
import { NavigationSheet } from '@/window/NavigationSheet'
import databases from './fixtures/databases.json'
import server from './fixtures/server.json'
import systems from './fixtures/systems.json'
import { layoutAnswer } from './placements'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      server: vi.fn(async () => server),
      systems: vi.fn(async () => systems),
      databases: vi.fn(async () => databases),
      layout: vi.fn(async () => layoutAnswer({ stages: [], shared_suppliers: [] })),
    },
  }
})

function Frame() {
  return (
    <>
      <Dock menus={null} />
      <NavigationSheet />
      <button type="button">Elsewhere</button>
    </>
  )
}

function openSheet(): void {
  useUi.setState({ navOpen: true })
}

function sheet(): HTMLElement | null {
  return document.querySelector('aside[aria-label="Navigation"]')
}

describe('the navigation sheet', () => {
  beforeEach(() => {
    useUi.setState({ navOpen: false, profileMenu: null, person: null })
    vi.mocked(api.server).mockResolvedValue(server as unknown as ServerInfo)
  })

  it('closes on a pointer pressed outside it', () => {
    openSheet()
    renderAt('/', <Frame />)
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Elsewhere' }), { button: 0 })
    expect(useUi.getState().navOpen).toBe(false)
    expect(sheet()).toBeNull()
  })

  it('stays open on a pointer pressed inside it', () => {
    openSheet()
    renderAt('/', <Frame />)
    const panel = sheet()
    expect(panel).not.toBeNull()
    fireEvent.pointerDown(within(panel as HTMLElement).getByText('Navigation'), { button: 0 })
    expect(useUi.getState().navOpen).toBe(true)
    expect(sheet()).not.toBeNull()
  })

  it('closes once when the dock toggle is pressed while it is open', () => {
    openSheet()
    const flips: boolean[] = [true]
    const stop = useUi.subscribe((state) => {
      if (flips[flips.length - 1] !== state.navOpen) flips.push(state.navOpen)
    })
    renderAt('/', <Frame />)
    const toggle = screen.getByRole('button', { name: 'Navigation' })
    fireEvent.pointerDown(toggle, { button: 0 })
    fireEvent.click(toggle)
    stop()
    expect(flips).toEqual([true, false])
    expect(sheet()).toBeNull()
  })

  it('stays open while a menu portalled out of it is used', async () => {
    openSheet()
    renderAt('/', <Frame />)
    const panel = sheet() as HTMLElement
    fireEvent.pointerDown(within(panel).getByRole('button', { name: /^Profile: / }), { button: 0 })
    const field = await screen.findByLabelText('Your name on this browser')
    expect(panel.contains(field)).toBe(false)
    fireEvent.pointerDown(field, { button: 0 })
    await waitFor(() => expect(useUi.getState().navOpen).toBe(true))
    expect(sheet()).not.toBeNull()
    expect(screen.getByRole('menu')).toBeInTheDocument()
  })

  it('stays open on a pointer pressed inside a dialog standing outside it', () => {
    openSheet()
    renderAt('/', <Frame />)
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    dialog.setAttribute('aria-label', 'New request')
    const field = document.createElement('input')
    dialog.append(field)
    document.body.append(dialog)
    fireEvent.pointerDown(field, { button: 0 })
    dialog.remove()
    expect(useUi.getState().navOpen).toBe(true)
  })

  it('closes even when an outside canvas element stops pointerdown propagation', () => {
    openSheet()
    renderAt('/', <Frame />)
    const pane = document.createElement('div')
    pane.addEventListener('pointerdown', (event) => event.stopPropagation())
    document.body.append(pane)
    fireEvent.pointerDown(pane, { button: 0 })
    pane.remove()
    expect(useUi.getState().navOpen).toBe(false)
    expect(sheet()).toBeNull()
  })
})
