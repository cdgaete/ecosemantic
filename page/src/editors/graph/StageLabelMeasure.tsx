import { useLayoutEffect, useRef } from 'react'
import type { Size } from './layout'
import { LABEL_WIDEST } from './stageLabels'

interface MeasureProps {
  items: { stage: string; text: string; share: string | null }[]
  onMeasured: (sizes: Map<string, { full: number; pill: Size }>) => void
}

/** Measures each stage's full tab and pill while hidden beside the canvas. */
export function StageLabelMeasure({ items, onMeasured }: MeasureProps) {
  const root = useRef<HTMLDivElement>(null)
  const report = useRef(onMeasured)
  report.current = onMeasured
  useLayoutEffect(() => {
    let live = true
    const measure = () => {
      const host = root.current
      if (host === null) return
      const tabs = new Map<string, HTMLElement>()
      for (const tab of host.querySelectorAll<HTMLElement>('[data-measure-tab]')) tabs.set(tab.dataset.measureTab ?? '', tab)
      const pills = new Map<string, HTMLElement>()
      for (const pill of host.querySelectorAll<HTMLElement>('[data-measure-pill]')) pills.set(pill.dataset.measurePill ?? '', pill)
      const sizes = new Map<string, { full: number; pill: Size }>()
      for (const item of items) {
        const tab = tabs.get(item.stage)
        const pill = pills.get(item.stage)
        if (tab === undefined || pill === undefined) continue
        const tabBox = tab.getBoundingClientRect()
        const pillBox = pill.getBoundingClientRect()
        sizes.set(item.stage, { full: tabBox.width, pill: { width: pillBox.width, height: pillBox.height } })
      }
      report.current(sizes)
    }
    measure()
    void document.fonts.ready.then(() => {
      if (live) measure()
    })
    return () => {
      live = false
    }
  }, [items])
  return (
    <div
      ref={root}
      aria-hidden
      style={{ position: 'absolute', left: 0, top: 0, visibility: 'hidden', pointerEvents: 'none', display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}
    >
      {items.map((item) => (
        <div key={item.stage} style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}>
          <span
            data-measure-tab={item.stage}
            style={{ whiteSpace: 'nowrap' }}
            className="pointer-events-none rounded-tl-xl rounded-r-md px-2 py-0.5 text-xs font-semibold text-background"
          >
            {item.text}
          </span>
          <div
            data-measure-pill={item.stage}
            style={{ maxWidth: LABEL_WIDEST }}
            className="pointer-events-auto rounded-lg px-2 py-0.5 text-center text-xs text-background"
          >
            <span className="font-semibold truncate block">{item.stage}</span>
            {item.share === null ? null : <span className="tabular-nums block">{item.share}</span>}
          </div>
        </div>
      ))}
    </div>
  )
}
