import { ESLint } from 'eslint'
import * as fs from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'

const here = path.dirname(url.fileURLToPath(import.meta.url))
const page = path.resolve(here, '..')

const eslint = new ESLint({ cwd: page })

function stylesheetsUnder(folder: string): string[] {
  return fs
    .readdirSync(path.join(page, folder), { recursive: true, encoding: 'utf8' })
    .filter((entry) => entry.endsWith('.css'))
    .map((entry) => path.posix.join(folder, entry.split(path.sep).join('/')))
    .sort()
}

const literals = async (code: string) =>
  (await eslint.lintText(code, { filePath: 'src/probe.tsx' }))[0].messages.filter(
    (m) => m.ruleId === 'no-restricted-syntax',
  ).length

it.each([
  "export const a = '#1a2b3c'",
  "export const a = '#fff'",
  "export const a = 'rgb(10 20 30)'",
  "export const a = 'oklch(0.5 0.1 200)'",
  'export const f = (n: number) => `hsl(${n} 50% 50%)`',
  "export const c = 'p-2 bg-red-500'",
  "export const c = 'bg-black/40'",
  'export const X = () => <div className="dark:hover:bg-red-500/40" />',
  'export const X = () => <div className="fixed text-white" />',
])('refuses a colour written as a literal: %s', async (code) => expect(await literals(code)).toBe(1))

it.each([
  "export const a = 'rgb(var(--x) / 0.5)'",
  'export const f = (n: number) => `rgb(var(--chart-${n}))`',
  "export const c = 'bg-destructive text-destructive-foreground bg-scrim/50'",
  "export const a = '#section-2'",
  "export const a = '#details'",
])('takes a colour named by its token: %s', async (code) => expect(await literals(code)).toBe(0))

it('holds every colour in one stylesheet', () => {
  expect(stylesheetsUnder('src')).toEqual(['src/styles/index.css'])
})
