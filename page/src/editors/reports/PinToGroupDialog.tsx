import { useState } from 'react'
import { api } from '@/api/client'
import { useCreateReport, useHolding, useReport, useReportWrite, useReports } from '@/api/queries'
import type { GroupHeading, HydratedSource, PlacedBlock, ReportDocument, ReportSummary, ReportWritten, SourceRef } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from '@/components/ui/dialog'
import type { Result } from '@/editors/results/ResultsEditor'
import { shortHash, sourceLeftOut } from '@/lib/format'
import { useIdentity } from '@/window/identity'

interface HeldReport {
  id: string
  title: string
  seq: number
  sources: SourceRef[]
  groups: Pick<GroupHeading, 'id' | 'title'>[]
}

interface Pinned {
  report: string
  group: string
  hash: string
}

const FIELD = 'rounded-sm border bg-background px-1.5 py-0.5'

function countsEvery(avoided: boolean): string {
  return avoided ? 'Counts every stage and its avoided products, as on screen' : 'Counts every stage, as on screen'
}

function followsLine(source: HydratedSource): string {
  const names = sourceLeftOut(source)
  if (names.length === 0) return countsEvery(source.avoided.length > 0)
  return 'Follows ' + source.label + ': without ' + names.join(', ')
}

/** A report as the dialog holds it, whether the listing named it or a write made it. */
function heldOf(held: ReportSummary | ReportWritten<ReportDocument>): HeldReport {
  if ('logged' in held) {
    const { value, logged } = held
    return {
      id: value.id,
      title: value.title,
      seq: logged.seq,
      sources: value.sources,
      groups: value.groups.map((group) => ({ id: group.id, title: group.title })),
    }
  }
  return {
    id: held.id,
    title: held.title,
    seq: held.seq,
    sources: held.sources,
    groups: held.groups.map((group) => ({ id: group.id, title: group.title })),
  }
}

/**
 * The steps that pin the result on screen to a report group: a report and a group the person
 * picks or names, the source the result was read at, and a comparison of it over the result's
 * methods. Every step is a route of the view, and the footer states the hash it pinned.
 */
