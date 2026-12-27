import type { Region, StageRegions } from '@/api/types'
import type { Bounds, Reserve, Size } from './layout'

export const LABEL_GAP = 6
export const LABEL_ROWS = 3
export const LABEL_LIFT = 10
export const LABEL_WIDEST = 210
export const LABEL_LEAST = 48

export type LabelWay = 'tabs' | 'rows'

export interface StageLabel {
  stage: string
  region: Region
  full: number
  pill: Size
}

export interface DrawnStageLabel extends StageLabel {
  colour: string
  line: string
  text: string
  share: string | null
}

export interface PlacedLabel {
  stage: string
  x: number
  y: number
  width: number
  row: number
  shortened: boolean
  leader: { x: number; top: number; bottom: number }
}

interface Span {
  left: number
  width: number
  right: number
}

/** The transform that places an element at canvas coordinates and scales it back by the zoom. */
export function scaledBack(x: number, y: number, zoom: number): string {
  return `translate(${x}px, ${y}px) scale(${1 / zoom})`
}

/** The region of largest area, the first on a tie. */
export function labelledRegion(stage: StageRegions): Region {
  return stage.regions.reduce((best, region) =>
    region.width * region.height > best.width * best.height ? region : best,
  )
}

/** Tabs when every full label fits its region's on-screen width, rows otherwise. */
export function wayAt(labels: StageLabel[], zoom: number): LabelWay {
  return labels.every((label) => label.full <= label.region.width * zoom) ? 'tabs' : 'rows'
}

/** Places labels in rows above `top`, returned in input order: positions in canvas units, widths in screen pixels. */
export function placeRows(labels: StageLabel[], zoom: number, top: number): PlacedLabel[] {
  const order = labels
    .map((label, index) => ({ label, index }))
    .sort((a, b) => a.label.region.x - b.label.region.x)
  const tallest = labels.length === 0 ? 0 : Math.max(...labels.map((label) => label.pill.height))
  const rows: Span[][] = Array.from({ length: LABEL_ROWS }, (): Span[] => [])
  const placed: PlacedLabel[] = new Array(labels.length)
  for (const { label, index } of order) {
    const cx = (label.region.x + label.region.width / 2) * zoom
    const width = Math.min(label.pill.width, LABEL_WIDEST)
    const naturalLeft = cx - width / 2
    let row = -1
    for (let r = 0; r < LABEL_ROWS; r++) {
      const clear = rows[r].every(
        (span) => naturalLeft >= span.right + LABEL_GAP || naturalLeft + width <= span.left - LABEL_GAP,
      )
      if (clear) {
        row = r
        break
      }
    }
    let left = naturalLeft
    let placedWidth = width
    let shortened = false
    if (row === -1) {
      row = LABEL_ROWS - 1
      const last = rows[row][rows[row].length - 1]
      left = last.right + LABEL_GAP
      placedWidth = Math.max(LABEL_LEAST, cx + width / 2 - left)
      shortened = true
    }
    rows[row].push({ left, width: placedWidth, right: left + placedWidth })
    const bottom = top * zoom - LABEL_LIFT - row * (tallest + LABEL_GAP)
    const y = bottom - label.pill.height
    const leaderX = Math.min(Math.max(cx, left), left + placedWidth)
    placed[index] = {
      stage: label.stage,
      x: left / zoom,
      y: y / zoom,
      width: placedWidth,
      row,
      shortened,
      leader: { x: leaderX / zoom, top: bottom / zoom, bottom: label.region.y },
    }
  }
  return placed
}

/** The screen pixels the placed pills reach above the drawing's top and past its left and right edges. */
export function labelReach(placed: PlacedLabel[], drawing: Bounds, zoom: number): Reserve {
  if (placed.length === 0) return { top: 0, left: 0, right: 0 }
  const left = Math.min(...placed.map((pill) => pill.x * zoom))
  const right = Math.max(...placed.map((pill) => pill.x * zoom + pill.width))
  const top = Math.min(...placed.map((pill) => pill.y * zoom))
  return {
    top: Math.max(0, drawing.y * zoom - top),
    left: Math.max(0, drawing.x * zoom - left),
    right: Math.max(0, right - (drawing.x + drawing.width) * zoom),
  }
}
