import { menus, type MenuContext, type MenuItem } from '@/window/menus'

const nothing = (): void => undefined

function context(patch: Partial<MenuContext>): MenuContext {
  return { systemId: null, resultOpen: false, resultWidened: false, toggleResultWidened: nothing, openRequests: 0, theme: 'dark', inspector: 'open', inspectorShown: true, openInspector: nothing, closeInspector: nothing, toggleWidened: nothing, openNavigation: nothing, importFile: nothing, downloadResult: nothing, pinResult: nothing, setTheme: nothing, newRequest: nothing, reorganise: nothing, resetLayout: nothing, openAccount: null, ...patch }
}

function seek(items: MenuItem[], key: string): MenuItem | null {
  for (const item of items) {
    if (item.key === key) return item
    const inside = item.items ? seek(item.items, key) : null
    if (inside) return inside
  }
  return null
}

function find(items: MenuItem[], key: string): MenuItem {
  const found = seek(items, key)
  if (found === null) throw new Error(`no menu item ${key}`)
  return found
}

const all = (patch: Partial<MenuContext>): MenuItem[] => menus(context(patch)).flatMap((menu) => menu.items)

describe('menus', () => {
  it('are File, Calculate, View and Requests', () => {
    expect(menus(context({})).map((menu) => menu.label)).toEqual(['File', 'Calculate', 'View', 'Requests'])
  })

  it('disable what acts on a system while none is on the canvas', () => {
    const items = all({})
    for (const key of ['export', 'import', 'impact', 'simulation', 'activity', 'details', 'new-request', 'open-requests']) expect(find(items, key).disabled).toBe(true)
    expect(find(items, 'open').disabled).toBeFalsy()
    expect(find(items, 'navigation').disabled).toBeFalsy()
  })

  it('offers reorganising the graph and resetting what was placed', () => {
    expect(find(all({ systemId: 's1' }), 'reorganise').disabled).toBeFalsy()
    expect(find(all({ systemId: 's1' }), 'reset-layout').disabled).toBeFalsy()
    expect(find(all({ systemId: null }), 'reset-layout').disabled).toBe(true)
  })

  it('name each export by its address, the tables before openLCA', () => {
    const exported = find(all({ systemId: 's1' }), 'export').items ?? []
    expect(exported.map((item) => item.label)).toEqual(['Tables (CSV + YAML)', 'openLCA package'])
    expect(exported[0].href).toContain('/api/product-systems/s1/tables.zip')
    expect(exported[1].href).toContain('/api/product-systems/s1/package.zip')
  })

  it('offer a result as files only while one is open', () => {
    expect(find(all({ systemId: 's1' }), 'download').disabled).toBe(true)
    expect(find(all({ systemId: 's1', resultOpen: true }), 'download').disabled).toBe(false)
  })

  it('offer pinning the result on screen to a report, only while one is open', () => {
    expect(find(all({ systemId: 's1' }), 'pin-result').disabled).toBe(true)
    expect(find(all({ systemId: 's1', resultOpen: true }), 'pin-result').disabled).toBe(false)
    expect(find(all({ systemId: 's1', resultOpen: true }), 'pin-result').label).toBe('Pin result to report…')
    const ran = vi.fn()
    const item = find(menus(context({ systemId: 's1', resultOpen: true, pinResult: ran })).flatMap((menu) => menu.items), 'pin-result')
    item.run?.()
    expect(ran).toHaveBeenCalled()
  })

  it('offer widening the result only while one is open', () => {
    expect(find(all({ systemId: 's1' }), 'result-widen').disabled).toBe(true)
    expect(find(all({ systemId: 's1', resultOpen: true }), 'result-widen').disabled).toBe(false)
    expect(find(all({ systemId: 's1', resultOpen: true, resultWidened: true }), 'result-widen').label).toBe('Return the result to width')
  })

  it('open the list of product systems from File', () => {
    expect(find(all({}), 'all-systems').to).toBe('/')
    expect(find(all({}), 'all-systems').disabled).toBeFalsy()
  })

  it('open the report templates from File right after Brand…', () => {
    const file = menus(context({})).find((menu) => menu.label === 'File')
    const labels = (file?.items ?? []).map((item) => item.label)
    expect(labels.indexOf('Report templates…')).toBe(labels.indexOf('Brand…') + 1)
    expect(find(all({}), 'templates').label).toBe('Report templates…')
    expect(find(all({}), 'templates').to).toBe('/templates')
    expect(find(all({}), 'templates').disabled).toBeFalsy()
  })

  it('open the calculation on the type the item names', () => {
    const items = all({ systemId: 's1' })
    expect(find(items, 'impact').to).toBe('/systems/s1/results/setup')
    expect(find(items, 'simulation').to).toBe('/systems/s1/results/setup?kind=simulation')
  })

  it('open the results on record from Calculate', () => {
    expect(find(all({ systemId: 's1' }), 'results').to).toBe('/systems/s1/results')
    expect(find(all({}), 'results').disabled).toBe(true)
  })

  it('offer the inspector the states it is not in', () => {
    const labels = (patch: Partial<MenuContext>): string[] =>
      (find(all({ systemId: 's1', ...patch }), 'inspector').items ?? []).filter((item) => !item.disabled).map((item) => item.label)
    expect(labels({ inspector: 'open', inspectorShown: true })).toEqual(['Widen', 'Close'])
    expect(labels({ inspector: 'widened', inspectorShown: true })).toEqual(['Return to width', 'Close'])
    expect(labels({ inspector: 'closed', inspectorShown: false })).toEqual(['Open', 'Widen'])
  })

  it('offer the light, the dark and the system theme in order, the current one ticked', () => {
    const themes = find(all({ systemId: 's1', theme: 'light' }), 'theme').items ?? []
    expect(themes.map((item) => item.key)).toEqual(['theme-light', 'theme-dark', 'theme-system'])
    expect(themes.map((item) => item.label)).toEqual(['✓ Light', 'Dark', 'System'])
  })

  it('tick the system theme on system and choose system when run', () => {
    const setTheme = vi.fn()
    const themes = find(all({ systemId: 's1', theme: 'system', setTheme }), 'theme').items ?? []
    expect(themes.map((item) => item.label)).toEqual(['Light', 'Dark', '✓ System'])
    themes.find((item) => item.key === 'theme-system')?.run?.()
    expect(setTheme).toHaveBeenCalledWith('system')
  })

  it('count the open requests', () => {
    expect(find(all({ systemId: 's1', openRequests: 2 }), 'open-requests').label).toBe('Open requests (2)')
  })

  it('offers the six account destinations only where the server names an account', () => {
    const openAccount = vi.fn()
    const offered = find(all({ openAccount }), 'account')
    expect(offered.label).toBe('Account')
    expect(offered.items?.map((item) => item.label)).toEqual(['Profile', 'Organisations', 'Engines', 'Connected apps', 'Security', 'Setup guide'])
    offered.items?.find((item) => item.label === 'Engines')?.run?.()
    expect(openAccount).toHaveBeenCalledWith('engines')
    expect(seek(all({ openAccount: null }), 'account')).toBeNull()
  })
})
