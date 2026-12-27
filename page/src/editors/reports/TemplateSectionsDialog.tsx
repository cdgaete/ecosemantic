import { useId, useRef, useState, type RefObject } from 'react'
import { api } from '@/api/client'
import { useReportTemplate, useReportWrite } from '@/api/queries'
import type {
  Answer,
  HydratedReport,
  LabelledMethod,
  Outline,
  ReportMethod,
  TakenTemplate,
  TemplateEntry,
  TemplateSections,
  WaitingEntry,
} from '@/api/types'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { IndicatorPicker } from '@/editors/reports/pickers'
import { KIND_NAMES, baseSource } from '@/editors/reports/settings'
import { useUndo } from '@/editors/reports/undo'
import { said } from '@/lib/format'
import { useIdentity } from '@/window/identity'

const ROW = 'grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center gap-2 text-sm'

function reportMethodOf(method: LabelledMethod): ReportMethod {
  return {
    id: method.id,
    short_label: method.short_label,
    label: method.spec,
    unit: method.unit,
    family: method.impact_method,
  }
}

function findEntry(outline: Outline, id: string): TemplateEntry | undefined {
  for (const group of outline.groups) {
    for (const entry of group.entries) if (entry.id === id) return entry
  }
  return undefined
}

function blockTitle(report: HydratedReport, outline: Outline, id: string): string {
  const drawn = report.blocks[id]
  if (drawn !== undefined && drawn.title.trim() !== '') return drawn.title
  const entry = findEntry(outline, id)
  if (entry !== undefined && entry.title.trim() !== '') return entry.title
  return id
}

function waitingName(entry: WaitingEntry, outline: Outline): string {
  if (entry.title.trim() !== '') return entry.title
  const found = findEntry(outline, entry.block_id)
  if (found === undefined) return entry.block_id
  return KIND_NAMES[found.kind]
}

function Sections({
  report,
  template,
  trigger,
}: {
  report: HydratedReport
  template: TakenTemplate
  trigger: RefObject<HTMLButtonElement | null>
}) {
  const ids = useId()
  const { actor, unnamed } = useIdentity()
  const undo = useUndo()
  const write = useReportWrite<Answer<TemplateSections>>(report.document.id)
  const read = useReportTemplate(template.id, template.revision)
  const [chosen, setChosen] = useState<string[]>([])
  const [picked, setPicked] = useState<Record<number, LabelledMethod>>({})
  const [gap, setGap] = useState<string | null>(null)
  const [answer, setAnswer] = useState<TemplateSections | null>(null)
  const outline = read.data?.value.document.outline
  const base = baseSource(report)
  const extra = Object.values(picked)
    .filter((method) => !report.methods.some((known) => known.id === method.id))
    .map(reportMethodOf)
  const shown = extra.length === 0 ? report : { ...report, methods: [...report.methods, ...extra] }
  const add = () => {
    setGap(null)
    const last = chosen.reduce((at, method, index) => (method !== undefined && method !== '' ? index : at), -1)
    const upTo = Array.from({ length: last + 1 }, (_, index) => chosen[index] ?? '')
    const missing = upTo.findIndex((method) => method === '')
    if (missing !== -1) {
      setGap('Choose method ' + (missing + 1) + ' first')
      return
    }
    write
      .mutateAsync(() => api.addTemplateSections(report.document.id, { actor, base: report.seq, method_ids: upTo }))
      .then(
        (written) => {
          setAnswer(written.value)
          if (written.value.logged !== null) {
            undo(
              report.document.id,
              { base: written.value.logged.seq, seq: written.value.logged.seq - 1 },
              written.value.logged.message,
            )
          }
        },
        () => undefined,
      )
  }
  return (
    <DialogContent
      className="max-w-xl max-h-[calc(100dvh-2rem)] overflow-y-auto"
      onCloseAutoFocus={(event) => {
        event.preventDefault()
        trigger.current?.focus()
      }}
    >
      <DialogHeader>
        <DialogTitle>Add its sections</DialogTitle>
        <DialogDescription>Each method of the template, chosen over the methods of the base source.</DialogDescription>
      </DialogHeader>
      {read.error === null ? null : <p role="alert" className="text-sm text-destructive">{read.error.message}</p>}
      {outline === undefined ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : (
        <>
          <div className="flex flex-col gap-2">
            {outline.methods.map((words, index) => {
              const label = 'Method ' + (index + 1) + ': ' + words
              return (
                <div key={ids + '-method-' + index} className={ROW}>
                  <span className="min-w-0 break-words">{label}</span>
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <IndicatorPicker
                      report={shown}
                      sources={base === undefined ? [] : [base.alias]}
                      label={label}
                      search={words}
                      value={chosen[index] ?? ''}
                      onChange={(method) => {
                        setChosen((current) => {
                          const next = [...current]
                          next[index] = method.id
                          return next
                        })
                        setPicked((current) => ({ ...current, [index]: method }))
                      }}
                    />
                    {chosen[index] === undefined || chosen[index] === '' ? null : (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setChosen((current) => {
                            const next = [...current]
                            next[index] = ''
                            return next
                          })
                          setPicked((current) => {
                            const next = { ...current }
                            delete next[index]
                            return next
                          })
                        }}
                      >
                        Leave out
                      </Button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
          {gap === null ? null : <p role="alert" className="text-sm text-destructive">{gap}</p>}
          {write.error === null ? null : <p role="alert" className="text-sm text-destructive">{write.error.message}</p>}
          {answer === null ? null : (
            <div className="flex flex-col gap-2 border-t pt-2 text-sm">
              {answer.placed.length === 0 ? (
                <p>Every section the template can fill is here</p>
              ) : (
                <>
                  <p className="font-semibold">Added</p>
                  <p className="text-xs text-muted-foreground">{said(answer.placed.length, 'block', 'blocks')}</p>
                  <ul className="list-disc pl-4">
                    {answer.placed.map((entry) => (
                      <li key={entry.block_id}>{blockTitle(report, outline, entry.block_id)}</li>
                    ))}
                  </ul>
                </>
              )}
              {answer.waiting.length === 0 ? null : (
                <>
                  <p className="font-semibold">Waiting</p>
                  <ul className="flex flex-col gap-1">
                    {answer.waiting.map((entry) => (
                      <li key={entry.block_id} className="flex flex-col">
                        <span>{waitingName(entry, outline)}</span>
                        <ul className="list-disc pl-4 text-xs text-muted-foreground">
                          {entry.waits_for.map((line) => (
                            <li key={line}>{line}</li>
                          ))}
                        </ul>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          )}
          <DialogFooter>
            <Button type="button" size="sm" onClick={add} disabled={write.isPending || unnamed}>
              Add
            </Button>
            {unnamed ? <span className="text-xs text-muted-foreground">Add your name to the page to change a report.</span> : null}
          </DialogFooter>
        </>
      )}
    </DialogContent>
  )
}

/** The template's sections dialog, opened over the report it adds them to. */
export function TemplateSectionsDialog({ report, template }: { report: HydratedReport; template: TakenTemplate }) {
  const [open, setOpen] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button ref={trigger} type="button" size="sm" variant="outline">
          Add its sections…
        </Button>
      </DialogTrigger>
      {open ? <Sections report={report} template={template} trigger={trigger} /> : null}
    </Dialog>
  )
}