export function PinToGroupDialog({ result, onClose }: { result: Result; onClose: () => void }) {
  const { actor, unnamed } = useIdentity()
  const listed = useReports()
  const createReport = useCreateReport()
  const scored = result.impact.data?.value
  const productSystemId = scored?.product_system_id ?? null
  const atHash = scored?.at_hash ?? null
  const holding = useHolding(productSystemId ?? '', atHash ?? '', productSystemId !== null && atHash !== null)
  const methodIds = scored?.methods.map((method) => method.id) ?? []
  const [reportId, setReportId] = useState('')
  const [reportTitle, setReportTitle] = useState('')
  const [groupId, setGroupId] = useState('')
  const [groupTitle, setGroupTitle] = useState('')
  const [alias, setAlias] = useState('')
  const [refusal, setRefusal] = useState<string | null>(null)
  const [pinned, setPinned] = useState<Pinned | null>(null)
  const reports = listed.data?.value ?? []
  const chosen = reports.find((report) => report.id === reportId) ?? null
  const group = chosen?.groups.find((held) => held.id === groupId) ?? null
  const hydrated = useReport(chosen?.id ?? '', chosen !== null)
  const reused =
    chosen === null || productSystemId === null
      ? undefined
      : chosen.sources.find(
          (source) => source.product_system_id === productSystemId && source.content_hash === atHash && source.variant === result.variant,
        )
  const followed = reused === undefined || hydrated.data === undefined ? undefined : hydrated.data.value.sources.find((source) => source.alias === reused.alias)
  const write = useReportWrite<ReportWritten<ReportDocument>>(chosen?.id ?? null)
  const place = useReportWrite<ReportWritten<PlacedBlock>>(chosen?.id ?? null)
  const loading = scored === undefined
  const pinnable = productSystemId !== null && atHash !== null && methodIds.length > 0
  const proposed = productSystemId === null ? '' : 's_' + productSystemId.replaceAll('-', '').slice(0, 8)
  const submit = async () => {
    if (!pinnable) return
    setRefusal(null)
    setPinned(null)
    try {
      const held = chosen === null ? heldOf(await createReport.mutateAsync({ actor, title: reportTitle, description: '' })) : heldOf(chosen)
      let base = held.seq
      let into = held.groups.find((one) => one.id === groupId) ?? null
      if (into === null) {
        const made = { id: 'g_' + Date.now().toString(36), title: groupTitle, description: '', place: 'section' as const, blocks: [] }
        const written = await write.mutateAsync(() => api.addReportGroup(held.id, { actor, base, group: made }))
        base = written.logged.seq
        into = { id: made.id, title: made.title }
      }
      const reused = held.sources.find(
        (source) => source.product_system_id === productSystemId && source.content_hash === atHash && source.variant === result.variant,
      )
      const pinnedAs = reused?.alias ?? (alias.trim() === '' ? proposed : alias.trim())
      if (reused === undefined) {
        const written = await write.mutateAsync(() =>
          api.addReportSource(held.id, {
            actor,
            base,
            source: {
              alias: pinnedAs,
              label: '',
              product_system_id: productSystemId,
              content_hash: atHash,
              variant: result.variant,
              quantity: 1,
              role: null,
              metadata: {},
              reported_separately: { avoided_products: false, stages: [], label: '' },
            },
          }),
        )
        base = written.logged.seq
      }
      await place.mutateAsync(() =>
        api.addReportBlock(held.id, {
          actor,
          base,
          group_id: into.id,
          block: {
            kind: 'comparison_matrix',
            id: 'b_' + Date.now().toString(36),
            title: '',
            show_as: 'table',
            width: 'full',
            digits: 3,
            aliases: [pinnedAs],
            method_ids: methodIds,
            base: null,
            bands: [],
            order: 'given',
          },
        }),
      )
      setPinned({ report: held.title, group: into.title, hash: atHash })
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : String(error))
    }
  }
  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <DialogTitle>Pin result to a report</DialogTitle>
        <DialogDescription>
          The result on screen, pinned at the hash it was calculated at, as a comparison of its source over the methods it
          scores.
        </DialogDescription>
        {result.impact.error ? (
          <p className="text-destructive">{result.impact.error.message}</p>
        ) : loading ? (
          <p className="text-sm text-muted-foreground">The result on screen is still being calculated.</p>
        ) : !pinnable ? (
          <p className="text-sm text-muted-foreground">This result names no hash or no method to pin. Recalculate it first.</p>
        ) : (
          <div className="flex flex-col gap-2 text-sm">
            <label htmlFor="pin-report">Report</label>
            <select id="pin-report" className={FIELD} value={reportId} onChange={(e) => setReportId(e.target.value)}>
              <option value="">a new report</option>
              {reports.map((report) => (
                <option key={report.id} value={report.id}>
                  {report.title}
                </option>
              ))}
            </select>
            {chosen === null ? (
              <>
                <label htmlFor="pin-report-title">Title of the new report</label>
                <input
                  id="pin-report-title"
                  className={FIELD}
                  value={reportTitle}
                  onChange={(e) => setReportTitle(e.target.value)}
                  required
                />
              </>
            ) : (
              <>
                <label htmlFor="pin-group">Group</label>
                <select id="pin-group" className={FIELD} value={groupId} onChange={(e) => setGroupId(e.target.value)}>
                  <option value="">a new group</option>
                  {chosen.groups.map((one) => (
                    <option key={one.id} value={one.id}>
                      {one.title}
                    </option>
                  ))}
                </select>
              </>
            )}
            {group === null ? (
              <>
                <label htmlFor="pin-group-title">Title of the new group</label>
                <input
                  id="pin-group-title"
                  className={FIELD}
                  value={groupTitle}
                  onChange={(e) => setGroupTitle(e.target.value)}
                  required
                />
              </>
            ) : null}
            <label htmlFor="pin-alias">Alias</label>
            <input id="pin-alias" className={FIELD} value={alias} placeholder={proposed} onChange={(e) => setAlias(e.target.value)} />
            <p className="text-xs text-muted-foreground">
              Pinned at {shortHash(atHash)} over {methodIds.length === 1 ? 'one method' : methodIds.length + ' methods'}.
            </p>
            {reused === undefined ? (
              <p className="text-xs text-muted-foreground">
                {holding.data === undefined ? 'Reading the model…' : countsEvery(holding.data.avoided.length > 0)}
              </p>
            ) : followed === undefined ? (
              <p className="text-xs text-muted-foreground">{hydrated.error === null ? 'Reading the source…' : hydrated.error.message}</p>
            ) : (
              <p className="text-xs text-muted-foreground">{followsLine(followed)}</p>
            )}
            {refusal === null ? null : <p className="text-destructive">{refusal}</p>}
            {pinned === null ? null : (
              <p className="text-muted-foreground">
                Pinned at {shortHash(pinned.hash)} in the report {pinned.report}, group {pinned.group}.
              </p>
            )}
            <DialogFooter>
              <Button
                type="button"
                size="sm"
                disabled={
                  write.isPending ||
                  place.isPending ||
                  unnamed ||
                  (chosen === null && reportTitle.trim() === '') ||
                  (group === null && groupTitle.trim() === '') ||
                  (reused !== undefined && followed === undefined)
                }
                onClick={() => void submit()}
              >
                Pin
              </Button>
            </DialogFooter>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
