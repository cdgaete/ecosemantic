import type { Method } from '@/api/types'
import { categoryLabel, cutNotice, formatAmount, formatAgo, formatShare, methodById, methodLabel, shortHash } from '@/lib/format'

describe('formatAmount', () => {
  it('rounds by magnitude', () => {
    expect(formatAmount(1234.5)).toBe('1,235')
    expect(formatAmount(1.23456)).toBe('1.23')
    expect(formatAmount(0.012345)).toBe('0.0123')
    expect(formatAmount(0.0005)).toBe('5.00e-4')
    expect(formatAmount(0)).toBe('0')
  })
})

describe('formatShare', () => {
  it('shows one decimal of a percentage', () => {
    expect(formatShare(0.5412)).toBe('54.1 %')
    expect(formatShare(0)).toBe('0.0 %')
  })

  it('names non-zero shares under 0.1 % rather than rounding them to zero', () => {
    expect(formatShare(0.00031)).toBe('< 0.1 %')
    expect(formatShare(-0.00031)).toBe('> -0.1 %')
    expect(formatShare(0.001)).toBe('0.1 %')
  })

  it('draws a dash where there is no share', () => {
    expect(formatShare(null)).toBe('–')
  })
})

describe('cutNotice', () => {
  it('answers null for no cut and for a list that leaves nothing out', () => {
    expect(cutNotice(undefined, 4.553687, 'process', 50)).toBeNull()
    expect(
      cutNotice(
        { cutoff: 0.01, below: 0, below_burdens: 0, below_credits: 0, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 },
        4.553687,
        'process',
        50,
      ),
    ).toBeNull()
  })

  it('names many processes under the cut-off, splitting their net share into burdens and credits', () => {
    expect(
      cutNotice(
        { cutoff: 0.01, below: 1853, below_burdens: 0.970401, below_credits: -0.032699, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 },
        4.553687,
        'process',
        50,
      ),
    ).toBe('1,853 processes under the 1.0 % cut-off are not shown, net 20.6 % of the total: 21.3 % burdens and -0.7 % credits.')
  })

  it('names the one part under the cut-off in the singular', () => {
    expect(
      cutNotice(
        { cutoff: 0.01, below: 1, below_burdens: 0.970401, below_credits: -0.032699, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 },
        4.553687,
        'process',
        50,
      ),
    ).toBe('1 process under the 1.0 % cut-off is not shown, net 20.6 % of the total: 21.3 % burdens and -0.7 % credits.')
  })

  it('names many more parts that reach the cut-off past the list, with the list length', () => {
    expect(
      cutNotice(
        { cutoff: 0, below: 0, below_burdens: 0, below_credits: 0, unlisted: 1814, unlisted_burdens: 0.296, unlisted_credits: -0.001 },
        4.553687,
        'process',
        50,
      ),
    ).toBe('1,814 more processes reach the 0.0 % cut-off past the first 50, net 6.5 % of the total: 6.5 % burdens and > -0.1 % credits.')
  })

  it('names one more flow that reaches the cut-off past the list, stating its credits alone as one share', () => {
    expect(
      cutNotice(
        { cutoff: 0, below: 0, below_burdens: 0, below_credits: 0, unlisted: 1, unlisted_burdens: 0, unlisted_credits: -0.032699 },
        4.553687,
        'flow',
        20,
      ),
    ).toBe('1 more flow reaches the 0.0 % cut-off past the first 20, together -0.7 % of the total.')
  })

  it('says no share of a total of 0 even where credits lie among the left-out parts', () => {
    expect(
      cutNotice(
        { cutoff: 0.01, below: 2, below_burdens: 0.01, below_credits: -0.03, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 },
        0,
        'process',
        50,
      ),
    ).toBe('2 processes under the 1.0 % cut-off are not shown, together no share of a total of 0.')
  })

  it('states one share where a group holds burdens alone', () => {
    expect(
      cutNotice(
        { cutoff: 0.01, below: 1853, below_burdens: 0.970401, below_credits: 0, unlisted: 0, unlisted_burdens: 0, unlisted_credits: 0 },
        4.553687,
        'process',
        50,
      ),
    ).toBe('1,853 processes under the 1.0 % cut-off are not shown, together 21.3 % of the total.')
  })
})

describe('shortHash', () => {
  it('keeps the ends', () => {
    expect(shortHash('5b1c9e00000000000000000000000000000000000000000000000000000e2a1')).toBe('5b1c9e…e2a1')
    expect(shortHash(null)).toBe('')
  })
})

describe('categoryLabel', () => {
  const method: Method = { id: 'm_1', tuple: ['x', 'IPCC 2021', 'climate change: total', 'GWP20'], spec: 'x > IPCC 2021 > climate change: total > GWP20', unit: 'kg CO2-Eq', impact_method: 'IPCC 2021', impact_category: 'climate change: total', indicator: 'GWP20', direction: null, caveat: null }

  it('names the indicator beside the category, which alone is shared by several indicators', () => {
    expect(categoryLabel(method)).toBe('climate change: total · GWP20')
  })

  it('names a method whose indicator is its category once', () => {
    expect(categoryLabel({ ...method, indicator: 'climate change: total' })).toBe('climate change: total')
  })
})

describe('methodLabel', () => {
  const method: Method = { id: 'm_1', tuple: ['x', 'IPCC 2021', 'climate change: total', 'GWP20'], spec: 'x > IPCC 2021 > climate change: total > GWP20', unit: 'kg CO2-Eq', impact_method: 'IPCC 2021', impact_category: 'climate change: total', indicator: 'GWP20', direction: null, caveat: null }

  it('names the family above the category and the indicator', () => {
    expect(methodLabel(method)).toBe('IPCC 2021 › climate change: total · GWP20')
  })

  it('names a method whose indicator is its category once', () => {
    expect(methodLabel({ ...method, indicator: 'climate change: total' })).toBe('IPCC 2021 › climate change: total')
  })
})

describe('methodById', () => {
  const method: Method = { id: 'm_1', tuple: ['x', 'IPCC 2021', 'climate change: total', 'GWP20'], spec: 'x > IPCC 2021 > climate change: total > GWP20', unit: 'kg CO2-Eq', impact_method: 'IPCC 2021', impact_category: 'climate change: total', indicator: 'GWP20', direction: null, caveat: null }
  const other: Method = { ...method, id: 'm_2', indicator: 'GWP100' }

  it('answers the method an id names', () => {
    expect(methodById([method, other], 'm_2')).toBe(other)
  })

  it('throws for an id the answer does not list, naming it', () => {
    expect(() => methodById([method, other], 'm_3')).toThrow('m_3')
  })
})

describe('formatAgo', () => {
  const now = new Date('2026-09-20T12:00:00Z')

  it('says how long ago an instant was, in the largest whole unit', () => {
    expect(formatAgo('2026-09-20T11:59:40.899532Z', now)).toBe('just now')
    expect(formatAgo('2026-09-20T11:55:00Z', now)).toBe('5 min ago')
    expect(formatAgo('2026-09-20T09:00:00Z', now)).toBe('3 h ago')
    expect(formatAgo('2026-09-14T02:53:31.899532Z', now)).toBe('6 days ago')
    expect(formatAgo('2026-09-19T11:00:00Z', now)).toBe('1 day ago')
  })

  it('names the day once an instant is a month old', () => {
    expect(formatAgo('2026-07-01T08:00:00Z', now)).toBe('2026-07-01')
  })
})
