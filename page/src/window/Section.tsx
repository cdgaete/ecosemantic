import { ChevronDown, ChevronRight } from 'lucide-react'
import { useContext, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'
import { pins, PinnedAbove, scrollRoom } from '@/window/pinned'

export function Section({
  title,
  sectionKey,
  actions,
  controls,
  note,
  children,
  startsCollapsed = false,
}: {
  title: string
  sectionKey: string
  actions?: ReactNode
  controls?: ReactNode
  note?: string
  children: ReactNode
  startsCollapsed?: boolean
}) {
  const collapsed = useUi((s) => s.collapsed[sectionKey]) ?? startsCollapsed
  const setCollapsed = useUi((s) => s.setSectionCollapsed)
  const above = useContext(PinnedAbove)
  const headerRef = useRef<HTMLDivElement>(null)
  const [pin, setPin] = useState({ pinned: false, height: 0 })
  useLayoutEffect(() => {
    const element = headerRef.current
    if (!element) return
    const measure = () => {
      const height = element.getBoundingClientRect().height
      const pinned = pins(above, height, scrollRoom(element))
      setPin((seen) => (seen.pinned === pinned && seen.height === height ? seen : { pinned, height }))
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [above])
  const style = pin.pinned ? ({ '--pin-head': `${above + pin.height}px` } as CSSProperties) : undefined
  return (
    <section className="border-t px-4 py-2">
      <div
        ref={headerRef}
        className={cn('-mx-4 bg-background px-4', pin.pinned && 'sticky z-[2]')}
        style={pin.pinned ? { top: above } : undefined}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button type="button" className="flex items-center gap-1.5 font-semibold" aria-expanded={!collapsed} onClick={() => setCollapsed(sectionKey, !collapsed)}>
              {collapsed ? <ChevronRight className="size-3.5" /> : <ChevronDown className="size-3.5" />}
              {title}
            </button>
            {note ? <span className="text-xs font-normal text-muted-foreground">{note}</span> : null}
          </div>
          {actions ? <div className="flex items-center gap-2 text-xs">{actions}</div> : null}
        </div>
        {controls ? <div className="pt-2">{controls}</div> : null}
      </div>
      {collapsed ? null : (
        <div className="pt-2" style={style}>
          {pin.pinned ? <PinnedAbove.Provider value={above + pin.height}>{children}</PinnedAbove.Provider> : children}
        </div>
      )}
    </section>
  )
}
