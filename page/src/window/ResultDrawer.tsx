import { useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { Maximize2, Minimize2 } from 'lucide-react'
import { ResultBand } from '@/editors/results/ResultBand'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'
import { Guard } from './Guard'
import { IconButton } from './IconButton'
import { NARROW_BELOW } from './inspector'
import { ResizeEdge } from './ResizeEdge'
import { resizeResult, toggleResultWidened, WIDEST_SHARE } from './resize'
import { useMinWidth } from './useMinWidth'

/**
 * The open result beside the graph: a drawer at the right, two thirds of the window wide with the graph still
 * shown beside it, whose left border is dragged to a width it keeps, and the whole area under the band below
 * 768 px.
 */
export function ResultDrawer({ systemId }: { systemId: string }) {
  const narrow = !useMinWidth(NARROW_BELOW)
  const kept = useUi((s) => s.resultWidth)
  const widened = useUi((s) => s.resultWidened)
  const panel = useRef<HTMLElement>(null)
  const held = useRef(() => panel.current)
  const [dragged, setDragged] = useState<number | null>(null)
  const { pathname } = useLocation()
  const width = dragged ?? kept
  return (
    <section
      ref={panel}
      aria-label="Result"
      data-clear={narrow ? undefined : 'right'}
      style={narrow || widened ? undefined : { maxWidth: `${WIDEST_SHARE * 100}vw`, ...(width === null ? {} : { width: `${width}px` }) }}
      className={cn(
        'relative flex min-h-0 min-w-0 flex-col overflow-hidden rounded-xl border bg-background shadow-lg',
        narrow
          ? 'col-span-2 col-start-1 row-span-2 row-start-2'
          : widened
            ? 'col-span-2 col-start-2 row-span-2 row-start-2 z-10'
            : cn('col-start-3 row-span-2 row-start-2 justify-self-end', width === null && 'w-[min(68vw,calc(100vw-380px))]'),
      )}
    >
      {narrow ? null : <ResizeEdge label="Resize the result drawer" panel={held.current} width={width} onDrag={setDragged} onDrop={resizeResult} onReset={() => resizeResult(null)} />}
      {narrow ? null : (
        <IconButton className="absolute top-1 right-1 z-10" label={widened ? 'Return to width' : 'Widen the result'} onClick={toggleResultWidened}>
          {widened ? <Minimize2 /> : <Maximize2 />}
        </IconButton>
      )}
      {narrow ? (
        <div className="flex flex-wrap items-center gap-1 border-b p-1">
          <ResultBand systemId={systemId} />
        </div>
      ) : null}
      <div className={cn('@container min-h-0 flex-1 overflow-auto', !narrow && '[&_nav[aria-label=Pages]]:pr-9')}>
        <Guard part="The results" path={pathname}>
          <Outlet />
        </Guard>
      </div>
    </section>
  )
}
