import { pageTitle } from '@/window/pageTitle'

describe('pageTitle', () => {
  it.each([
    ['/', 'Product systems'],
    ['/databases', 'Databases'],
    ['/databases/ecoinvent-3.12-cutoff/datasets', 'ecoinvent-3.12-cutoff'],
    ['/databases/a%20b/flows', 'a b'],
    ['/reports', 'Reports'],
    ['/brand', 'Brand'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0/history', 'Report history'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0/versions/2', 'Report version'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0/edit', 'Edit report'],
    ['/reports/918e4536-0bb3-42ad-85c1-acc6afdf8ac0', 'Report'],
    ['/nowhere', 'Not found'],
  ])('titles %s as %s', (pathname, title) => {
    expect(pageTitle(pathname)).toBe(title)
  })
})
