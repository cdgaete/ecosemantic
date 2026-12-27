import { render } from '@testing-library/react'
import { breakable } from '@/lib/breakable'

it('offers a break after each underscore and none inside a word', () => {
  const { container } = render(<span>{breakable('elec_smelt_per_kg_anode')}</span>)
  expect(container.querySelectorAll('wbr')).toHaveLength(4)
  expect(container.textContent).toBe('elec_smelt_per_kg_anode')
})

it('breaks a formula with no spaces around its operators', () => {
  const { container } = render(<span>{breakable('a*b/(c+d)')}</span>)
  const breaks = [...container.querySelectorAll('wbr')]
  expect(breaks.map((wbr) => wbr.previousSibling?.textContent?.slice(-1))).toEqual(['*', '/', '(', '+', ')'])
})
