import { useLayoutEffect, useRef, useState, type CSSProperties, type ReactElement, type ReactNode } from 'react'
import { pins, PinnedAbove, scrollRoom } from './pinned'

/** A page's bar that pins at the top and tells the content below how much is pinned above it. */
export function PinnedPage({ bar, children }: { bar: ReactNode; children: ReactNode }): ReactElement {
  const barRef = useRef<HTMLDivElement>(null)
  const [pin, setPin] = useState({ pinned: false, height: 0 })
  useLayoutEffect(() => {
    const element = barRef.current
    if (!element) return
    const measure = () => {
      const height = element.getBoundingClientRect().height
      const pinned = pins(0, height, scrollRoom(element))
      setPin((seen) => (seen.pinned === pinned && seen.height === height ? seen : { pinned, height }))
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const style = pin.pinned ? ({ '--pin-head': `${pin.height}px` } as CSSProperties) : undefined
  return (
    <div style={style}>
      <div ref={barRef} className={pin.pinned ? 'sticky top-0 z-[3] bg-background' : undefined}>
        {bar}
      </div>
      <PinnedAbove.Provider value={pin.pinned ? pin.height : 0}>{children}</PinnedAbove.Provider>
    </div>
  )
}
