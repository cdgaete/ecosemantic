import { fireEvent, screen, waitFor } from '@testing-library/react'
import { Screens } from '@/App'
import { ApiError, api } from '@/api/client'
import type { CloudCopy, PendingCopy, WaitingCopy } from '@/api/types'
import { shortHash } from '@/lib/format'
import { paths } from '@/lib/paths'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      pendingCopy: vi.fn(),
      confirmCopy: vi.fn(),
      cancelCopy: vi.fn(),
    },
  }
})

const HASH = 'a15e917754d84a373d3576e6cd5da2c1559930e73f87bdaf236049959c1d47a8'
const LANDED = 'ab4a4851ae4bc8a41d356d0da3b12a8727e59dcd7f46776f7016caa670b616d9'
const PENDING: PendingCopy = {
  id: 'b3d9d1f2a4c54e0f9b8a7c6d5e4f3a2b',
  product_system_id: '9636d8de-03e7-51d5-9f1a-02ca5de97e82',
  system_name: 'Cátodo de cobre',
  organisation: 'kimel-tech',
  organisation_name: 'Kimel Tech SpA',
  hash: HASH,
  created: '2026-12-08T10:00:00Z',
}
const HERE: WaitingCopy = { ...PENDING, reach: 'here', confirms: true, why: null, steps: null }
const BRIDGED: WaitingCopy = { ...HERE, reach: 'bridge' }
const WHY =
  'This page reaches EcoSemantic across the network, which does not say who is at it. A copy is confirmed on the computer where EcoSemantic runs, or on your page through the bridge, which you sign in to.'
const STEPS = `On the computer where EcoSemantic runs, open http://127.0.0.1:12266/copies/${PENDING.id} in a browser.`
const NETWORK: WaitingCopy = { ...PENDING, reach: 'network', confirms: false, why: WHY, steps: STEPS }
const SENT: CloudCopy = { id: '2f5f8f36-8a34-4c8f-9a2f-9b5f0a5c8d11', hash: LANDED }
const AT = paths.copy(PENDING.id)

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.pendingCopy).mockResolvedValue(HERE)
})

it('declares its address once', () => {
  expect(paths.copy(PENDING.id)).toBe('/copies/b3d9d1f2a4c54e0f9b8a7c6d5e4f3a2b')
})

it('shows the copy that waits, the organisation it goes to and the state it will send', async () => {
  renderAt(AT, <Screens />)
  expect(await screen.findByText(`Send a copy to EcoSemantic Cloud – ${PENDING.system_name}`)).toBeInTheDocument()
  expect(screen.getByText(`${PENDING.organisation_name} · ${PENDING.organisation}`)).toBeInTheDocument()
  expect(screen.getByText(shortHash(PENDING.hash))).toHaveAttribute('title', PENDING.hash)
  expect(screen.getByTitle(PENDING.created)).toHaveAttribute('datetime', PENDING.created)
  expect(screen.getByText(/reaches EcoSemantic Cloud only when you send it/)).toBeInTheDocument()
  expect(api.pendingCopy).toHaveBeenCalledWith(PENDING.id)
})

it('keeps a link that carries the page\'s token working', async () => {
  renderAt(`${AT}?token=secret`, <Screens />)
  expect((await screen.findAllByText(PENDING.system_name, { exact: false })).length).toBeGreaterThan(0)
  expect(api.pendingCopy).toHaveBeenCalledWith(PENDING.id)
})

it('sends the copy and answers the state the cloud landed at', async () => {
  vi.mocked(api.confirmCopy).mockResolvedValue(SENT)
  renderAt(AT, <Screens />)
  fireEvent.click(await screen.findByRole('button', { name: 'Send the copy' }))
  await waitFor(() => expect(api.confirmCopy).toHaveBeenCalledWith(PENDING.id))
  const landed = await screen.findByRole('status')
  expect(landed).toHaveTextContent(`Sent. EcoSemantic Cloud holds the copy at ${shortHash(SENT.hash)}.`)
  expect(screen.queryByRole('button', { name: 'Send the copy' })).toBeNull()
  expect(api.cancelCopy).not.toHaveBeenCalled()
})

