import { act, fireEvent, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { api } from '@/api/client'
import type { ServerInfo } from '@/api/types'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'
import { useUi } from '@/store/ui'
import { Dock } from '@/window/Dock'
import { NavPane } from '@/window/NavPane'
import { NavigationSheet } from '@/window/NavigationSheet'
import { ProfileLink } from '@/window/Profile'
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

const LOCAL = server as unknown as ServerInfo
const SIGNED_IN = { ...server, person: { id: 'ana', name: 'Ana Torres' }, account: 'https://bridge.test' } as unknown as ServerInfo
const UNNAMED = { ...server, person: { id: 'ana', name: null }, account: null } as unknown as ServerInfo

async function corner(): Promise<HTMLElement> {
  return screen.findByRole('button', { name: /^Profile: / })
}

async function signedInAs(name: string): Promise<HTMLElement> {
  await screen.findByRole('menu')
  return screen.getByText((_, element) => element?.tagName === 'P' && element.textContent === `Signed in as ${name}`)
}

function Form() {
  const [open, setOpen] = useState(true)
  return (
    <>
      <Dock menus={null} />
      <NavigationSheet />
      <Dialog open={open} onOpenChange={(next) => (next ? undefined : setOpen(false))}>
        <DialogContent>
          <DialogTitle>New request</DialogTitle>
          <p>
            Add your name in <ProfileLink onOpen={() => setOpen(false)} /> to post requests.
          </p>
        </DialogContent>
      </Dialog>
    </>
  )
}

function menuOpened(): void {
  fireEvent.pointerDown(screen.getByRole('button', { name: /^Profile: / }), { button: 0 })
}

describe('the profile', () => {
  beforeEach(() => {
    useUi.setState({ person: null, profileMenu: null, navOpen: false })
    vi.mocked(api.server).mockResolvedValue(LOCAL)
  })

  it('stands at the foot of the navigation, unnamed while this browser holds no name', async () => {
    renderAt('/', <NavPane />)
    const button = await corner()
    expect(button).toHaveAccessibleName('Profile: Add your name')
    expect(screen.getByText('Add your name')).toBeInTheDocument()
    expect(button.querySelector('[data-avatar="none"]')).not.toBeNull()
    const row = await screen.findByRole('link', { name: /^fixture/ })
    expect(row.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('sets the name on this browser from its menu, and clears it again', async () => {
    renderAt('/', <NavPane />)
    menuOpened()
    const field = await screen.findByLabelText('Your name on this browser')
    fireEvent.change(field, { target: { value: 'Carlos Gaete' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(useUi.getState().person).toBe('Carlos Gaete')
    expect(await screen.findByText('Carlos Gaete')).toBeInTheDocument()
    expect((await corner()).querySelector('[data-avatar="initials"]')?.textContent).toBe('CG')
    menuOpened()
    const again = await screen.findByLabelText('Your name on this browser')
    expect(again).toHaveValue('Carlos Gaete')
    fireEvent.change(again, { target: { value: '  ' } })
    fireEvent.keyDown(again, { key: 'Enter' })
    expect(useUi.getState().person).toBeNull()
    expect(await screen.findByText('Add your name')).toBeInTheDocument()
  })

  it('states the engine the page talks to, with its version, as a line of fact', async () => {
    renderAt('/', <NavPane />)
    menuOpened()
    expect(await screen.findByText(`Engine ${window.location.host} · version ${server.version}`)).toBeInTheDocument()
  })

  it('reads the person the server is signed in as, with the account page it serves', async () => {
    vi.mocked(api.server).mockResolvedValue(SIGNED_IN)
    renderAt('/', <NavPane />)
    fireEvent.pointerDown(await screen.findByRole('button', { name: 'Profile: Ana Torres' }), { button: 0 })
    expect(await signedInAs('Ana Torres')).toBeInTheDocument()
    expect(screen.queryByLabelText('Your name on this browser')).toBeNull()
    const link = screen.getByRole('menuitem', { name: 'Your account' })
    expect(link).not.toHaveAttribute('target')
    expect(link.getAttribute('href')).toMatch(/^https:\/\/bridge\.test\?back=/)
    expect(link.getAttribute('href')).not.toContain('token=')
    expect(useUi.getState().person).toBeNull()
  })

  it('names a signed-in person without a name by their id, and links no account the platform does not serve', async () => {
    vi.mocked(api.server).mockResolvedValue(UNNAMED)
    renderAt('/', <NavPane />)
    fireEvent.pointerDown(await screen.findByRole('button', { name: 'Profile: ana' }), { button: 0 })
    expect(await signedInAs('ana')).toBeInTheDocument()
    expect(screen.queryByRole('menuitem')).toBeNull()
  })

  it('leaves the dialog its sentence stands in and sets the name in the dock menu', async () => {
    renderAt('/', <Form />)
    fireEvent.click(await screen.findByText('Profile'))
    const field = await screen.findByLabelText('Your name on this browser')
    expect(field).toHaveAttribute('id', 'profile-name-dock')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(useUi.getState().profileMenu).toBe('dock')
    expect(useUi.getState().navOpen).toBe(false)
    fireEvent.change(field, { target: { value: 'Carlos' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(useUi.getState().person).toBe('Carlos')
    expect(await screen.findByRole('button', { name: 'Profile: Carlos' })).toBeInTheDocument()
  })

  it('stands in the dock beside the dark theme as a compact corner that opens its own menu', async () => {
    renderAt('/', <Dock menus={null} />)
    const button = await corner()
    expect(button).toHaveAccessibleName('Profile: Add your name')
    expect(button.className).toContain('size-7')
    expect(button.querySelector('[data-avatar="none"]')).not.toBeNull()
    const dark = screen.getByRole('button', { name: 'Dark theme' })
    expect(dark.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    fireEvent.pointerDown(button, { button: 0 })
    expect(await screen.findByLabelText('Your name on this browser')).toHaveAttribute('id', 'profile-name-dock')
    expect(useUi.getState().profileMenu).toBe('dock')
  })

  it('opens each menu on its own while the dock and the navigation are both mounted', async () => {
    renderAt(
      '/',
      <>
        <Dock menus={null} />
        <NavigationSheet />
      </>,
    )
    act(() => useUi.setState({ navOpen: true }))
    const panel = document.querySelector('aside[aria-label="Navigation"]') as HTMLElement
    const inNavigation = within(panel).getByRole('button', { name: 'Profile: Add your name' })
    expect(document.querySelectorAll('[aria-label="Profile: Add your name"]')).toHaveLength(2)
    fireEvent.pointerDown(inNavigation, { button: 0 })
    expect(await screen.findByLabelText('Your name on this browser')).toHaveAttribute('id', 'profile-name-nav')
    expect(useUi.getState().profileMenu).toBe('nav')
    expect(useUi.getState().navOpen).toBe(true)
    expect(screen.getAllByRole('menu')).toHaveLength(1)
    act(() => useUi.setState({ profileMenu: null }))
    const [dockTrigger] = [...document.querySelectorAll<HTMLElement>('[aria-label="Profile: Add your name"]')]
    fireEvent.pointerDown(dockTrigger, { button: 0 })
    expect(await screen.findByLabelText('Your name on this browser')).toHaveAttribute('id', 'profile-name-dock')
    expect(useUi.getState().profileMenu).toBe('dock')
    // The dock stands outside the navigation, so pressing its trigger closes the sheet.
    expect(useUi.getState().navOpen).toBe(false)
    expect(screen.getAllByRole('menu')).toHaveLength(1)
  })

  it('reads the person the server is signed in as in the dock, with the account page it serves', async () => {
    vi.mocked(api.server).mockResolvedValue(SIGNED_IN)
    renderAt('/', <Dock menus={null} />)
    fireEvent.pointerDown(await screen.findByRole('button', { name: 'Profile: Ana Torres' }), { button: 0 })
    expect(await signedInAs('Ana Torres')).toBeInTheDocument()
    const link = screen.getByRole('menuitem', { name: 'Your account' })
    expect(link).not.toHaveAttribute('target')
    expect(link.getAttribute('href')).toMatch(/^https:\/\/bridge\.test\?back=/)
    expect(link.getAttribute('href')).not.toContain('token=')
  })

  it('draws the name this browser holds while the server has not said who is signed in', async () => {
    useUi.setState({ person: 'Carlos' })
    vi.mocked(api.server).mockImplementation(() => new Promise(() => undefined))
    renderAt('/', <NavPane />)
    expect(await screen.findByRole('button', { name: 'Profile: Carlos' })).toBeInTheDocument()
    menuOpened()
    expect(await screen.findByLabelText('Your name on this browser')).toBeInTheDocument()
  })
})
