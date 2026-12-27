import {
  labelledRegion,
  labelReach,
  LABEL_GAP,
  LABEL_LEAST,
  LABEL_LIFT,
  LABEL_ROWS,
  LABEL_WIDEST,
  placeRows,
  scaledBack,
  wayAt,
} from '@/editors/graph/stageLabels'
import type { PlacedLabel, StageLabel } from '@/editors/graph/stageLabels'
import type { Region, StageRegions } from '@/api/types'

const PILL_HEIGHT = 34

const copper: StageLabel[] = [
  {
    stage: 'Suministro eléctrico',
    region: { x: -24, y: -70, width: 1348, height: 399 },
    full: 330,
    pill: { width: 152, height: PILL_HEIGHT },
  },
  {
    stage: 'Suministro de agua',
    region: { x: 1476, y: 16, width: 1348, height: 420 },
    full: 330,
    pill: { width: 148, height: PILL_HEIGHT },
  },
  {
    stage: 'Extracción minera',
    region: { x: 2976, y: 16, width: 348, height: 346 },
    full: 330,
    pill: { width: 138, height: PILL_HEIGHT },
  },
  {
    stage: 'Concentración',
    region: { x: 3476, y: 4, width: 848, height: 476 },
    full: 330,
    pill: { width: 113, height: PILL_HEIGHT },
  },
  {
    stage: 'Transporte de concentrado',
    region: { x: 4476, y: 16, width: 348, height: 236 },
    full: 330,
    pill: { width: 196, height: PILL_HEIGHT },
  },
  {
    stage: 'Fundición',
    region: { x: 4976, y: 16, width: 848, height: 456 },
    full: 330,
    pill: { width: 78, height: PILL_HEIGHT },
  },
  {
    stage: 'Electrorrefinación',
    region: { x: 5976, y: 43, width: 848, height: 324 },
    full: 330,
    pill: { width: 137, height: PILL_HEIGHT },
  },
]

function byStage(placed: PlacedLabel[], stage: string): PlacedLabel {
  const found = placed.find((p) => p.stage === stage)
  if (!found) throw new Error(`missing ${stage}`)
  return found
}

