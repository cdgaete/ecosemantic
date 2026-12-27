import type { DragEvent, ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { stepByKey, type Dragged } from '@/editors/reports/outlineDrag'

/** A place a drag lands on, drawn only while one of its kind is held. */
export function DropPlace({ place, className, onDrop }: { place: string; className?: string; onDrop: () => void }) {
  return (
    <div
      data-place={place}
      aria-hidden="true"
      className={cn('my-0.5 h-1 w-full rounded-sm bg-primary/30', className)}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault()
        onDrop()
      }}
    />
  )
}

/** A button that drags and steps one place, carrying a row or a handle of an outline. */
export function OutlineHandle({
  ariaLabel,
  dragged,
  selected,
  onSelect,
  onStep,
  onDragStart,
  onDragEnd,
  grip = true,
  className,
  children,
}: {
  ariaLabel?: string
  dragged?: Dragged
  selected?: boolean
  onSelect?: () => void
  onStep?: (by: -1 | 1) => void
  onDragStart?: (event: DragEvent<HTMLElement>, dragged: Dragged) => void
  onDragEnd?: () => void
  grip?: boolean
  className?: string
  children?: ReactNode
}) {
  const target = dragged === undefined ? undefined : dragged.kind === 'block' ? dragged.blockId : dragged.groupId
  return (
    <button
      type="button"
      aria-label={ariaLabel}
      data-outline-id={target}
      data-outline-control={target === undefined ? undefined : 'handle'}
      draggable={dragged !== undefined}
      onClick={onSelect}
      onDragStart={dragged === undefined || onDragStart === undefined ? undefined : (event) => onDragStart(event, dragged)}
      onDragEnd={dragged === undefined ? undefined : onDragEnd}
      onKeyDown={(event) => stepByKey(event, onStep)}
      className={cn(
        'flex items-center gap-1 rounded-sm px-1 py-0.5 text-left text-xs',
        selected ? 'outline-2 outline-ring' : 'hover:outline-1 hover:outline-border',
        className,
      )}
    >
      {dragged === undefined || !grip ? null : (
        <span aria-hidden="true" title="Drag" className="cursor-grab text-muted-foreground">
          {'\u283f'}
        </span>
      )}
      {children}
    </button>
  )
}
