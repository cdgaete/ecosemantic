import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { renderAt } from './render'
import { RequestDialog } from '@/requests/RequestDialog'
import { RequestForm } from '@/requests/RequestForm'
import { useRequestDialog } from '@/requests/useRequestDialog'
import { useUi } from '@/store/ui'
import { Profile } from '@/window/Profile'
import type { ProductSystem, ServerInfo } from '@/api/types'
import { api, ApiError } from '@/api/client'
import databases from './fixtures/databases.json'
import server from './fixtures/server.json'
import system from './fixtures/system.json'
import systems from './fixtures/systems.json'
import { layoutAnswer } from './placements'
import { unhandledDuring } from './unhandled'

const posted = vi.fn(async (_id: string, draft: unknown) => ({ ...(draft as object), id: 'r1', seq: 1, open: true }))
vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      postRequest: (id: string, draft: unknown) => posted(id, draft),
      system: vi.fn(async () => system),
      server: vi.fn(async () => server),
      systems: vi.fn(async () => systems),
      databases: vi.fn(async () => databases),
      layout: vi.fn(async () => layoutAnswer({ stages: [], shared_suppliers: [] })),
    },
  }
})

const LOCAL = server as unknown as ServerInfo
const SIGNED_IN = { ...server, person: { id: 'ana', name: 'Ana Torres' }, account: 'https://bridge.test' } as unknown as ServerInfo

const doc = system.value as ProductSystem
const frame = doc.processes.find((p) => p.code === 'frame')!
const FRAME_EXCHANGE = doc.processes.find((p) => p.code === 'widget')!.exchanges.find((e) => e.name === 'frame')!

