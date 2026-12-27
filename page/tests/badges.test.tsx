import { screen, waitFor } from '@testing-library/react'
import { renderAt } from './render'
import { api, ApiError } from '@/api/client'
import type { SystemRow } from '@/api/types'
import { ValidationBadge, ValidationMark } from '@/window/Badges'
import { validationState } from '@/window/validation'
import home from './fixtures/home.json'
import validationErrors from './fixtures/validation_errors.json'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return { ...original, api: { ...original.api, validation: vi.fn(async () => validationErrors) } }
})

describe('validation badge', () => {
  it('counts the issue of a system that names no reference process', async () => {
    renderAt('/', <ValidationBadge id="unfinished" />)
    await waitFor(() => expect(screen.getByRole('link', { name: '⚠ 1 issue' })).toBeInTheDocument())
  })

  it('says a system is not validated when validation fails, with the reason as its title', async () => {
    vi.mocked(api.validation).mockRejectedValueOnce(new ApiError(404, { error: 'not_found', message: 'no product_system gone', details: {} }))
    renderAt('/', <ValidationBadge id="gone" />)
    const badge = await screen.findByRole('link', { name: '⚠ Not validated' })
    expect(badge).toHaveAttribute('title', 'no product_system gone')
  })
})

describe('validation mark', () => {
  it('marks a system valid when its report names no issue', () => {
    renderAt('/', <ValidationMark id="cup" issues={0} error={null} />)
    expect(screen.getByRole('link', { name: '✓ Valid' })).toHaveAttribute('href', expect.stringContaining('/systems/cup'))
  })

  it('counts the issues a report names', () => {
    renderAt('/', <ValidationMark id="cup" issues={3} error={null} />)
    expect(screen.getByRole('link', { name: '⚠ 3 issues' })).toBeInTheDocument()
  })

  it('says a system is not validated when its row carries the failure, titled with its message', () => {
    renderAt('/', <ValidationMark id="cup" issues={null} error="no database nowhere" />)
    expect(screen.getByRole('link', { name: '⚠ Not validated' })).toHaveAttribute('title', 'no database nowhere')
  })

  it('shows nothing while the report is not read', () => {
    const { container } = renderAt('/', <ValidationMark id="cup" issues={null} error={null} />)
    expect(container.querySelector('a')).toBeNull()
  })
})

describe('validation state', () => {
  it('names the validation state of each row', () => {
    const base = (home.value as SystemRow[])[0]
    const valid: SystemRow = { ...base, validation: { ...base.validation!, errors: [] }, unvalidated: null }
    const issues: SystemRow = { ...base, validation: base.validation, unvalidated: null }
    const failed: SystemRow = {
      ...base,
      validation: null,
      unvalidated: { error: 'not_found', message: 'no database nowhere', details: {} },
    }
    const neither: SystemRow = { ...base, validation: null, unvalidated: null }
    expect(validationState(valid)).toBe('valid')
    expect(validationState(issues)).toBe('issues')
    expect(validationState(failed)).toBe('unvalidated')
    expect(validationState(neither)).toBe('unvalidated')
  })
})
