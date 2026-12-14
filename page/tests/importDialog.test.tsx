import { fireEvent, screen, waitFor } from '@testing-library/react'
import { renderAt } from './render'
import { ApiError, api } from '@/api/client'
import type { LogEntry } from '@/api/types'
import { useUi } from '@/store/ui'
import { ImportDialog } from '@/window/ImportDialog'
import { Profile } from '@/window/Profile'
import type { ServerInfo } from '@/api/types'
import log from './fixtures/log.json'
import server from './fixtures/server.json'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return { ...original, api: { ...original.api, returnTables: vi.fn(), returnPackage: vi.fn(), server: vi.fn(async () => server) } }
})

const LOCAL = server as unknown as ServerInfo
const SIGNED_IN = { ...server, person: { id: 'ana', name: 'Ana Torres' }, account: 'https://bridge.test' } as unknown as ServerInfo

const zip = new File(['zip'], 'tables.zip', { type: 'application/zip' })
const entry = log.value[0] as LogEntry

function choose(): void {
  fireEvent.change(screen.getByLabelText('File'), { target: { files: [zip] } })
  fireEvent.click(screen.getByRole('button', { name: 'Import' }))
}

describe('import dialog', () => {
  beforeEach(() => {
    useUi.setState({ person: 'Carlos', profileMenu: null, navOpen: false })
    vi.mocked(api.server).mockResolvedValue(LOCAL)
  })

  it('posts the tables under the person and says which entry they became', async () => {
    vi.mocked(api.returnTables).mockResolvedValue(entry)
    renderAt('/', <ImportDialog systemId="s1" format="tables" onClose={() => undefined} />)
    expect(screen.getByText('Import tables')).toBeInTheDocument()
    choose()
    await waitFor(() => expect(screen.getByText(`Imported as entry #${entry.seq}`)).toBeInTheDocument())
    expect(api.returnTables).toHaveBeenCalledWith('s1', zip, 'Carlos')
  })

  it('posts an openLCA package through the return', async () => {
    vi.mocked(api.returnPackage).mockResolvedValue(entry)
    renderAt('/', <ImportDialog systemId="s1" format="openlca" onClose={() => undefined} />)
    expect(screen.getByText('Import an openLCA package')).toBeInTheDocument()
    choose()
    await waitFor(() => expect(api.returnPackage).toHaveBeenCalledWith('s1', zip, 'Carlos', ''))
  })

  it('posts an openLCA package with the entry the person says it was exported at', async () => {
    vi.mocked(api.returnPackage).mockResolvedValue(entry)
    renderAt('/', <ImportDialog systemId="s1" format="openlca" onClose={() => undefined} />)
    fireEvent.change(screen.getByLabelText("Number of the system's last entry (optional)"), { target: { value: '12' } })
    choose()
    await waitFor(() => expect(api.returnPackage).toHaveBeenCalledWith('s1', zip, 'Carlos', '12'))
  })

  it('says a return that changes nothing wrote nothing', async () => {
    vi.mocked(api.returnTables).mockResolvedValue({ message: 'The returned folder changes nothing; no entry was written.' })
    renderAt('/', <ImportDialog systemId="s1" format="tables" onClose={() => undefined} />)
    choose()
    await waitFor(() => expect(screen.getByText('The returned folder changes nothing; no entry was written.')).toBeInTheDocument())
    expect(screen.queryByText(/Imported as entry/)).toBeNull()
  })

  it('asks for the exported entry on an openLCA package alone', () => {
    renderAt('/', <ImportDialog systemId="s1" format="tables" onClose={() => undefined} />)
    expect(screen.queryByLabelText("Number of the system's last entry (optional)")).toBeNull()
  })

  it('labels the entry it asks for by the number it takes', () => {
    renderAt('/', <ImportDialog systemId="s1" format="openlca" onClose={() => undefined} />)
    expect(screen.getByLabelText("Number of the system's last entry (optional)")).toBeInTheDocument()
  })

  it('draws a refusal cell by cell', async () => {
    const refusals = [{ file: 'inputs/input_parameters.csv', row: 3, column: 'value', found: 'abc', reason: 'not a number' }]
    vi.mocked(api.returnTables).mockRejectedValue(new ApiError(400, { error: 'invalid', message: '1 cell cannot be read', details: { refusals } }))
    renderAt('/', <ImportDialog systemId="s1" format="tables" onClose={() => undefined} />)
    choose()
    await waitFor(() => expect(screen.getByText('1 cell cannot be read')).toBeInTheDocument())
    expect(screen.getByText('inputs/input_parameters.csv')).toBeInTheDocument()
    expect(screen.getByText('not a number')).toBeInTheDocument()
  })

  it('asks no name, holds the import until the profile has one, and names Profile', async () => {
    useUi.setState({ person: null })
    const onClose = vi.fn()
    renderAt('/', <ImportDialog systemId="s1" format="tables" onClose={onClose} />)
    fireEvent.change(screen.getByLabelText('File'), { target: { files: [zip] } })
    expect(await screen.findByText(/Add your name in/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Your name')).toBeNull()
    expect(screen.getByRole('button', { name: 'Import' })).toBeDisabled()
    fireEvent.click(screen.getByText('Profile'))
    expect(onClose).toHaveBeenCalled()
    expect(useUi.getState().profileMenu).toBe('dock')
    expect(useUi.getState().navOpen).toBe(false)
  })

  it('sends no actor where the server writes as the person', async () => {
    vi.mocked(api.server).mockResolvedValue(SIGNED_IN)
    vi.mocked(api.returnTables).mockResolvedValue(entry)
    renderAt(
      '/',
      <>
        <Profile />
        <ImportDialog systemId="s1" format="tables" onClose={() => undefined} />
      </>,
    )
    await screen.findByRole('button', { name: 'Profile: Ana Torres', hidden: true })
    choose()
    await waitFor(() => expect(api.returnTables).toHaveBeenCalledWith('s1', zip, null))
  })
})
