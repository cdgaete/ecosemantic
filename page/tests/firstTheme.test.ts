import { readFileSync } from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'
import { setDark } from './setup'

const here = path.dirname(url.fileURLToPath(import.meta.url))
const script = readFileSync(path.resolve(here, '../public/assets/first-theme.js'), 'utf8')
const html = readFileSync(path.resolve(here, '../index.html'), 'utf8')

function run(): void {
  new Function(script)()
}

describe('first theme script', () => {
  beforeEach(() => {
    localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
    setDark(false)
  })

  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
    setDark(false)
  })

  it('stamps dark when dark is kept, even while the computer is light', () => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'dark' }, version: 5 }))
    run()
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
  })

  it('stamps what the computer says when system is kept and it is dark', () => {
    setDark(true)
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'system' }, version: 5 }))
    run()
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
  })

  it('stamps what the computer says when system is kept and it is light', () => {
    setDark(false)
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: 'system' }, version: 5 }))
    run()
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
  })

  it.each(['light', 'other'])('stamps nothing when %s is kept', (choice) => {
    localStorage.setItem('ecosemantic-page', JSON.stringify({ state: { theme: choice }, version: 5 }))
    expect(() => run()).not.toThrow()
    expect(document.documentElement.getAttribute('data-theme')).toBeNull()
  })

  it('stamps nothing and raises nothing when storage is empty', () => {
    expect(() => run()).not.toThrow()
    expect(document.documentElement.getAttribute('data-theme')).toBeNull()
  })

  it('stamps nothing and raises nothing when getItem throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    expect(() => run()).not.toThrow()
    expect(document.documentElement.getAttribute('data-theme')).toBeNull()
  })

  it('stamps nothing and raises nothing when reading localStorage throws', () => {
    vi.spyOn(globalThis, 'localStorage', 'get').mockImplementation(() => {
      throw new Error('denied')
    })
    expect(() => run()).not.toThrow()
    expect(document.documentElement.getAttribute('data-theme')).toBeNull()
  })

  it('stamps nothing and raises nothing when the text is no JSON', () => {
    localStorage.setItem('ecosemantic-page', '{broken')
    expect(() => run()).not.toThrow()
    expect(document.documentElement.getAttribute('data-theme')).toBeNull()
  })

  it.each(['null', JSON.stringify({ version: 5 }), JSON.stringify({ state: null })])('stamps nothing and raises nothing for %s', (raw) => {
    localStorage.setItem('ecosemantic-page', raw)
    expect(() => run()).not.toThrow()
    expect(document.documentElement.getAttribute('data-theme')).toBeNull()
  })

  it('loads in the head before the module script as a plain script', () => {
    const head = html.slice(html.indexOf('<head>'), html.indexOf('</head>'))
    const tag = '<script src="/assets/first-theme.js"></script>'
    expect(head).toContain(tag)
    expect(html.indexOf(tag)).toBeLessThan(html.indexOf('type="module"'))
  })
})

