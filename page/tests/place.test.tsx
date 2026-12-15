import { screen } from '@testing-library/react'
import { api } from '@/api/client'
import type { ServerInfo } from '@/api/types'
import { PlaceLabel, UpdateNotice } from '@/window/NameIsland'
import server from './fixtures/server.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return { ...original, api: { ...original.api, server: vi.fn(async () => server) } }
})

function details(change: Partial<ServerInfo>): ServerInfo {
  return { ...server, ...change } as unknown as ServerInfo
}

describe('the place the page shows', () => {
  it('names this computer, and says the models are stored on it', async () => {
    vi.mocked(api.server).mockResolvedValue(details({ place: 'This computer' }))
    renderAt('/', <PlaceLabel />)
    const label = await screen.findByText('This computer')
    expect(label).toHaveAttribute('title', 'Models are stored on this computer')
  })

  it('names the person\'s computer through the bridge, and says the models are stored there', async () => {
    vi.mocked(api.server).mockResolvedValue(details({ place: 'Your computer, through the bridge' }))
    renderAt('/', <PlaceLabel />)
    const label = await screen.findByText('Your computer, through the bridge')
    expect(label).toHaveAttribute('title', 'Models are stored on your computer')
  })

  it('names this engine on the network, titled as the label says', async () => {
    vi.mocked(api.server).mockResolvedValue(details({ place: 'This engine, on your network' }))
    renderAt('/', <PlaceLabel />)
    const label = await screen.findByText('This engine, on your network')
    expect(label).toHaveAttribute('title', 'This engine, on your network')
  })
})

describe('the update the page shows', () => {
  it('names the newer release and the version this engine runs', async () => {
    vi.mocked(api.server).mockResolvedValue(details({ update: '9.9.9', version: '0.3.1' }))
    renderAt('/', <UpdateNotice />)
    expect(
      await screen.findByText('Update available: 9.9.9 · this engine runs 0.3.1'),
    ).toBeInTheDocument()
  })

  it('draws no line when no release is newer', async () => {
    vi.mocked(api.server).mockResolvedValue(
      details({ place: 'This computer', update: null, version: '0.3.1' }),
    )
    renderAt(
      '/',
      <>
        <PlaceLabel />
        <UpdateNotice />
      </>,
    )
    await screen.findByText('This computer')
    expect(screen.queryByText(/^Update available/)).toBeNull()
  })
})
