/// <reference types="node" />
import { readFileSync } from 'node:fs'
import * as path from 'node:path'
import * as url from 'node:url'

const here = path.dirname(url.fileURLToPath(import.meta.url))

export const themeCss = readFileSync(path.resolve(here, '../src/styles/index.css'), 'utf8')

export interface Block {
  selector: string
  names: string[]
  colours: Record<string, [number, number, number]>
}

export function themeBlocks(source: string): Block[] {
  const blocks: Block[] = []
  for (const match of source.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const preamble = match[1]
    const selector = preamble
      .slice(Math.max(preamble.lastIndexOf(';'), preamble.lastIndexOf('}')) + 1)
      .trim()
    if (!/^(?::root,\s*)?\[data-theme="[a-z]+"\]$/.test(selector)) continue
    const names = Array.from(match[2].matchAll(/^\s*(--[\w-]+|color-scheme)\s*:/gm), (d) => d[1])
    const colours: Record<string, [number, number, number]> = {}
    for (const [, name, r, g, b] of match[2].matchAll(/^\s*--([\w-]+)\s*:\s*(\d+)\s+(\d+)\s+(\d+)\s*;/gm)) {
      colours[name] = [Number(r), Number(g), Number(b)]
    }
    blocks.push({ selector, names, colours })
  }
  return blocks
}
