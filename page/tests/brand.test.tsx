import { fireEvent, screen, waitFor } from '@testing-library/react'
import { ApiError, api } from '@/api/client'
import type { Brand } from '@/api/types'
import { BrandPage } from '@/editors/brand/BrandPage'
import { paths } from '@/lib/paths'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: {
      ...original.api,
      brand: vi.fn(),
      setBrand: vi.fn(),
      brandLogoUrl: vi.fn((sha256: string) => '/api/brand/logo?v=' + sha256),
      uploadBrandLogo: vi.fn(),
      deleteBrandLogo: vi.fn(),
    },
  }
})

const HELD: Brand = { name: 'Kimel Tech SpA', primary: '#112233', accent: '#445566', logo: null }
const LOGO = { kind: 'png' as const, sha256: 'a1b2c3' }
const REFUSED = "a logo of b'not an im' is neither a PNG nor a JPEG"

function aFile(name = 'logo.png'): File {
  return new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], name, { type: 'image/png' })
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.brand).mockResolvedValue(HELD)
})

it('declares its address once', () => {
  expect(paths.brand()).toBe('/brand')
})

it('posts the organisation name and its two colours', async () => {
  renderAt('/brand', <BrandPage />)
  const name = await screen.findByLabelText('Organisation name')
  expect(name).toHaveValue(HELD.name)
  fireEvent.change(name, { target: { value: 'Kimel Tech SpA, Chile' } })
  fireEvent.change(screen.getByLabelText('Primary colour'), { target: { value: '#0a0b0c' } })
  fireEvent.change(screen.getByLabelText('Accent colour'), { target: { value: '#0d0e0f' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(api.setBrand).toHaveBeenCalledWith({ name: 'Kimel Tech SpA, Chile', primary: '#0a0b0c', accent: '#0d0e0f' }),
  )
})

it('uploads a logo as the person\u2019s own file', async () => {
  vi.mocked(api.uploadBrandLogo).mockResolvedValue({ ...HELD, logo: LOGO })
  vi.mocked(api.brand).mockResolvedValueOnce(HELD).mockResolvedValue({ ...HELD, logo: LOGO })
  renderAt('/brand', <BrandPage />)
  const file = aFile()
  fireEvent.change(await screen.findByLabelText('Upload a logo'), { target: { files: [file] } })
  await waitFor(() => expect(api.uploadBrandLogo).toHaveBeenCalledWith(file))
  expect(await screen.findByRole('img', { name: 'Logo' })).toHaveAttribute('src', '/api/brand/logo?v=a1b2c3')
})

it('shows why an uploaded file is refused', async () => {
  vi.mocked(api.uploadBrandLogo).mockRejectedValue(new ApiError(400, { error: 'invalid', message: REFUSED, details: {} }))
  renderAt('/brand', <BrandPage />)
  fireEvent.change(await screen.findByLabelText('Upload a logo'), { target: { files: [aFile()] } })
  expect(await screen.findByRole('alert')).toHaveTextContent(REFUSED)
})

it('shows the logo it holds and removes it', async () => {
  vi.mocked(api.brand).mockResolvedValue({ ...HELD, logo: LOGO })
  vi.mocked(api.deleteBrandLogo).mockResolvedValue(HELD)
  renderAt('/brand', <BrandPage />)
  expect(await screen.findByRole('img', { name: 'Logo' })).toHaveAttribute('src', '/api/brand/logo?v=a1b2c3')
  fireEvent.click(screen.getByRole('button', { name: 'Remove the logo' }))
  await waitFor(() => expect(api.deleteBrandLogo).toHaveBeenCalledTimes(1))
})
