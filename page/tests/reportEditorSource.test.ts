/// <reference types="node" />
import { readFileSync, readdirSync } from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'

const here = path.dirname(url.fileURLToPath(import.meta.url))
const FOLDER = path.resolve(here, '../src/editors/reports')

const LEAVES_OUT = new Set<string>()

const SOURCES = readdirSync(FOLDER).filter((name) => name.endsWith('.ts') || name.endsWith('.tsx'))

describe('the page composes no placeholder and types no setting as JSON', () => {
  it('reads every module of the report editors', () => {
    expect(SOURCES.length).toBeGreaterThan(3)
  })

  it.each(SOURCES.filter((name) => !LEAVES_OUT.has(name)))('%s reads and writes no JSON text', (name) => {
    const source = readFileSync(path.join(FOLDER, name), 'utf8')
    expect(source, name + ' parses JSON text').not.toContain('JSON.parse')
    expect(source, name + ' writes JSON text').not.toContain('JSON.stringify')
  })
})

