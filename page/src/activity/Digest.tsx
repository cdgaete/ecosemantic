import type { LogEntry } from '@/api/types'
import { said } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'
import { ValidationBadge } from '@/window/Badges'
import { digestOf, digestPhrases, type DigestFilter, type DigestKey } from './digest'

const ALWAYS_SHOWN: ReadonlySet<DigestKey> = new Set(['processes', 'exchanges', 'edits', 'deletions'])

interface DigestProps {
  systemId: string
  since: number
  latest: number
  fresh: LogEntry[]
  failed: number
  filter: DigestFilter | null
  onFilter: (filter: DigestFilter | null) => void
}

export function Digest({ systemId, since, latest, fresh, failed, filter, onFilter }: DigestProps) {
  const markSeen = useUi((s) => s.markSeen)
  if (fresh.length === 0) return <p className="px-4 pt-2 text-xs text-muted-foreground">Nothing new since #{since}.</p>
  const digest = digestOf(fresh)
  const items: [DigestFilter, string][] = [
    ...digestPhrases(digest)
      .filter(({ key }) => ALWAYS_SHOWN.has(key) || digest[key] > 0 || filter === key)
      .map(({ key, text }): [DigestFilter, string] => [key, text]),
    ['failed', said(failed, 'failed call', 'failed calls')],
  ]
  return (
    <div aria-label="Since the entry last seen" className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-4 py-2 text-xs">
      <span className="font-medium">Since #{since}</span>
      {items.map(([key, label]) => (
        <button key={key} type="button" aria-pressed={filter === key} className={cn('hover:underline', filter === key && 'font-semibold underline', key === 'failed' && failed > 0 && 'text-destructive')} onClick={() => onFilter(filter === key ? null : key)}>
          {label}
        </button>
      ))}
      <ValidationBadge id={systemId} />
      <button type="button" className="ml-auto text-accent hover:underline" onClick={() => markSeen(systemId, latest)}>
        Mark as seen
      </button>
    </div>
  )
}
