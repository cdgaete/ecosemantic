import { formatAgo } from '@/lib/format'

export function When({ instant }: { instant: string }) {
  return (
    <time dateTime={instant} title={instant}>
      {formatAgo(instant)}
    </time>
  )
}