describe('stage labels', () => {
  it('scales a place back by the zoom', () => {
    expect(scaledBack(10, 20, 0.25)).toBe('translate(10px, 20px) scale(4)')
  })

  it('places the copper labels in rows at zoom 0.124', () => {
    const placed = placeRows(copper, 0.124, -70)
    expect(placed.map((p) => [p.stage, p.row])).toEqual([
      ['Suministro eléctrico', 0],
      ['Suministro de agua', 0],
      ['Extracción minera', 1],
      ['Concentración', 0],
      ['Transporte de concentrado', 1],
      ['Fundición', 0],
      ['Electrorrefinación', 0],
    ])
    expect(placed.every((p) => !p.shortened)).toBe(true)
  })

  it('keeps at least LABEL_GAP between pills of one row in screen pixels', () => {
    const zoom = 0.124
    const placed = placeRows(copper, zoom, -70)
    for (let row = 0; row < LABEL_ROWS; row++) {
      const spans = placed
        .filter((p) => p.row === row)
        .map((p) => ({ left: p.x * zoom, right: p.x * zoom + p.width }))
        .sort((a, b) => a.left - b.left)
      for (let i = 1; i < spans.length; i++) {
        expect(spans[i].left - spans[i - 1].right).toBeGreaterThanOrEqual(LABEL_GAP - 1e-9)
      }
    }
  })

  it('centres each pill on its region', () => {
    const zoom = 0.124
    const placed = placeRows(copper, zoom, -70)
    for (const label of copper) {
      const pill = byStage(placed, label.stage)
      expect(pill.x + pill.width / (2 * zoom)).toBeCloseTo(label.region.x + label.region.width / 2, 6)
    }
  })

  it('moves only Transporte de concentrado to row 1 at zoom 0.177', () => {
    const placed = placeRows(copper, 0.177, -70)
    expect(placed.filter((p) => p.row === 1).map((p) => p.stage)).toEqual(['Transporte de concentrado'])
    expect(placed.filter((p) => p.row === 0)).toHaveLength(6)
  })

  it('sits row 0 LABEL_LIFT above the top box and row 1 above row 0', () => {
    const zoom = 0.124
    const top = -70
    const placed = placeRows(copper, zoom, top)
    const row0Bottom = top * zoom - LABEL_LIFT
    const row1Bottom = row0Bottom - (PILL_HEIGHT + LABEL_GAP)
    for (const pill of placed) {
      const expected = (pill.row === 0 ? row0Bottom : row1Bottom) / zoom
      expect(pill.y + PILL_HEIGHT / zoom).toBeCloseTo(expected, 6)
    }
  })

  it('chooses tabs when every full label fits its region and rows otherwise', () => {
    expect(wayAt(copper, 1)).toBe('tabs')
    expect(wayAt(copper, 0.5)).toBe('rows')
    expect(wayAt([], 0.5)).toBe('tabs')
  })

  it('shortens a fourth label sharing one centre into row 2, with its leader inside its span', () => {
    const region: Region = { x: 0, y: 100, width: 200, height: 100 }
    const labels: StageLabel[] = ['a', 'b', 'c', 'd'].map((stage) => ({
      stage,
      region,
      full: 80,
      pill: { width: 100, height: PILL_HEIGHT },
    }))
    const placed = placeRows(labels, 1, 0)
    const fourth = byStage(placed, 'd')
    expect(fourth.row).toBe(2)
    expect(fourth.shortened).toBe(true)
    expect(fourth.width).toBeGreaterThanOrEqual(LABEL_LEAST)
    for (const other of placed.filter((p) => p.row === 2 && p.stage !== 'd')) {
      expect(fourth.x).toBeGreaterThanOrEqual(other.x + other.width + LABEL_GAP - 1e-9)
    }
    expect(fourth.leader.x).toBeGreaterThanOrEqual(fourth.x - 1e-9)
    expect(fourth.leader.x).toBeLessThanOrEqual(fourth.x + fourth.width + 1e-9)
    expect(fourth.leader.x).toBeCloseTo(fourth.x, 6)
  })

  it('caps a pill at LABEL_WIDEST', () => {
    const labels: StageLabel[] = [
      {
        stage: 'wide',
        region: { x: 0, y: 0, width: 1000, height: 100 },
        full: 300,
        pill: { width: 300, height: PILL_HEIGHT },
      },
    ]
    const placed = placeRows(labels, 1, 0)
    expect(placed[0].width).toBe(LABEL_WIDEST)
  })

  it('measures how far the copper pills reach past the drawing', () => {
    const zoom = 0.124
    const placed = placeRows(copper, zoom, -70)
    const drawing = { x: 0, y: -46, width: 6800, height: 502 }
    const reach = labelReach(placed, drawing, zoom)
    expect(reach.top).toBeGreaterThanOrEqual(LABEL_LIFT + PILL_HEIGHT)
    const lefts = placed.map((p) => p.x * zoom)
    expect(reach.left).toBeCloseTo(Math.max(0, drawing.x * zoom - Math.min(...lefts)), 6)
    expect(reach.left).toBe(0)
    expect(reach.right).toBeGreaterThan(0)
  })

  it('answers zero reach where there are no pills', () => {
    const reach = labelReach([], { x: 0, y: 0, width: 100, height: 100 }, 1)
    expect(reach).toEqual({ top: 0, left: 0, right: 0 })
  })

  it('labels the region of largest area, the first on a tie', () => {
    const stage: StageRegions = {
      stage: 'S',
      codes: ['a', 'b'],
      regions: [
        { x: 0, y: 0, width: 100, height: 100 },
        { x: 200, y: 0, width: 200, height: 100 },
      ],
    }
    expect(labelledRegion(stage)).toEqual({ x: 200, y: 0, width: 200, height: 100 })
    const tie: StageRegions = {
      stage: 'T',
      codes: ['a', 'b'],
      regions: [
        { x: 0, y: 0, width: 100, height: 100 },
        { x: 50, y: 50, width: 100, height: 100 },
      ],
    }
    expect(labelledRegion(tie)).toEqual({ x: 0, y: 0, width: 100, height: 100 })
  })
})