describe('request form', () => {
  beforeEach(() => {
    useUi.setState({ profileMenu: null, navOpen: false, person: null })
    vi.mocked(api.server).mockResolvedValue(LOCAL)
  })

  it('asks no name, holds the post until the profile has one, and names Profile', async () => {
    posted.mockClear()
    const onDone = vi.fn()
    renderAt(
      '/',
      <>
        <Profile placement="dock" />
        <RequestForm systemId="s1" atHash="h1" system={doc} entity="process" entityId="frame" onDone={onDone} />
      </>,
    )
    expect(screen.queryByLabelText('Your name')).toBeNull()
    expect(await screen.findByText(/Add your name in/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Post request' })).toBeDisabled()
    expect(screen.getByLabelText('Kind')).toHaveValue('edit')
    expect(screen.getByTitle('frame')).toHaveTextContent(frame.name)
    fireEvent.click(screen.getByText('Profile'))
    expect(onDone).toHaveBeenCalled()
    expect(useUi.getState().profileMenu).toBe('dock')
    expect(useUi.getState().navOpen).toBe(false)
    const field = await screen.findByLabelText('Your name on this browser')
    fireEvent.change(field, { target: { value: 'Carlos' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(screen.getByRole('button', { name: 'Post request' })).toBeEnabled()
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'use the organic yarn' } })
    fireEvent.click(screen.getByText('Post request'))
    await waitFor(() => expect(posted).toHaveBeenCalled())
    expect(posted.mock.calls[0][1]).toEqual({ actor: 'Carlos', kind: 'edit', at_hash: 'h1', message: 'use the organic yarn', entity: 'process', entity_id: 'frame' })
  })

  it('writes as the person the server is signed in as, sending no actor', async () => {
    posted.mockClear()
    useUi.setState({ person: 'Carlos' })
    vi.mocked(api.server).mockResolvedValue(SIGNED_IN)
    renderAt(
      '/',
      <>
        <Profile />
        <RequestForm systemId="s1" atHash="h1" system={doc} entity="process" entityId="frame" onDone={() => {}} />
      </>,
    )
    await screen.findByRole('button', { name: 'Profile: Ana Torres' })
    expect(screen.queryByLabelText('Your name')).toBeNull()
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'use the organic yarn' } })
    fireEvent.click(screen.getByText('Post request'))
    await waitFor(() => expect(posted).toHaveBeenCalled())
    expect(posted.mock.calls[0][1]).not.toHaveProperty('actor')
  })

  it('shows a refused request under its button, stays open and leaves no rejection unhandled', async () => {
    const refusal = 'the product system moved past h1; read it again'
    posted.mockRejectedValueOnce(new ApiError(409, { error: 'conflict', message: refusal, details: {} }))
    useUi.setState({ person: 'Carlos' })
    const onDone = vi.fn()
    const unhandled = await unhandledDuring(async () => {
      renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} entity="process" entityId="frame" onDone={onDone} />)
      fireEvent.change(await screen.findByLabelText('Message'), { target: { value: 'use the organic yarn' } })
      fireEvent.click(screen.getByText('Post request'))
      expect(await screen.findByText(refusal)).toBeInTheDocument()
    })
    expect(unhandled).toEqual([])
    expect(onDone).not.toHaveBeenCalled()
  })

  it('holds nothing back while the server has not said who writes', () => {
    vi.mocked(api.server).mockImplementation(() => new Promise(() => undefined))
    renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} entity="process" entityId="frame" onDone={() => {}} />)
    expect(screen.queryByText(/Add your name in/)).toBeNull()
    expect(screen.getByRole('button', { name: 'Post request' })).toBeEnabled()
  })

  it('offers approve and return without an entity', () => {
    useUi.setState({ person: 'Carlos' })
    renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} onDone={() => {}} />)
    expect(screen.queryByLabelText('Your name')).toBeNull()
    expect(screen.getByLabelText('Kind')).toHaveValue('return')
  })

  it('sends the entity on a return even when no entity id is given', async () => {
    posted.mockClear()
    useUi.setState({ person: 'Carlos' })
    renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} entity="parameter" onDone={() => {}} />)
    expect(screen.getByLabelText('Kind')).toHaveValue('return')
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'the transport distance looks high' } })
    fireEvent.click(screen.getByText('Post request'))
    await waitFor(() => expect(posted).toHaveBeenCalled())
    expect(posted.mock.calls[0][1]).toEqual({ actor: 'Carlos', kind: 'return', at_hash: 'h1', message: 'the transport distance looks high', entity: 'parameter' })
  })

  it('sends entity and entity_id on a return and an approval when both are named', async () => {
    posted.mockClear()
    useUi.setState({ person: 'Carlos' })
    renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} entity="parameter" entityId="Dependent parameters" onDone={() => {}} />)
    fireEvent.change(screen.getByLabelText('Kind'), { target: { value: 'return' } })
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'check formula' } })
    fireEvent.click(screen.getByText('Post request'))
    await waitFor(() => expect(posted).toHaveBeenCalled())
    expect(posted.mock.calls[0][1]).toEqual({
      actor: 'Carlos',
      kind: 'return',
      at_hash: 'h1',
      message: 'check formula',
      entity: 'parameter',
      entity_id: 'Dependent parameters',
    })
  })

  it('names each kind by what it does, and says what the chosen one does', () => {
    useUi.setState({ person: 'Carlos' })
    renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} onDone={() => {}} />)
    const select = screen.getByLabelText('Kind')
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['Return with an objection', 'Approve'])
    expect(screen.getByText('The agent is asked to answer it, and it stays open until it is resolved.')).toBeInTheDocument()
    fireEvent.change(select, { target: { value: 'approve' } })
    expect(screen.getByText('Recorded beside the model: never counted, never open.')).toBeInTheDocument()
    expect(
      screen.getByText("An open return or change is counted in the answer to the agent's next write and when it reads the product system."),
    ).toBeInTheDocument()
  })

  it('offers a change to the entity it was opened from, and says the change stays open', () => {
    useUi.setState({ person: 'Carlos' })
    renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} entity="process" entityId="frame" onDone={() => {}} />)
    const select = screen.getByLabelText('Kind')
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Ask for a change to process',
      'Return with an objection',
      'Approve',
    ])
    expect(screen.getByText('It stays open until it is resolved.')).toBeInTheDocument()
  })

  it('a request on the product system names it in words', () => {
    useUi.setState({ person: 'Carlos' })
    renderAt('/', <RequestForm systemId="s1" atHash="h1" system={doc} entity="product_system" entityId={doc.id} onDone={() => {}} />)
    expect(within(screen.getByLabelText('Kind')).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Ask for a change to product system',
      'Return with an objection',
      'Approve',
    ])
  })

  it('the dialog names its entity', async () => {
    useUi.setState({ person: 'Carlos' })
    useRequestDialog.setState({ target: { systemId: doc.id, entity: 'process', entityId: 'frame' } })
    renderAt('/', <RequestDialog />)
    expect(await screen.findByTitle('frame')).toHaveTextContent(frame.name)
    act(() => useRequestDialog.setState({ target: { systemId: doc.id, entity: 'exchange', entityId: FRAME_EXCHANGE.id } }))
    const flow = await screen.findByTitle(FRAME_EXCHANGE.id)
    expect(flow).toHaveTextContent(`${FRAME_EXCHANGE.name} on ${doc.processes.find((p) => p.code === 'widget')!.name}`)
    useRequestDialog.setState({ target: null })
  })
})
