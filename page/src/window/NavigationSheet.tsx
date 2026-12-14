import { X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { useUi } from '@/store/ui'
import { closeNavigation } from './navigation'
import { IconButton } from './IconButton'
import { NavPane } from './NavPane'

const KEEPS_OPEN = '[data-nav-toggle], [data-radix-popper-content-wrapper], [role="menu"], [role="dialog"]'

/** The element a pointer landed on, standing in for a text node by the element that holds it. */
function elementOf(target: EventTarget | null): Element | null {
  if (target instanceof Element) return target
  return target instanceof Node ? target.parentElement : null
}

export function NavigationSheet() {
  const open = useUi((s) => s.navOpen)
  const sheet = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!open) return
    const down = (event: PointerEvent) => {
      const target = event.target
      if (!(target instanceof Node)) return
      if (sheet.current?.contains(target) === true) return
      if (elementOf(target)?.closest(KEEPS_OPEN) != null) return
      closeNavigation()
    }
    document.addEventListener('pointerdown', down, true)
    return () => document.removeEventListener('pointerdown', down, true)
  }, [open])
  if (!open) return null
  return (
    <aside
      ref={sheet}
      aria-label="Navigation"
      className="col-start-2 row-span-3 row-start-1 z-10 flex w-[352px] max-w-full min-w-0 flex-col self-stretch justify-self-start overflow-hidden rounded-xl border bg-background shadow-lg"
    >
      <div className="flex items-center justify-between gap-2 border-b bg-chrome py-0.5 pr-0.5 pl-3 text-xs font-semibold">
        Navigation
        <IconButton label="Close navigation" onClick={closeNavigation}>
          <X />
        </IconButton>
      </div>
      <div className="flex min-h-0 flex-1 flex-col">
        <NavPane />
      </div>
    </aside>
  )
}
