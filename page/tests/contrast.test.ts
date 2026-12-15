import type { Block } from './themes'
import { themeBlocks, themeCss } from './themes'

const THEMES = ['light', 'dark']

const TEXT = ['foreground', 'muted-foreground', 'primary', 'accent', 'destructive', 'warning', 'success']
const SURFACES = ['background', 'card', 'popover', 'chrome', 'muted', 'selected']
const FILLS = [
  ['primary-foreground', 'primary'],
  ['secondary-foreground', 'secondary'],
  ['accent-foreground', 'accent'],
  ['destructive-foreground', 'destructive'],
  ['warning-foreground', 'warning-muted'],
  ['success-foreground', 'success-muted'],
  ['warning', 'warning-muted'],
  ['success', 'success-muted'],
]

const blocks = themeBlocks(themeCss).map((block, index) => ({ name: THEMES[index], block }))

const ROLES = Object.keys(blocks[0].block.colours).filter((name) => name.startsWith('role-'))
const MARKS = ['ring', 'node-border', 'link-stroke', ...ROLES]

type Triple = [number, number, number]

function linear(value: number): number {
  const channel = value / 255
  return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
}

function luminance(colour: Triple): number {
  return 0.2126 * linear(colour[0]) + 0.7152 * linear(colour[1]) + 0.0722 * linear(colour[2])
}

function contrast(one: Triple, other: Triple): number {
  const [lighter, darker] = [luminance(one), luminance(other)].sort((a, b) => b - a)
  return (lighter + 0.05) / (darker + 0.05)
}

function blockOf(theme: string): Block {
  const found = blocks.find((entry) => entry.name === theme)
  if (!found) throw new Error(`the ${theme} theme block is missing`)
  return found.block
}

const themes = blocks.map((entry) => entry.name)

it.each(themes)('declares every token the cases name in the %s theme', (theme) => {
  const named = [...TEXT, ...SURFACES, ...FILLS.flat(), ...MARKS]
  const colours = blockOf(theme).colours
  expect(named.filter((name) => !(name in colours))).toEqual([])
})

const readings = themes.flatMap((theme) => [
  ...TEXT.flatMap((text) => SURFACES.map((surface) => [text, surface, theme])),
  ...FILLS.map(([foreground, fill]) => [foreground, fill, theme]),
])

it.each(readings)('%s reads at 4.5:1 on %s in the %s theme', (text, surface, theme) => {
  const colours = blockOf(theme).colours
  const ratio = contrast(colours[text], colours[surface])
  expect(ratio, ratio.toFixed(2)).toBeGreaterThanOrEqual(4.5)
})

const markReadings = themes.flatMap((theme) => MARKS.flatMap((mark) => SURFACES.map((surface) => [mark, surface, theme])))

it.each(markReadings)('%s marks at 3:1 on %s in the %s theme', (mark, surface, theme) => {
  const colours = blockOf(theme).colours
  const ratio = contrast(colours[mark], colours[surface])
  expect(ratio, ratio.toFixed(2)).toBeGreaterThanOrEqual(3)
})
