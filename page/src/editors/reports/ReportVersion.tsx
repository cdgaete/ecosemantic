import { useParams } from 'react-router-dom'
import { useReport, useReportVersion, useRestoreReport } from '@/api/queries'
import { Button } from '@/components/ui/button'
import { formatAgo } from '@/lib/format'
import { paths, useGo } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { EditorHeader } from '@/window/EditorHeader'
import { useIdentity } from '@/window/identity'
import { ProfileLink } from '@/window/Profile'
import { Section } from '@/window/Section'
import { ReportBody } from './blocks'

/** The seq a route names, or null for anything but a whole number of 1 or more. */
function whole(seq: string): number | null {
  if (!/^\d+$/.test(seq)) return null
  const number = Number(seq)
  return number >= 1 ? number : null
}

export function ReportVersion() {
  const { id = '', seq = '' } = useParams()
  const version = whole(seq)
  if (version === null) return <NoVersion id={id} seq={seq} />
  return <VersionRead id={id} seq={version} />
}

function NoVersion({ id, seq }: { id: string; seq: string }) {
  return (
    <>
      <EditorHeader icon="result" page="Report version" entity={id} />
      <Section title="Version" sectionKey={'report-version:' + id + ':' + seq}>
        <p>{'No version ' + seq + ' of this report'}</p>
      </Section>
    </>
  )
}

function VersionRead({ id, seq }: { id: string; seq: number }) {
  const held = useReportVersion(id, seq)
  const current = useReport(id)
  const restore = useRestoreReport()
  const go = useGo()
  const { actor, unnamed } = useIdentity()
  const version = held.data?.value
  const last = current.data?.value.seq
  if (version === undefined || last === undefined) {
    const failure = held.error?.message ?? current.error?.message ?? null
    return (
      <>
        <EditorHeader icon="result" page="Report version" entity={id} />
        <Section title="Version" sectionKey={'report-version:' + id + ':' + seq}>
          {failure === null ? <p className="text-muted-foreground">Loading…</p> : <p className="text-destructive">{failure}</p>}
        </Section>
      </>
    )
  }
  const entry = version.log.find((one) => one.seq === seq) ?? null
  return (
    <>
      <EditorHeader icon="result" page="Report version" entity={version.document.title} />
      <div className="border-b border-warning bg-warning/10 px-4 py-2 text-xs text-warning">
        <div className="flex flex-wrap items-baseline gap-2">
          <span className="font-semibold">{'Viewing version ' + seq + ' of ' + last}</span>
          {entry === null ? null : (
            <>
              <span>{entry.actor.name ?? entry.actor.kind}</span>
              <time dateTime={entry.timestamp} title={entry.timestamp}>
                {formatAgo(entry.timestamp)}
              </time>
            </>
          )}
          <span className="ml-auto flex flex-wrap items-baseline gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={unnamed || restore.isPending}
              onClick={() => restore.mutate({ id, body: { actor, base: last, seq } }, { onSuccess: () => go(paths.report(id)) })}
            >
              Restore this version
            </Button>
            <AppLink to={paths.report(id)} className="hover:underline">
              Back to the current one
            </AppLink>
          </span>
        </div>
        {unnamed ? (
          <p className="pt-1">
            Add your name in <ProfileLink /> to restore this version.
          </p>
        ) : null}
        {restore.error ? <p className="pt-1 text-destructive">{restore.error.message}</p> : null}
      </div>
      <ReportBody report={version} />
    </>
  )
}
