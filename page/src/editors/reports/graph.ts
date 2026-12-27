import type { CSSProperties } from 'react'
import type { HydratedGraph, PlacedArrow, PlacedStage, StageDrawing, StageLayout } from '@/api/types'

/** The width at which a drawn graph gives way to the list. */
export const DRAWN_FROM = 640

/** The pixels a point of the drawing's height takes. */
export const POINT = 4 / 3

/** The length in pixels of an arrow's head. */
export const HEAD = 6

/** The drawing a layout answers at this width of its container: its roomy one where the server draws the graph and the width holds it, and none where it lists the graph or the width is narrower. */
export function drawnAt(layout: StageLayout | null, width: number): StageDrawing | null {
  return layout !== null && layout.form === 'drawn' && width >= DRAWN_FROM ? layout.roomy : null
}

/** Where a stage's box stands: its edges as percentages of the width, its top in points, and the height the layout gives it as the least it takes, so a label the browser wraps wider grows the box rather than being cut. */
export function boxStyle(stage: PlacedStage): CSSProperties {
  return {
    left: stage.x * 100 + '%',
    width: stage.width * 100 + '%',
    top: stage.y + 'pt',
    minHeight: stage.height + 'pt',
  }
}

function pixel(x: number, y: number, width: number): [number, number] {
  return [x * width, y * POINT]
}

/** An arrow's route as the points of a polyline, the x a fraction of the drawn width. */
export function lineOf(arrow: PlacedArrow, width: number): string {
  return arrow.points.map(([x, y]) => pixel(x, y, width).join(',')).join(' ')
}

/** An arrow's head as a triangle at its last point, aimed along its last segment. */
export function headOf(arrow: PlacedArrow, width: number): string {
  const points = arrow.points
  if (points.length < 2) return ''
  const [tipX, tipY] = pixel(points[points.length - 1][0], points[points.length - 1][1], width)
  const [fromX, fromY] = pixel(points[points.length - 2][0], points[points.length - 2][1], width)
  const length = Math.hypot(tipX - fromX, tipY - fromY)
  if (length === 0) return ''
  const along = [(tipX - fromX) / length, (tipY - fromY) / length]
  const base = [tipX - along[0] * HEAD, tipY - along[1] * HEAD]
  const across = [-along[1] * (HEAD / 2), along[0] * (HEAD / 2)]
  const corners = [
    [tipX, tipY],
    [base[0] + across[0], base[1] + across[1]],
    [base[0] - across[0], base[1] - across[1]],
  ]
  return corners.map(([x, y]) => x + ',' + y).join(' ')
}

/** What a drawn graph says in words: each stage's label and listed figure, and the stages it supplies. */
export function described(block: HydratedGraph, supplies: string): string {
  const graph = block.graph
  if (graph === null) return ''
  return graph.nodes
    .map((node) => {
      const supplied = block.supplies[node.key]
      const held = node.label + ' ' + node.listed
      return supplied === undefined || supplied === '' ? held : held + '. ' + supplies + ': ' + supplied
    })
    .join('. ')
}
