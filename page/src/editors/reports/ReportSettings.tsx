import { api } from '@/api/client'
import { useReportWrite } from '@/api/queries'
import type { HydratedReport, ReportDocument, ReportWritten } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDraft } from '@/editors/reports/drafts'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { useIdentity } from '@/window/identity'

const ROW = 'grid grid-cols-[88px_minmax(0,1fr)] items-center gap-2 text-sm'

/** The settings of the report itself, over the version on screen: its title and its description applied as one write. */
export function ReportSettings({ report }: { report: HydratedReport }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const draft = useDraft({ title: report.document.title, description: report.document.description }, report.seq)
  const apply = () =>
    write.mutate(() =>
      api.updateReport(report.document.id, {
        actor,
        base: report.seq,
        title: draft.draft.title,
        description: draft.draft.description,
      }),
    )
  return (
    <section aria-label="Settings" className="flex min-w-0 flex-col gap-2">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Report</p>
      {draft.moved === null ? null : <MovedNotice what="report" onKeep={draft.keepMine} onTake={draft.takeCurrent} />}
      <div className={ROW}>
        <span className="text-muted-foreground">Title</span>
        <Input aria-label="Title of the report" className="h-7" value={draft.draft.title} onChange={(event) => draft.set({ title: event.target.value })} />
      </div>
      <div className={ROW}>
        <span className="text-muted-foreground">Description</span>
        <Input
          aria-label="Description of the report"
          className="h-7"
          value={draft.draft.description}
          onChange={(event) => draft.set({ description: event.target.value })}
        />
      </div>
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button
          type="button"
          size="sm"
          onClick={apply}
          disabled={write.isPending || unnamed || draft.moved !== null || draft.draft.title.trim() === ''}
        >
          Apply
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={draft.reset}>
          Reset
        </Button>
      </div>
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
    </section>
  )
}
