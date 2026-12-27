import { hosted, leaveEntries } from '@/lib/hosted'

it.each([
  ['ecosemantic-hosted', true, true],
  ['ecosemantic-hosted', false, false],
  ['', true, false],
])('named %s, framed %s, is hosted: %s', (name, framed, expected) => {
  const view = { name } as { name: string; parent: Window }
  view.parent = (framed ? {} : view) as Window
  expect(hosted(view)).toBe(expected)
})

it('after leaveEntries, pushState leaves history.length as it was and moves the address and the state', () => {
  window.history.replaceState(null, '', '/')
  const before = window.history.length
  leaveEntries(window)
  window.history.pushState({ moved: true }, '', '/moved')
  expect(window.history.length).toBe(before)
  expect(window.location.pathname).toBe('/moved')
  expect(window.history.state).toEqual({ moved: true })
})
