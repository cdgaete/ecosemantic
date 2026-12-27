import { pageTitle } from '@/window/pageTitle'

describe('pageTitle', () => {
  it.each([
    ['/', 'Product systems'],
    ['/databases', 'Databases'],
    ['/databases/ecoinvent-3.12-cutoff/datasets', 'ecoinvent-3.12-cutoff'],
    ['/databases/a%20b/flows', 'a b'],
    ['/reports', 'Reports'],
    ['/brand', 'Brand'],
    ['/templates', 'Report templates'],
    ['/copies/b3d9d1f2a4c54e0f9b8a7c6d5e4f3a2b', 'Copy to EcoSemantic Cloud'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0/history', 'Report history'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0/versions/2', 'Report version'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0/edit', 'Edit report'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0', 'Report'],
    ['/nowhere', 'Not found'],
  ])('titles %s as %s', (pathname, title) => {
    expect(pageTitle(pathname)).toBe(title)
  })

  it('titles a template by its name and reads a placeholder until one is named', () => {
    expect(pageTitle('/templates/918e4536-0bb3-42ad-85c1-acc6afdf8ac0', 'Firm report')).toBe('Firm report')
    expect(pageTitle('/templates/918e4536-0bb3-42ad-85c1-acc6afdf8ac0')).toBe('Report template')
  })
})
