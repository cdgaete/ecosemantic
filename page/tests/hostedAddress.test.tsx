import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { App } from '@/App'
import { api } from '@/api/client'
import type { ServerInfo } from '@/api/types'
import { HOSTED_NAME, goOf, leave } from '@/lib/hosted'
import { useUi } from '@/store/ui'
import { NavPane } from '@/window/NavPane'
import { useMenus } from '@/window/useMenus'
import { layoutAnswer } from './placements'
import { renderAt } from './render'
import { setDark } from './setup'
import systems from './fixtures/systems.json'
import home from './fixtures/home.json'
import system from './fixtures/system.json'
import databases from './fixtures/databases.json'
import runs from './fixtures/runs.json'
import validation from './fixtures/validation.json'
import log from './fixtures/log.json'
import requests from './fixtures/requests.json'
import elementaryFlow from './fixtures/elementary_flow.json'
import agents from './fixtures/agents.json'
import impact from './fixtures/impact.json'
import contributions from './fixtures/contributions_path.json'
import server from './fixtures/server.json'
import type { ProductSystem } from '@/api/types'

const leaveSpy = vi.hoisted(() => vi.fn<(view: Window, href: string) => void>())

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      systems: vi.fn(async () => systems),
      home: vi.fn(async () => home),
      system: vi.fn(async () => system),
      version: vi.fn(async () => system.value),
      databases: vi.fn(async () => databases),
      validation: vi.fn(async () => validation),
      log: vi.fn(async () => log),
      requests: vi.fn(async () => requests),
      elementaryFlow: vi.fn(async () => elementaryFlow),
      agents: vi.fn(async () => agents),
      server: vi.fn(async () => server),
      runs: vi.fn(async () => ({ ...runs, value: [{ ...runs.value[0], status: 'running', open: true }] })),
      layout: vi.fn(async () => layoutAnswer(system.value as ProductSystem)),
      releaseCards: vi.fn(async () => layoutAnswer(system.value as ProductSystem)),
      calculations: vi.fn(async () => ({ value: [] })),
      impact: vi.fn(async () => impact),
      contributions: vi.fn(async () => contributions),
    },
  }
})

vi.mock('@/lib/hosted', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/lib/hosted')>()
  leaveSpy.mockImplementation((view, href) => original.leave(view, href))
  return { ...original, leave: leaveSpy }
})

const SIGNED_IN = { ...server, person: { id: 'ana', name: 'Ana Torres' }, account: 'https://bridge.test' } as unknown as ServerInfo

function stubHost() {
  const post = vi.fn()
  const theme = vi.fn()
  vi.stubGlobal('name', HOSTED_NAME)
  vi.stubGlobal('parent', {
    postMessage: (data: unknown, origin: string) => {
      const kind = typeof data === 'object' && data !== null ? (data as { kind?: unknown }).kind : undefined
      if (kind === 'theme') theme(data, origin)
      else post(data, origin)
    },
  })
  return { post, theme }
}

function message(data: unknown, options: { origin?: string; source?: unknown } = {}): MessageEvent {
  const event = new MessageEvent('message', { data, origin: options.origin ?? window.location.origin })
  Object.defineProperty(event, 'source', { value: 'source' in options ? options.source : window.parent, configurable: true })
  return event
}

function deliver(data: unknown, options?: { origin?: string; source?: unknown }): void {
  window.dispatchEvent(message(data, options))
}

function Place() {
  const location = useLocation()
  return (
    <>
      <output data-testid="place">{`${location.pathname}${location.search}${location.hash}`}</output>
      <output data-testid="state">{JSON.stringify(location.state ?? null)}</output>
    </>
  )
}

const place = () => screen.getByTestId('place').textContent ?? ''
const placeState = () => screen.getByTestId('state').textContent ?? ''

