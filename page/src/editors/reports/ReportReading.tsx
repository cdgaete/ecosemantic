import { useEffect } from 'react'
import { useLocation, useParams } from 'react-router-dom'
import { ApiError, api } from '@/api/client'
import { useDeletedReports, useReport } from '@/api/queries'
import type { HydratedReport, HydratedSource, ReportCheck, ReportFormat } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { DeletedReport, ReportBody } from '@/editors/reports/blocks'
import { sectionName } from '@/editors/reports/sections'
import { paths } from '@/lib/paths'
import { sourceLeftOut } from '@/lib/format'
import { AppLink } from '@/lib/router'
import { useMinWidth } from '@/window/useMinWidth'

const WIDE = 1024

function sourceLine(source: HydratedSource): string {
  const parts = [source.label + ' · ' + source.short_hash]
  const leftOut = sourceLeftOut(source)
  if (leftOut.length > 0) parts.push('without ' + leftOut.join(', '))
  return parts.join(' · ')
}

const EXPORTS: { format: ReportFormat; label: string }[] = [
  { format: 'pdf', label: 'PDF' },
  { format: 'xlsx', label: 'Excel' },
  { format: 'json', label: 'JSON' },
]

function GateChip({ check }: { check: ReportCheck }) {
  return <Badge variant={check.passed ? 'success' : 'destructive'}>{check.passed ? 'passes' : 'fails'}</Badge>
}

function Draft({ id, report }: { id: string; report: HydratedReport }) {
  const draft = report.draft
  if (draft === null) return null
  const open = draft.groups.length === 1
  return (
    <div className="flex flex-col gap-1 border-b border-warning bg-warning/10 px-4 py-2 text-xs text-warning">
      <p className="font-semibold">{draft.heading}</p>
      {draft.groups.length === 0 ? null : (
        <div className="flex flex-col gap-0.5">
          {draft.groups.map((group) => (
            <details key={group.text} open={open} className="min-w-0">
              <summary className="cursor-pointer font-medium">
                {group.text} <span className="font-normal">{group.count}</span>
              </summary>
              <ul className="flex flex-col gap-0.5 pl-4">
                {group.parts.map((part) => (
                  <li key={group.text + ':' + part.section_id + ':' + part.block_id}>
                    <AppLink to={paths.reportSection(id, part.section_id)} className="hover:underline">
                      {part.name}
                    </AppLink>
                    {part.reason === null ? null : <span className="text-muted-foreground"> {part.reason}</span>}
                  </li>
                ))}
              </ul>
            </details>
          ))}
        </div>
      )}
    </div>
  )
}

function Contents({ id, report }: { id: string; report: HydratedReport }) {
  return (
    <div className="flex flex-col gap-3 text-xs">
      <div className="flex flex-col gap-0.5">
        <p className="font-semibold">{report.words.contents}</p>
        {report.sections.map((section) => (
          <AppLink key={section.id} to={paths.reportSection(id, section.id)} className="truncate hover:underline">
            {sectionName(section)}
          </AppLink>
        ))}
      </div>
      <div className="flex flex-col gap-0.5">
        <p className="font-semibold">{report.words.sources}</p>
        {report.sources.map((source) => (
          <span key={source.alias} className="truncate">{sourceLine(source)}</span>
        ))}
      </div>
    </div>
  )
}

function ReadingBar({ id, report }: { id: string; report: HydratedReport }) {
  const check = report.check
  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2 text-xs">
      <AppLink to={paths.reports()} className="text-muted-foreground hover:underline">
        Reports ›
      </AppLink>
      <span className="font-semibold">{report.document.title}</span>
      <GateChip check={check} />
      <Badge variant="outline">{check.sources_current + ' of ' + check.sources.length + ' sources at their current version'}</Badge>
      {report.look.held ? null : <Badge variant="destructive">{'look ' + report.look.name + ' is not held'}</Badge>}
      {check.open.length === 0 ? null : (
        <div className="flex w-full flex-col gap-0.5 text-warning">
          <p className="font-semibold">Open points</p>
          <ul aria-label="Open points" className="flex list-disc flex-col gap-0.5 pl-4">
            {check.open.map((point) => (
              <li key={point.alias + ':' + (point.block_id ?? '') + ':' + point.text}>{point.text}</li>
            ))}
          </ul>
        </div>
      )}
      <span className="ml-auto flex items-center gap-2">
        <AppLink to={paths.reportHistory(id)} className="hover:underline">
          History
        </AppLink>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="sm" variant="outline">
              Export
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            {EXPORTS.map((one) => (
              <DropdownMenuItem key={one.format} asChild>
                <a href={api.reportExportUrl(id, one.format)}>{one.label}</a>
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
        <AppLink to={paths.reportEdit(id)} className="rounded-sm border px-2 py-0.5 hover:underline">
          Edit
        </AppLink>
      </span>
    </div>
  )
}

function HeldReport({ id, report }: { id: string; report: HydratedReport }) {
  const wide = useMinWidth(WIDE)
  return (
    <>
      <ReadingBar id={id} report={report} />
      <Draft id={id} report={report} />
      <div className={wide ? 'grid gap-4 grid-cols-[190px_minmax(0,1fr)]' : 'flex flex-col gap-3'}>
        {wide ? (
          <nav aria-label={report.words.contents} className="sticky top-0 self-start max-h-screen overflow-y-auto border-r py-3 pl-4 pr-2">
            <Contents id={id} report={report} />
          </nav>
        ) : (
          <Collapsible defaultOpen={false}>
            <CollapsibleTrigger className="m-3 rounded-sm border px-2 py-0.5 text-xs">{report.words.contents}</CollapsibleTrigger>
            <CollapsibleContent className="px-4 pb-2">
              <Contents id={id} report={report} />
            </CollapsibleContent>
          </Collapsible>
        )}
        <ReportBody report={report} />
      </div>
    </>
  )
}

/** A report as the document it is read as: its status, its contents and its numbered sections. */
export function ReportReading() {
  const { id = '' } = useParams()
  const read = useReport(id)
  const deleted = useDeletedReports()
  const location = useLocation()
  const report = read.data?.value
  const seq = report?.seq ?? 0
  useEffect(() => {
    const named = location.hash.slice(1)
    if (named === '') return
    const target = document.getElementById(named)
    if (target === null) return
    target.scrollIntoView({ block: 'start' })
  }, [location.hash, seq])
  if (read.error) {
    const gone = read.error instanceof ApiError && read.error.status === 404 ? ((deleted.data?.value ?? []).find((one) => one.id === id) ?? null) : null
    return (
      <div className="flex flex-col gap-2 px-4 py-3">
        <h1 className="text-xl font-semibold">{gone === null ? id : gone.title}</h1>
        {gone === null ? <p className="text-destructive">{read.error.message}</p> : <DeletedReport report={gone} />}
      </div>
    )
  }
  if (report === undefined) {
    return (
      <div className="px-4 py-3">
        <p className="text-muted-foreground">Loading…</p>
      </div>
    )
  }
  return <HeldReport id={id} report={report} />
}
