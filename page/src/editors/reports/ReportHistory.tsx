import { useState, type ReactNode } from 'react'
import { useParams } from 'react-router-dom'
import { useReport, useRestoreReport } from '@/api/queries'
import type { Actor, Person, ReportLogEntry } from '@/api/types'
import { Button } from '@/components/ui/button'
import { formatAgo } from '@/lib/format'
import { paths, useGo } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { EditorHeader } from '@/window/EditorHeader'
import { useIdentity } from '@/window/identity'
import { ProfileLink } from '@/window/Profile'
import { Section } from '@/window/Section'

function samePerson(one: Person | null | undefined, other: Person | null | undefined): boolean {
  const left = one ?? null
  const right = other ?? null
  if (left === null || right === null) return left === right
  return left.id === right.id && left.name === right.name
}

/** Whether two writes were made by the same actor, on behalf of the same person. */
function sameActor(one: Actor, other: Actor): boolean {
  return one.kind === other.kind && one.id === other.id && one.name === other.name && samePerson(one.on_behalf_of, other.on_behalf_of)
}

function runsOf(entries: ReportLogEntry[]): ReportLogEntry[][] {
  const runs: ReportLogEntry[][] = []
  for (const entry of entries) {
    const last = runs.at(-1)
    if (last !== undefined && sameActor(last[0].actor, entry.actor)) last.push(entry)
    else runs.push([entry])
  }
  return runs
}

function Line({ entry, controls }: { entry: ReportLogEntry; controls?: ReactNode }) {
  return (
    <li className="border-b py-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="font-medium">{entry.actor.name ?? entry.actor.kind}</span>
        <span className="text-xs tabular-nums text-muted-foreground">seq {entry.seq}</span>
        <time dateTime={entry.timestamp} title={entry.timestamp} className="text-muted-foreground">
          {formatAgo(entry.timestamp)}
        </time>
        {controls === undefined ? null : <span className="ml-auto flex items-baseline gap-2 text-xs">{controls}</span>}
      </div>
      <p className="break-words">{entry.message}</p>
    </li>
  )
}

/** Every write of a report, newest first, each opening its version or restoring it as the next write. */
export function ReportHistory() {
  const { id = '' } = useParams()
  const read = useReport(id)
  const restore = useRestoreReport()
  const go = useGo()
  const { actor, unnamed } = useIdentity()
  const [open, setOpen] = useState<number[]>([])
  const report = read.data?.value
  if (report === undefined) {
    return (
      <>
        <EditorHeader icon="log" page="Report history" entity={id} />
        <Section title="Writes" sectionKey={'report-history:' + id}>
          {read.error ? <p className="text-destructive">{read.error.message}</p> : <p className="text-muted-foreground">Loading…</p>}
        </Section>
      </>
    )
  }
  const newest = report.log.at(-1)
  const runs = runsOf(report.log.slice(0, -1).reverse())
  const restoreAt = (seq: number) => restore.mutate({ id, body: { actor, base: report.seq, seq } }, { onSuccess: () => go(paths.report(id)) })
  const controls = (entry: ReportLogEntry) => (
    <>
      <AppLink to={paths.reportVersion(id, entry.seq)} className="hover:underline">
        View
      </AppLink>
      <Button size="sm" variant="outline" disabled={unnamed || restore.isPending} onClick={() => restoreAt(entry.seq)}>
        Restore
      </Button>
    </>
  )
  return (
    <>
      <EditorHeader icon="log" page="Report history" entity={report.document.title} />
      <Section title="Writes" sectionKey={'report-history:' + id}>
        {restore.error ? <p className="pb-2 text-destructive">{restore.error.message}</p> : null}
        {unnamed ? (
          <p className="pb-2 text-xs text-muted-foreground">
            Add your name in <ProfileLink /> to restore a version.
          </p>
        ) : null}
        <ul>
          {newest === undefined ? null : <Line entry={newest} />}
          {runs.map((run) => {
            const seq = run[0].seq
            if (run.length < 3) return run.map((entry) => <Line key={entry.seq} entry={entry} controls={controls(entry)} />)
            const expanded = open.includes(seq)
            return (
              <li key={seq} className="border-b py-2">
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="font-medium">{run[0].actor.name ?? run[0].actor.kind} made {run.length} changes</span>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setOpen(expanded ? open.filter((held) => held !== seq) : [...open, seq])}
                  >
                    {expanded ? 'Collapse' : 'Expand'}
                  </Button>
                </div>
                {expanded ? (
                  <ul className="pl-3">
                    {run.map((entry) => (
                      <Line key={entry.seq} entry={entry} controls={controls(entry)} />
                    ))}
                  </ul>
                ) : null}
              </li>
            )
          })}
        </ul>
      </Section>
    </>
  )
}
