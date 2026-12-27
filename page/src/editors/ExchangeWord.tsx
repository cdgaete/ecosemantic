import type { Exchange } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { exchangeWord } from './exchangeColumns'

export function ExchangeWord({ exchange, compact = false }: { exchange: Pick<Exchange, 'type'> & { avoided?: boolean }; compact?: boolean }) {
  const word = exchangeWord(exchange)
  if (word === null) return null
  if (compact) {
    return (
      <span title={word.full} className="shrink-0 text-muted-foreground">
        <span aria-hidden="true">{word.compact}</span>
        <span className="sr-only">{word.full}</span>
      </span>
    )
  }
  return (
    <Badge variant="outline" className="shrink-0 px-1.5 py-0 text-xs leading-4">
      {word.full}
    </Badge>
  )
}
