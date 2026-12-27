import { api } from '@/api/client'
import { useReportWrite } from '@/api/queries'
import type { HydratedReport, HydratedSection, ReportDocument, ReportWritten } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDraft } from '@/editors/reports/drafts'
import { sectionName } from '@/editors/reports/sections'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { useUndo } from '@/editors/reports/undo'
import { said } from '@/lib/format'
import { useIdentity } from '@/window/identity'

const ROW = 'grid grid-cols-[88px_minmax(0,1fr)] items-center gap-2 text-sm'

/**
 * The settings of one section, over the version on screen: its title and its description applied as
 * one write, and the write that removes the section and every block it holds, offering *Undo*.
 */
export function SectionSettings({ report, section }: { report: HydratedReport; section: HydratedSection }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const undo = useUndo()
  const draft = useDraft({ title: section.title, description: section.description }, report.seq)
  const opening = section.number === null
  const name = opening ? 'the opening ' + section.title : 'section ' + sectionName(section)
  const apply = () =>
    write.mutate(() =>
      api.changeReportGroup(report.document.id, section.id, {
        actor,
        base: report.seq,
        title: draft.draft.title,
        description: draft.draft.description,
      }),
    )
  const remove = () =>
    write
      .mutateAsync(() => api.removeReportGroup(report.document.id, section.id, { actor, base: report.seq }))
      .then(
        (written) =>
          undo(
            report.document.id,
            { base: written.logged.seq, seq: written.logged.seq - 1 },
            'Removed ' + name + ' and its ' + said(section.items.length, 'block', 'blocks'),
          ),
        () => undefined,
      )
  return (
    <section aria-label="Settings" className="flex min-w-0 flex-col gap-2">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{opening ? 'Opening' : 'Section ' + sectionName(section)}</p>
      {draft.moved === null ? null : <MovedNotice what="section" onKeep={draft.keepMine} onTake={draft.takeCurrent} />}
      <div className={ROW}>
        <span className="text-muted-foreground">Title</span>
        <Input aria-label="Title of the section" className="h-7" value={draft.draft.title} onChange={(event) => draft.set({ title: event.target.value })} />
      </div>
      <div className={ROW}>
        <span className="text-muted-foreground">Description</span>
        <Input
          aria-label="Description of the section"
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
        <Button type="button" size="sm" variant="outline" onClick={() => void remove()} disabled={write.isPending || unnamed}>
          Remove
        </Button>
      </div>
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
    </section>
  )
}
