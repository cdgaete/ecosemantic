import { Button } from '@/components/ui/button'

const NOTICE = 'flex min-w-0 flex-col gap-1 rounded-sm border p-1 text-xs'

/** The choice a draft offers when another write changed what it holds: the person's own, or the version on screen. */
export function MovedNotice({ what, onKeep, onTake }: { what: string; onKeep: () => void; onTake: () => void }) {
  return (
    <div className={NOTICE}>
      <span className="text-warning">{'This ' + what + ' changed while you edited it'}</span>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" variant="outline" onClick={onKeep}>
          Keep mine
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onTake}>
          Take the current one
        </Button>
      </div>
    </div>
  )
}

/**
 * What a block another write removed offers: the draft placed again under its own id where it stood,
 * or dropped, and *Discard* alone where the section it stood in stands no more.
 */
export function RemovedNotice({ place, discard }: { place: (() => void) | null; discard: () => void }) {
  return (
    <div className={NOTICE}>
      <span className="text-warning">This block was removed while you edited it</span>
      {place === null ? <span className="text-muted-foreground">Its section was removed</span> : null}
      <div className="flex flex-wrap items-center gap-2">
        {place === null ? null : (
          <Button type="button" size="sm" variant="outline" onClick={place}>
            Place mine again
          </Button>
        )}
        <Button type="button" size="sm" variant="outline" onClick={discard}>
          Discard
        </Button>
      </div>
    </div>
  )
}