it('cancels the copy and says nothing was sent', async () => {
  vi.mocked(api.cancelCopy).mockResolvedValue(PENDING)
  renderAt(AT, <Screens />)
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel the copy' }))
  await waitFor(() => expect(api.cancelCopy).toHaveBeenCalledWith(PENDING.id))
  expect(await screen.findByRole('status')).toHaveTextContent('Cancelled. The copy is forgotten and nothing was sent.')
  expect(screen.queryByRole('button', { name: 'Cancel the copy' })).toBeNull()
  expect(api.confirmCopy).not.toHaveBeenCalled()
})

it('holds the buttons while a request runs', async () => {
  vi.mocked(api.confirmCopy).mockImplementation(() => new Promise<never>(() => undefined))
  renderAt(AT, <Screens />)
  fireEvent.click(await screen.findByRole('button', { name: 'Send the copy' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Send the copy' })).toBeDisabled())
  expect(screen.getByRole('button', { name: 'Cancel the copy' })).toBeDisabled()
})

it('shows a refusal in its own words and leaves the buttons usable', async () => {
  const refused = "the organisation 'kimel-tech' holds this product system at another state"
  vi.mocked(api.confirmCopy).mockRejectedValue(new ApiError(409, { error: 'conflict', message: refused, details: {} }))
  renderAt(AT, <Screens />)
  fireEvent.click(await screen.findByRole('button', { name: 'Send the copy' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(refused)
  expect(screen.getByRole('button', { name: 'Send the copy' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Cancel the copy' })).toBeEnabled()
})

it('sends the copy from the person\'s page through the bridge, naming the computer it waits on', async () => {
  vi.mocked(api.pendingCopy).mockResolvedValue(BRIDGED)
  vi.mocked(api.confirmCopy).mockResolvedValue(SENT)
  renderAt(AT, <Screens />)
  expect(await screen.findByText(/waits on the computer where EcoSemantic runs/)).toBeInTheDocument()
  expect(screen.queryByText(/this computer/)).toBeNull()
  expect(screen.getByRole('button', { name: 'Cancel the copy' })).toBeEnabled()
  fireEvent.click(screen.getByRole('button', { name: 'Send the copy' }))
  expect(await screen.findByRole('status')).toHaveTextContent(`Sent. EcoSemantic Cloud holds the copy at ${shortHash(SENT.hash)}.`)
})

it('says where the copy is confirmed, and offers no button, across the network', async () => {
  vi.mocked(api.pendingCopy).mockResolvedValue(NETWORK)
  renderAt(AT, <Screens />)
  expect(await screen.findByText(WHY)).toBeInTheDocument()
  expect(screen.getByText(STEPS)).toBeInTheDocument()
  expect(screen.getByText(`${PENDING.organisation_name} · ${PENDING.organisation}`)).toBeInTheDocument()
  expect(screen.getByText(/waits on the computer where EcoSemantic runs/)).toBeInTheDocument()
  expect(screen.queryByText(/this computer/)).toBeNull()
  expect(screen.queryByRole('button', { name: 'Send the copy' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Cancel the copy' })).toBeNull()
})

it('shows the server\'s message and no buttons for a copy it does not know', async () => {
  const absent = "no copy is waiting under 'b3d9d1f2a4c54e0f9b8a7c6d5e4f3a2b' on this engine"
  vi.mocked(api.pendingCopy).mockRejectedValue(new ApiError(404, { error: 'not_found', message: absent, details: {} }))
  renderAt(AT, <Screens />)
  expect(await screen.findByRole('alert')).toHaveTextContent(absent)
  expect(screen.queryByRole('button', { name: 'Send the copy' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Cancel the copy' })).toBeNull()
})
