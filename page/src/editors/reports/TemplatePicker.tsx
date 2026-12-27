import { useId, useState } from 'react'
import { api } from '@/api/client'
import { useReportTemplates, useReportWrite } from '@/api/queries'
import type { HydratedReport, ReportDocument, ReportWritten, TakenTemplate, TemplateSummary } from '@/api/types'
import { Button } from '@/components/ui/button'
import { useUndo } from '@/editors/reports/undo'
import { TemplateSectionsDialog } from '@/editors/reports/TemplateSectionsDialog'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { useIdentity } from '@/window/identity'

const SELECT = 'h-7 min-w-0 truncate rounded-md border bg-background pl-1 pr-6 text-sm'

function namedWithLook(one: Pick<TemplateSummary, 'name' | 'look'>): string {
  return one.name + ' (' + one.look + ')'
}

function statesSomething(report: HydratedReport): boolean {
  return report.document.look !== null || Object.values(report.document.settings).some((value) => value !== null)
}

function laterRevision(listing: TemplateSummary[], held: TakenTemplate): number | null {
  const later = listing.find((one) => one.id === held.id && one.revision > held.revision)
  return later === undefined ? null : later.revision
}

function TemplateChoice({
  templates,
  chosen,
  disabled,
  onChoose,
  onTake,
}: {
  templates: TemplateSummary[]
  chosen: TemplateSummary | undefined
  disabled: boolean
  onChoose: (id: string) => void
  onTake: (one: TemplateSummary) => void
}) {
  const id = useId()
  return (
    <div className="grid grid-cols-[120px_minmax(0,1fr)] items-center gap-2 text-sm">
      <label htmlFor={id} className="text-muted-foreground">
        Template
      </label>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <select
          id={id}
          className={SELECT}
          value={chosen === undefined ? '' : chosen.id}
          onChange={(event) => onChoose(event.target.value)}
        >
          {templates.map((one) => (
            <option key={one.id} value={one.id}>
              {namedWithLook(one)}
            </option>
          ))}
        </select>
        <Button
          type="button"
          size="sm"
          disabled={chosen === undefined || disabled}
          onClick={() => {
            if (chosen !== undefined) onTake(chosen)
          }}
        >
          Take it
        </Button>
      </div>
    </div>
  )
}

/** The template a report holds or takes, its revision, and every taking offered with Undo. */
export function TemplatePicker({ report }: { report: HydratedReport }) {
  const { actor, unnamed } = useIdentity()
  const undo = useUndo()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const reading = useReportTemplates()
  const [choosing, setChoosing] = useState(false)
  const [chosen, setChosen] = useState('')
  const templates = (reading.data?.value ?? []).filter((one) => !one.retired)
  const take = (template: string, said: string) =>
    write
      .mutateAsync(() => api.updateReport(report.document.id, { actor, base: report.seq, template }))
      .then(
        (written) => {
          setChoosing(false)
          undo(report.document.id, { base: written.logged.seq, seq: written.logged.seq - 1 }, said)
        },
        () => undefined,
      )
  const held = report.document.template
  const refused = write.error === null ? null : <p role="alert" className="text-xs text-destructive">{write.error.message}</p>
  const failure = reading.error === null ? null : <p role="alert" className="text-xs text-destructive">{reading.error.message}</p>
  const loading = reading.data === undefined && reading.error === null
  const clears = statesSomething(report)
  const clearsLine = <p className="text-xs text-muted-foreground">Taking it clears the look and the settings this report states.</p>
  if (held === null) {
    const selected = templates.find((one) => one.id === chosen) ?? templates[0]
    return (
      <div className="flex min-w-0 flex-col gap-2">
        {failure}
        {loading ? <p className="text-xs text-muted-foreground">Loading…</p> : null}
        {reading.error === null && reading.data !== undefined && templates.length === 0 ? (
          <p className="flex flex-wrap items-baseline gap-2 text-xs text-muted-foreground">
            <span>No template is kept yet</span>
            <AppLink to={paths.templates()} className="underline">
              Report templates…
            </AppLink>
          </p>
        ) : null}
        {templates.length === 0 ? null : (
          <>
            {clears ? clearsLine : null}
            <TemplateChoice
              templates={templates}
              chosen={selected}
              disabled={write.isPending || unnamed}
              onChoose={setChosen}
              onTake={(one) => void take(one.id, 'Took the template ' + one.name)}
            />
          </>
        )}
        {refused}
      </div>
    )
  }
  const later = laterRevision(templates, held)
  const others = templates.filter((one) => one.id !== held.id)
  const another = others.find((one) => one.id === chosen) ?? others[0]
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-baseline gap-2 text-sm">
        <AppLink to={paths.template(held.id)} className="font-medium text-accent hover:underline">
          {held.name}
        </AppLink>
        <span className="text-muted-foreground">{'revision ' + held.revision}</span>
      </div>
      {failure}
      {loading ? <p className="text-xs text-muted-foreground">Loading…</p> : null}
      {clears && later !== null ? clearsLine : null}
      <div className="flex flex-wrap items-center gap-2">
        {later === null ? null : (
          <Button
            type="button"
            size="sm"
            disabled={write.isPending || unnamed}
            onClick={() => void take(held.id, 'Took the template ' + held.name)}
          >
            {'Take revision ' + later}
          </Button>
        )}
        {others.length === 0 ? null : (
          <Button type="button" size="sm" variant="outline" onClick={() => setChoosing(true)}>
            Take another…
          </Button>
        )}
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={write.isPending || unnamed}
          onClick={() => void take('', 'Took the template off')}
        >
          Take it off
        </Button>
        <TemplateSectionsDialog report={report} template={held} />
      </div>
      {choosing && others.length > 0 ? (
        <>
          {clears && later === null ? clearsLine : null}
          <TemplateChoice
            templates={others}
            chosen={another}
            disabled={write.isPending || unnamed}
            onChoose={setChosen}
            onTake={(one) => void take(one.id, 'Took the template ' + one.name)}
          />
        </>
      ) : null}
      {refused}
    </div>
  )
}