function Scene({ to, bump = false, replace = false, state }: { to?: string; bump?: boolean; replace?: boolean; state?: unknown }) {
  const [count, setCount] = useState(0)
  const navigate = useNavigate()
  return (
    <>
      <App router={false} />
      {to === undefined ? null : (
        <button type="button" onClick={() => navigate(to, { replace, state })}>
          leap
        </button>
      )}
      {bump ? (
        <button type="button" onClick={() => setCount(count + 1)}>
          {`bump ${count}`}
        </button>
      ) : null}
      <Place />
    </>
  )
}

function AccountCommand() {
  const { menus } = useMenus()
  const account = menus.flatMap((menu) => menu.items).find((item) => item.key === 'account')
  const profile = account?.items?.find((item) => item.key === 'account-profile')
  if (profile === undefined) return null
  return (
    <button type="button" onClick={() => profile.run?.()}>
      Open account
    </button>
  )
}

describe('the hosted page', () => {
  beforeEach(() => {
    useUi.setState({
      pinned: [],
      details: null,
      lastDetails: null,
      canvasSystemId: null,
      inspector: 'open',
      inspectorWidth: null,
      resultWidth: null,
      resultWidened: false,
      timelineOpen: true,
      toolsOffset: null,
      origins: { explorer: null, results: null },
      sheetOpen: false,
      navOpen: false,
      paletteOpen: false,
      profileMenu: null,
      person: null,
    })
    window.innerWidth = 1024
    vi.mocked(api.server).mockResolvedValue(server as unknown as ServerInfo)
    leaveSpy.mockClear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    window.innerWidth = 1024
    act(() => useUi.getState().setTheme('light'))
    setDark(false)
  })

  it('tells the host its address and system', async () => {
    const { post } = stubHost()
    renderAt('/systems/s1/general?token=t#x', <App router={false} />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s1'))
    await act(async () => undefined)
    expect(post).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledWith(
      { source: 'ecosemantic-page', kind: 'at', path: '/systems/s1/general#x', system: 's1', title: document.title, state: null, entry: 'same' },
      window.location.origin,
    )
  })

  it("never pairs one system's address with another system", async () => {
    const { post } = stubHost()
    renderAt('/systems/s1/general', <Scene to="/systems/s2/general" />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s1'))
    await act(async () => undefined)
    expect(post).toHaveBeenCalledTimes(1)
    expect(post.mock.calls[0][0]).toMatchObject({ path: '/systems/s1/general', system: 's1', state: null, entry: 'same' })
    fireEvent.click(screen.getByRole('button', { name: 'leap' }))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s2'))
    await act(async () => undefined)
    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[1][0]).toMatchObject({ source: 'ecosemantic-page', kind: 'at', path: '/systems/s2/general', system: 's2', state: null, entry: 'new' })
  })

  it('tells it again when either changes, and only then', async () => {
    const { post } = stubHost()
    renderAt('/systems/s1/general', <Scene to="/databases/fixture/datasets" bump />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s1'))
    await act(async () => undefined)
    fireEvent.click(screen.getByRole('button', { name: 'leap' }))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[1][0]).toMatchObject({ path: '/databases/fixture/datasets', system: 's1', state: null, entry: 'new' })
    fireEvent.click(screen.getByRole('button', { name: /^bump/ }))
    await act(async () => undefined)
    expect(post).toHaveBeenCalledTimes(2)
    act(() => useUi.getState().setCanvasSystem(null))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(3))
    await act(async () => undefined)
    expect(post).toHaveBeenCalledTimes(3)
    expect(post.mock.calls[2][0]).toMatchObject({ path: '/databases/fixture/datasets', system: null, state: null, entry: 'same' })
  })

  it('goes where its host says', async () => {
    const { post } = stubHost()
    renderAt('/systems/s1?token=t', <Scene />)
    await waitFor(() => expect(post).toHaveBeenCalled())
    deliver({ source: 'ecosemantic-host', kind: 'go', path: '/systems/s2', state: null, entry: 'new' })
    await waitFor(() => expect(place()).toBe('/systems/s2?token=t'))
  })

  it('ignores a stranger', async () => {
    const { post } = stubHost()
    renderAt('/systems/s1/general', <Scene />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s1'))
    await act(async () => undefined)
    const data = { source: 'ecosemantic-host', kind: 'go', path: '/systems/s2', state: null, entry: 'new' }
    act(() => {
      deliver(data, { origin: 'http://elsewhere.test' })
      deliver(data, { source: {} })
      deliver(data, { source: null })
      deliver(null)
      deliver('https://evil.example')
      deliver({ source: 'another-page', kind: 'go', path: '/systems/s2', state: null, entry: 'new' })
      deliver({ source: 'ecosemantic-host', kind: 'at', path: '/systems/s2' })
    })
    expect(place()).toBe('/systems/s1/general')
    expect(post).toHaveBeenCalledTimes(1)
  })

  it('refuses a path that leaves the site', () => {
    const goPath = (path: string) => goOf(message({ source: 'ecosemantic-host', kind: 'go', path, state: null, entry: 'new' }), window)
    expect(goPath('/systems/s2')).toEqual({ source: 'ecosemantic-host', kind: 'go', path: '/systems/s2', state: null, entry: 'new' })
    for (const path of ['//evil.example', 'https://evil.example', '/\\evil.example', 'systems/s2']) {
      expect(() => goPath(path)).toThrow(path)
    }
    expect(goOf(message({ source: 'ecosemantic-host', kind: 'go', path: '/systems/s2', entry: 'new' }), window)).toEqual({ source: 'ecosemantic-host', kind: 'go', path: '/systems/s2', state: null, entry: 'new' })
    expect(goOf(message({ source: 'ecosemantic-host', kind: 'go', path: '/systems/s2', state: null }), window)).toBeNull()
    expect(goOf(message({ source: 'ecosemantic-host', kind: 'go', path: '/systems/s2', state: null, entry: 'other' }), window)).toBeNull()
  })

  it("tells 'new' with the state a person's move carried", async () => {
    const { post } = stubHost()
    renderAt('/systems/s1/general', <Scene to="/databases/fixture/datasets" state={{ from: 'person' }} />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s1'))
    await act(async () => undefined)
    fireEvent.click(screen.getByRole('button', { name: 'leap' }))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(post.mock.calls[1][0]).toMatchObject({ path: '/databases/fixture/datasets', state: { from: 'person' }, entry: 'new' })
  })

  it("tells 'same' when the system changes at an address already told", async () => {
    const { post } = stubHost()
    renderAt('/systems/s1/general', <Scene />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s1'))
    await act(async () => undefined)
    act(() => useUi.getState().setCanvasSystem(null))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(post.mock.calls[1][0]).toMatchObject({ path: '/systems/s1/general', system: null, entry: 'same' })
  })

  it("lands on the state of a go with entry 'same' and tells 'same'", async () => {
    const { post } = stubHost()
    renderAt('/brand?token=t', <Scene />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await act(async () => undefined)
    deliver({ source: 'ecosemantic-host', kind: 'go', path: '/templates', state: { tab: 'two' }, entry: 'same' })
    await waitFor(() => expect(place()).toBe('/templates?token=t'))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(placeState()).toBe(JSON.stringify({ tab: 'two' }))
    expect(post.mock.calls[1][0]).toMatchObject({ path: '/templates', state: { tab: 'two' }, entry: 'same' })
  })

  it("tells 'new' after a go with entry 'new'", async () => {
    const { post } = stubHost()
    renderAt('/brand?token=t', <Scene />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await act(async () => undefined)
    deliver({ source: 'ecosemantic-host', kind: 'go', path: '/templates', state: null, entry: 'new' })
    await waitFor(() => expect(place()).toBe('/templates?token=t'))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(post.mock.calls[1][0]).toMatchObject({ path: '/templates', state: null, entry: 'new' })
  })

  it('ignores a go with no entry or another word', async () => {
    const { post } = stubHost()
    renderAt('/brand', <Scene />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await act(async () => undefined)
    act(() => {
      deliver({ source: 'ecosemantic-host', kind: 'go', path: '/templates', state: null })
      deliver({ source: 'ecosemantic-host', kind: 'go', path: '/templates', state: null, entry: 'sideways' })
    })
    await act(async () => undefined)
    expect(place()).toBe('/brand')
    expect(post).toHaveBeenCalledTimes(1)
  })

  it("tells 'same' after a replacing move", async () => {
    const { post } = stubHost()
    renderAt('/brand', <Scene to="/templates" replace />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await act(async () => undefined)
    fireEvent.click(screen.getByRole('button', { name: 'leap' }))
    await waitFor(() => expect(place()).toBe('/templates'))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(post.mock.calls[1][0]).toMatchObject({ path: '/templates', state: null, entry: 'same' })
  })

  it('opens the account in the whole window', async () => {
    const selfAssign = vi.fn()
    const topAssign = vi.fn()
    const location = { assign: selfAssign }
    const topWindow = { location: { assign: topAssign } }
    const view = (name: string, parent: unknown, top: unknown) => ({ name, parent, top, location }) as unknown as Window
    leave(view(HOSTED_NAME, {}, topWindow), 'https://bridge.test/engines')
    expect(topAssign).toHaveBeenCalledWith('https://bridge.test/engines')
    expect(selfAssign).not.toHaveBeenCalled()
    leave(view('', {}, topWindow), 'https://bridge.test/security')
    expect(selfAssign).toHaveBeenCalledWith('https://bridge.test/security')
    expect(topAssign).toHaveBeenCalledTimes(1)
    expect(() => leave(view(HOSTED_NAME, {}, null), 'https://bridge.test/security')).toThrow()

    vi.mocked(api.server).mockResolvedValue(SIGNED_IN)
    vi.stubGlobal('name', HOSTED_NAME)
    vi.stubGlobal('parent', { postMessage: vi.fn() })
    const hostedNav = renderAt('/', <NavPane />)
    fireEvent.pointerDown(await screen.findByRole('button', { name: 'Profile: Ana Torres' }), { button: 0 })
    expect(await screen.findByRole('menuitem', { name: 'Your account' })).toHaveAttribute('target', '_top')
    hostedNav.unmount()
    act(() => useUi.setState({ profileMenu: null }))
    leaveSpy.mockClear()
    leaveSpy.mockImplementationOnce(() => undefined)
    const hostedCommand = renderAt('/', <AccountCommand />)
    fireEvent.click(await screen.findByRole('button', { name: 'Open account' }))
    expect(leaveSpy).toHaveBeenCalledTimes(1)
    expect(leaveSpy).toHaveBeenCalledWith(window, `https://bridge.test?back=${encodeURIComponent(`${window.location.origin}/`)}`)
    hostedCommand.unmount()
    vi.unstubAllGlobals()
    act(() => useUi.setState({ profileMenu: null }))

    const plainNav = renderAt('/', <NavPane />)
    fireEvent.pointerDown(await screen.findByRole('button', { name: 'Profile: Ana Torres' }), { button: 0 })
    expect(await screen.findByRole('menuitem', { name: 'Your account' })).not.toHaveAttribute('target')
    plainNav.unmount()
    act(() => useUi.setState({ profileMenu: null }))
    leaveSpy.mockClear()
    leaveSpy.mockImplementationOnce(() => undefined)
    const plainCommand = renderAt('/', <AccountCommand />)
    fireEvent.click(await screen.findByRole('button', { name: 'Open account' }))
    expect(leaveSpy).toHaveBeenCalledTimes(1)
    expect(leaveSpy).toHaveBeenCalledWith(window, `https://bridge.test?back=${encodeURIComponent(`${window.location.origin}/`)}`)
    plainCommand.unmount()
  })

  it('tells the host the theme it shows on load and at each change of it', async () => {
    const { theme } = stubHost()
    renderAt('/systems/s1/general', <App router={false} />)
    await waitFor(() => expect(theme).toHaveBeenCalledTimes(1))
    await act(async () => undefined)
    expect(theme).toHaveBeenCalledTimes(1)
    expect(theme).toHaveBeenCalledWith({ source: 'ecosemantic-page', kind: 'theme', theme: 'light' }, window.location.origin)
    act(() => useUi.getState().setTheme('dark'))
    await waitFor(() => expect(theme).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(theme.mock.calls[1]).toEqual([{ source: 'ecosemantic-page', kind: 'theme', theme: 'dark' }, window.location.origin])
    act(() => useUi.getState().setTheme('system'))
    await waitFor(() => expect(theme).toHaveBeenCalledTimes(3))
    await act(async () => undefined)
    expect(theme.mock.calls[2]).toEqual([{ source: 'ecosemantic-page', kind: 'theme', theme: 'light' }, window.location.origin])
    act(() => setDark(true))
    await waitFor(() => expect(theme).toHaveBeenCalledTimes(4))
    await act(async () => undefined)
    expect(theme.mock.calls[3]).toEqual([{ source: 'ecosemantic-page', kind: 'theme', theme: 'dark' }, window.location.origin])
  })

  it('tells nothing when the choice changes and the theme shown does not', async () => {
    const { theme } = stubHost()
    renderAt('/systems/s1/general', <App router={false} />)
    await waitFor(() => expect(theme).toHaveBeenCalledTimes(1))
    act(() => useUi.getState().setTheme('system'))
    await act(async () => undefined)
    expect(theme).toHaveBeenCalledTimes(1)
  })

  it('tells no theme on a move and no address on a theme change', async () => {
    const { post, theme } = stubHost()
    renderAt('/brand', <Scene to="/templates" />)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(theme).toHaveBeenCalledTimes(1))
    await act(async () => undefined)
    fireEvent.click(screen.getByRole('button', { name: 'leap' }))
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(theme).toHaveBeenCalledTimes(1)
    act(() => useUi.getState().setTheme('dark'))
    await waitFor(() => expect(theme).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(post).toHaveBeenCalledTimes(2)
  })

  it('says nothing without a host', async () => {
    const posted = vi.spyOn(window, 'postMessage')
    const listening = vi.spyOn(window, 'addEventListener')
    try {
      const plain = renderAt('/systems/s1/general', <App router={false} />)
      await waitFor(() => expect(useUi.getState().canvasSystemId).toBe('s1'))
      await act(async () => undefined)
      act(() => useUi.getState().setTheme('dark'))
      await act(async () => undefined)
      expect(posted).not.toHaveBeenCalled()
      expect(listening.mock.calls.filter(([type]) => type === 'message')).toHaveLength(0)
      plain.unmount()
    } finally {
      listening.mockRestore()
      posted.mockRestore()
    }

    const { post } = stubHost()
    const adding = vi.spyOn(window, 'addEventListener')
    const removing = vi.spyOn(window, 'removeEventListener')
    try {
      const framed = renderAt('/systems/s1/general', <App router={false} />)
      await waitFor(() => expect(post).toHaveBeenCalled())
      const added = adding.mock.calls.filter(([type]) => type === 'message').map(([, listener]) => listener)
      expect(added.length).toBeGreaterThan(0)
      framed.unmount()
      const removed = removing.mock.calls.filter(([type]) => type === 'message').map(([, listener]) => listener)
      for (const listener of added) expect(removed).toContain(listener)
    } finally {
      removing.mockRestore()
      adding.mockRestore()
    }
  })
})

