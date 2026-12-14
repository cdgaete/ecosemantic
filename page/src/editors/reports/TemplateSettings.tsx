import { api } from '@/api/client'
import { useReportWrite } from '@/api/queries'
import type { HydratedReport, ReportCover, ReportDocument, ReportWritten } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDraft } from '@/editors/reports/drafts'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { useIdentity } from '@/window/identity'

const ROW = 'grid grid-cols-[88px_minmax(0,1fr)] items-center gap-2 text-sm'
const PICKER = 'h-7 w-full min-w-0 rounded-md border bg-background px-1 text-sm'

interface Template { look: string; client: string; author: string; version: string; date: string }

function templateOf(report: HydratedReport): Template {
  const { client, author, version, date } = report.document.cover
  return { look: report.document.look, client, author, version, date }
}

/** The look a report prints in and the cover its PDF holds, applied as one write. */
export function TemplateSettings({ report }: { report: HydratedReport }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const draft = useDraft<Template>(templateOf(report), report.seq)
  const looks = report.look.held ? report.look.looks : [report.look.name, ...report.look.looks]
  const cover: ReportCover = {
    client: draft.draft.client,
    author: draft.draft.author,
    version: draft.draft.version,
    date: draft.draft.date,
  }
  const apply = () =>
    write.mutate(() =>
      api.updateReport(report.document.id, { actor, base: report.seq, look: draft.draft.look, cover }),
    )
  return (
    <section aria-label="Template" className="flex min-w-0 flex-col gap-2">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Template</p>
      {draft.moved === null ? null : <MovedNotice what="template" onKeep={draft.keepMine} onTake={draft.takeCurrent} />}
      <label className={ROW}>
        <span className="text-muted-foreground">Look</span>
        <select className={PICKER} value={draft.draft.look} onChange={(event) => draft.set({ look: event.target.value })}>
          {looks.map((name) => (
            <option key={name} value={name}>
              {name === report.look.name && !report.look.held ? name + ' (not held)' : name}
            </option>
          ))}
        </select>
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Client</span>
        <Input className="h-7" value={draft.draft.client} onChange={(event) => draft.set({ client: event.target.value })} />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Author</span>
        <Input className="h-7" value={draft.draft.author} onChange={(event) => draft.set({ author: event.target.value })} />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Version</span>
        <Input className="h-7" value={draft.draft.version} onChange={(event) => draft.set({ version: event.target.value })} />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Date</span>
        <Input className="h-7" value={draft.draft.date} onChange={(event) => draft.set({ date: event.target.value })} />
      </label>
      <p className="text-xs text-muted-foreground">
        <AppLink to={paths.brand()} className="underline">
          Set the brand…
        </AppLink>
      </p>
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button type="button" size="sm" onClick={apply} disabled={write.isPending || unnamed || draft.moved !== null}>
          Apply
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={draft.reset}>
          Reset
        </Button>
      </div>
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
      {unnamed ? <p className="text-xs text-muted-foreground">Add your name to the page to change a report.</p> : null}
    </section>
  )
}

