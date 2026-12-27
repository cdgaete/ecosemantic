import { useState } from 'react'
import { api } from '@/api/client'
import { useCreateReport, useDeletedReports, useReportTemplates, useReportWrite, useReports, useRestoreReport } from '@/api/queries'
import type { ListedReport, ReportSummary } from '@/api/types'
import { useUndo, type Undo } from '@/editors/reports/undo'
import { Button } from '@/components/ui/button'
import { formatAgo, said, shortHash } from '@/lib/format'
import { paths, useGo } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { ConfirmRemove } from '@/window/ConfirmRemove'
import { MovedMark } from '@/window/Badges'
import { EditorHeader } from '@/window/EditorHeader'
import { useIdentity } from '@/window/identity'
import { ProfileLink } from '@/window/Profile'
import { Section } from '@/window/Section'

function ReportRow({ report, undo }: { report: ListedReport; undo: Undo }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportSummary>(report.id)
  const remove = () =>
    write
      .mutateAsync(() => api.deleteReport(report.id, { actor, base: report.seq }))
      .then(
        (summary) => undo(report.id, { base: summary.seq }, 'Removed the report ' + report.title),
        () => undefined,
      )
  return (
    <li className="border-b py-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <AppLink to={paths.report(report.id)} className="font-medium text-accent hover:underline">
          {report.title}
        </AppLink>
        <MovedMark moved={report.moved} />
        <time dateTime={report.updated_at} title={report.updated_at} className="text-muted-foreground">
          {formatAgo(report.updated_at)}
        </time>
        <span className="ml-auto flex items-baseline gap-2">
          <span className="text-xs text-muted-foreground">seq {report.seq}</span>
          <button type="button" className="text-xs disabled:opacity-50" disabled={write.isPending || unnamed} onClick={remove}>
            Remove the report
          </button>
        </span>
      </div>
      <p className="text-muted-foreground">
        {said(report.block_count, 'block', 'blocks')} in {said(report.groups.length, 'group', 'groups')} · written by{' '}
        {report.updated_by.name ?? report.updated_by.kind}
      </p>
      <p className="flex flex-wrap gap-x-2 text-xs text-muted-foreground">
        <span className="[overflow-wrap:anywhere]">{shortHash(report.id)}</span>
        {report.sources.map((source) => (
          <span key={source.alias}>{source.alias}</span>
        ))}
      </p>
      {write.error ? <p className="text-xs text-destructive">{write.error.message}</p> : null}
    </li>
  )
}

function NewReport() {
  const go = useGo()
  const { actor, unnamed } = useIdentity()
  const create = useCreateReport()
  const held = useReportTemplates()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [template, setTemplate] = useState('')
  const templates = held.data?.value ?? []
  const chosen = templates.some((one) => one.id === template) ? template : ''
  const submit = () =>
    create.mutate(chosen === '' ? { actor, title, description } : { actor, title, description, template: chosen }, {
      onSuccess: (written) => go(paths.reportEdit(written.value.id)),
    })
  return (
    <form
      className="grid max-w-xl grid-cols-[110px_minmax(0,1fr)] items-center gap-2 pb-3 text-sm"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <label htmlFor="report-title">Title</label>
      <input
        id="report-title"
        className="rounded-sm border bg-background px-1.5 py-0.5"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        required
      />
      <label htmlFor="report-description">Description</label>
      <input
        id="report-description"
        className="rounded-sm border bg-background px-1.5 py-0.5"
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
      {templates.length === 0 ? null : (
        <>
          <label htmlFor="report-template">Template</label>
          <select
            id="report-template"
            className="rounded-sm border bg-background px-1.5 py-0.5"
            value={chosen}
            onChange={(e) => setTemplate(e.target.value)}
          >
            <option value="">None</option>
            {templates.map((one) => (
              <option key={one.id} value={one.id}>
                {one.name}
              </option>
            ))}
          </select>
        </>
      )}
      <span />
      <span className="flex items-center gap-3">
        <Button type="submit" size="sm" disabled={create.isPending || unnamed}>
          New report
        </Button>
        <span className="text-xs text-muted-foreground">
          {unnamed ? (
            <>
              Add your name in <ProfileLink /> to compose reports.
            </>
          ) : (
            'A report pins the product systems it reads, and the page adds its sources, groups and blocks.'
          )}
        </span>
      </span>
      {held.error ? <p role="alert" className="col-span-2 text-destructive">{held.error.message}</p> : null}
      {create.error ? <p className="col-span-2 text-destructive">{create.error.message}</p> : null}
    </form>
  )
}

function DeletedRow({ report }: { report: ReportSummary }) {
  const { actor, unnamed } = useIdentity()
  const restore = useRestoreReport()
  const write = useReportWrite<ReportSummary>(report.id)
  const remove = () => write.mutate(() => api.deleteReport(report.id, { actor, base: report.seq, for_good: true }))
  return (
    <li className="border-b py-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="font-medium">{report.title}</span>
        <span className="text-muted-foreground">
          {`deleted ${formatAgo(report.updated_at)} by ${report.updated_by.name ?? report.updated_by.kind}`}
        </span>
        <span className="ml-auto flex items-baseline gap-2">
          <Button size="sm" variant="outline" disabled={unnamed || restore.isPending} onClick={() => restore.mutate({ id: report.id, body: { actor, base: report.seq } })}>
            Restore
          </Button>
          <ConfirmRemove
            label="Delete for good"
            title={`Delete the report ${report.title} for good? Its versions go with it.`}
            disabled={write.isPending || unnamed}
            remove={remove}
          />
        </span>
      </div>
      {restore.error ? <p className="text-xs text-destructive">{restore.error.message}</p> : null}
      {write.error ? <p className="text-xs text-destructive">{write.error.message}</p> : null}
    </li>
  )
}

function DeletedReports() {
  const read = useDeletedReports()
  const listed = read.data?.value ?? []
  if (listed.length === 0) return null
  return (
    <Section title="Deleted reports" sectionKey="reports-deleted">
      {read.error ? <p className="text-destructive">{read.error.message}</p> : null}
      <ul className="text-[12.5px]">
        {listed.map((report) => (
          <DeletedRow key={report.id} report={report} />
        ))}
      </ul>
    </Section>
  )
}

export function ReportsList() {
  const read = useReports()
  const undo = useUndo()
  const listed = read.data?.value ?? []
  return (
    <>
      <EditorHeader icon="log" page="Reports" entity={said(listed.length, 'report', 'reports')} />
      <Section title="Reports" sectionKey="reports">
        <NewReport />
        {read.error ? <p className="text-destructive">{read.error.message}</p> : null}
        {!read.data && !read.error ? <p className="text-muted-foreground">Loading…</p> : null}
        {read.data && listed.length === 0 ? (
          <p className="text-muted-foreground">No report is held yet. Name a report above, or ask the agent to compose one.</p>
        ) : null}
        <ul className="text-[12.5px]">
          {listed.map((report) => (
            <ReportRow key={report.id} report={report} undo={undo} />
          ))}
        </ul>
      </Section>
      <DeletedReports />
    </>
  )
}

