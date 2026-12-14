import type { Change, LogEntry } from '@/api/types'
import { said } from '@/lib/format'

export type DigestKey = 'processes' | 'exchanges' | 'parameters' | 'cases' | 'scenarios' | 'edits' | 'deletions'
export type DigestFilter = DigestKey | 'failed'

export function counts(change: Change, key: DigestKey): boolean {
  if (key === 'processes') return change.op === 'add' && change.entity === 'process'
  if (key === 'exchanges') return change.op === 'add' && change.entity === 'exchange'
  if (key === 'parameters') return change.op === 'add' && change.entity === 'parameter'
  if (key === 'cases') return change.op === 'add' && change.entity === 'case'
  if (key === 'scenarios') return change.op === 'add' && change.entity === 'scenario'
  if (key === 'edits') return change.op === 'update'
  return change.op === 'delete'
}

export function holds(entry: LogEntry, key: DigestKey): boolean {
  return entry.changes.some((change) => counts(change, key))
}

export function digestOf(entries: LogEntry[]): Record<DigestKey, number> {
  const changes = entries.flatMap((entry) => entry.changes)
  const of = (key: DigestKey) => changes.filter((change) => counts(change, key)).length
  return {
    processes: of('processes'),
    exchanges: of('exchanges'),
    parameters: of('parameters'),
    cases: of('cases'),
    scenarios: of('scenarios'),
    edits: of('edits'),
    deletions: of('deletions'),
  }
}

export function digestPhrases(digest: Record<DigestKey, number>): { key: DigestKey; text: string }[] {
  return [
    { key: 'processes', text: said(digest.processes, 'process added', 'processes added') },
    { key: 'exchanges', text: said(digest.exchanges, 'exchange added', 'exchanges added') },
    { key: 'parameters', text: said(digest.parameters, 'parameter added', 'parameters added') },
    { key: 'cases', text: said(digest.cases, 'case added', 'cases added') },
    { key: 'scenarios', text: said(digest.scenarios, 'scenario added', 'scenarios added') },
    { key: 'edits', text: said(digest.edits, 'edit', 'edits') },
    { key: 'deletions', text: said(digest.deletions, 'deletion', 'deletions') },
  ]
}
