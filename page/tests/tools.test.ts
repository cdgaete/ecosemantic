import { clearArea, type Bounds } from '@/editors/graph/layout'
import { clearanceOf, type Box, type Side } from '@/window/clearance'
import { settled } from '@/window/tools'

// the toolbar docked at the top centre of a 1440 x 900 page: 400 px wide, 38 px high
const DOCKED = { left: 520, top: 12, right: 920, bottom: 50 }
// the clear area under a name island 98 px high, beside a dock, an inspector 400 px wide and a timeline
const AREA = { x: 68, y: 110, width: 948, height: 650 }
const FRAME: Box = { left: 0, top: 0, right: 1440, bottom: 900 }
const INSPECTOR: Box = { left: 1028, top: 135, right: 1428, bottom: 900 }

function areaOf(...islands: { side: Side; box: Box }[]): Bounds {
  return clearArea({ width: FRAME.right, height: FRAME.bottom }, clearanceOf(FRAME, islands))
}

function boxAt(docked: Box, offset: { x: number; y: number }): Box {
  return { left: docked.left + offset.x, top: docked.top + offset.y, right: docked.right + offset.x, bottom: docked.bottom + offset.y }
}

function overlaps(a: Box, b: Box): boolean {
  return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
}

describe('where the canvas tools settle', () => {
  it('keeps the place they are dropped at inside the clear area', () => {
    expect(settled(DOCKED, { x: -100, y: 300 }, AREA)).toEqual({ x: -100, y: 300 })
  })

  it('holds them inside the left, the right and the bottom of the clear area', () => {
    // the left edge of the area is 68: 68 - 520
    expect(settled(DOCKED, { x: -1000, y: 300 }, AREA)).toEqual({ x: -452, y: 300 })
    // the area ends at 1016 and the toolbar is 400 wide: 616 - 520
    expect(settled(DOCKED, { x: 1000, y: 300 }, AREA)).toEqual({ x: 96, y: 300 })
    // the area ends at 760 and the toolbar is 38 high: 722 - 12
    expect(settled(DOCKED, { x: 0, y: 2000 }, AREA)).toEqual({ x: 0, y: 710 })
  })

  it('returns them to the top centre when they are dropped above the clear area', () => {
    expect(settled(DOCKED, { x: 200, y: 40 }, AREA)).toBeNull()
    expect(settled(DOCKED, { x: 0, y: 0 }, AREA)).toBeNull()
    // 12 + 98 is the top of the area
    expect(settled(DOCKED, { x: 0, y: 98 }, AREA)).toEqual({ x: 0, y: 98 })
  })

  it('returns them to the top centre when a clear area narrower than they are cannot hold them', () => {
    expect(settled(DOCKED, { x: 0, y: 300 }, { ...AREA, width: 300 })).toBeNull()
  })

  it('returns them to the top centre when a clear area shorter than they are cannot hold them', () => {
    expect(settled(DOCKED, { x: 0, y: 300 }, { ...AREA, height: 30 })).toBeNull()
  })

  it('holds a dropped island clear of the inspector it fits beside', () => {
    const area = areaOf({ side: 'top', box: DOCKED }, { side: 'right', box: INSPECTOR })
    const offset = settled(DOCKED, { x: 600, y: 300 }, area)
    expect(offset).toEqual({ x: 96, y: 300 })
    expect(overlaps(boxAt(DOCKED, offset!), INSPECTOR)).toBe(false)
  })

  it('returns a tool island wider than the clear area left of an inspector to the top centre', () => {
    const wide = { left: 180, top: 12, right: 1260, bottom: 92 }
    const area = areaOf({ side: 'top', box: wide }, { side: 'right', box: INSPECTOR })
    expect(settled(wide, { x: 600, y: 300 }, area)).toBeNull()
  })
})
