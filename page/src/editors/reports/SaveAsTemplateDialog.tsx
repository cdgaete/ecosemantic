import { useId, useRef, useState, type FormEvent, type RefObject } from 'react'
import { useCreateReportTemplate } from '@/api/queries'
import type { HydratedReport, NarrativeBlock } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { KIND_NAMES, mentionsId } from '@/editors/reports/settings'
import { paths, useGo } from '@/lib/paths'
import { useIdentity } from '@/window/identity'

const ROW = 'grid grid-cols-[88px_minmax(0,1fr)] items-center gap-2 text-sm'
const CONTROL = 'rounded-sm border px-1.5 py-0.5 text-xs disabled:opacity-50'

function narrativesOf(report: HydratedReport): NarrativeBlock[] {
  return report.document.groups
    .flatMap((group) => group.blocks)
    .filter((block): block is NarrativeBlock => block.kind === 'narrative' && block.body.trim() !== '')
}

function firstWords(body: string): string {
  return body.trim().split(/\s+/).slice(0, 6).join(' ')
}

function narrativeLabel(report: HydratedReport, block: NarrativeBlock): string {
  if (block.title.trim() !== '') return block.title
  const drawn = report.blocks[block.id]
  if (drawn === undefined || drawn.form !== 'prose') return KIND_NAMES[block.kind]
  const words =
    drawn.runs === null
      ? drawn.parts.map((part) => (part.kind === 'text' ? part.text : '')).join('')
      : drawn.runs.map((run) => run.text).join('')
  const first = firstWords(words)
  return first === '' ? KIND_NAMES[block.kind] : first
}

function SaveForm({
  report,
  onSaved,
  trigger,
}: {
  report: HydratedReport
  onSaved: () => void
  trigger: RefObject<HTMLButtonElement | null>
}) {
  const ids = useId()
  const go = useGo()
  const { actor, unnamed } = useIdentity()
  const create = useCreateReportTemplate()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [standing, setStanding] = useState<string[]>([])
  const narratives = narrativesOf(report)
  const refused = create.error === null ? null : create.error.message
  const submit = (event: FormEvent) => {
    event.preventDefault()
    const kept = narratives.filter((block) => standing.includes(block.id)).map((block) => block.id)
    create
      .mutateAsync({ actor, name, description, report_id: report.document.id, standing: kept })
      .then(
        (written) => {
          onSaved()
          go(paths.template(written.value.id))
        },
        () => undefined,
      )
  }
  return (
    <DialogContent
      className="max-h-[calc(100dvh-2rem)] overflow-y-auto"
      onCloseAutoFocus={(event) => {
        event.preventDefault()
        trigger.current?.focus()
      }}
    >
      <DialogHeader>
        <DialogTitle>Save as a template</DialogTitle>
        <DialogDescription>The report's settings and outline kept as a template for another report.</DialogDescription>
      </DialogHeader>
      <form className="flex flex-col gap-3" onSubmit={submit}>
        <div className={ROW}>
          <label htmlFor={ids + '-name'} className="text-muted-foreground">
            Name
          </label>
          <Input id={ids + '-name'} className="h-7" required value={name} onChange={(event) => setName(event.target.value)} />
        </div>
        <div className={ROW}>
          <label htmlFor={ids + '-description'} className="text-muted-foreground">
            Description
          </label>
          <Input
            id={ids + '-description'}
            className="h-7"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
        </div>
        {narratives.length === 0 ? null : (
          <fieldset className="flex flex-col gap-1">
            <legend className="text-sm font-medium">Prose to keep as it stands</legend>
            <ul className="flex flex-col gap-1">
              {narratives.map((block) => {
                const label = narrativeLabel(report, block)
                const beside = refused !== null && mentionsId(refused, block.id) ? refused : null
                return (
                  <li key={block.id} className="flex flex-col gap-0.5">
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={standing.includes(block.id)}
                        onChange={(event) =>
                          setStanding((current) =>
                            event.target.checked ? [...current, block.id] : current.filter((id) => id !== block.id),
                          )
                        }
                      />
                      <span>{label}</span>
                    </label>
                    {beside === null ? null : <p className="text-xs text-destructive">{beside}</p>}
                  </li>
                )
              })}
            </ul>
            <p className="text-xs text-muted-foreground">Any other prose becomes a prompt with its title</p>
          </fieldset>
        )}
        <DialogFooter>
          <Button type="submit" size="sm" disabled={create.isPending || unnamed || name.trim() === ''}>
            Save
          </Button>
          {unnamed ? <span className="text-xs text-muted-foreground">Add your name to the page to change a report.</span> : null}
        </DialogFooter>
        {refused === null ? null : (
          <p role="alert" className="text-xs text-destructive">
            {refused}
          </p>
        )}
      </form>
    </DialogContent>
  )
}

/** The dialog that saves the report on screen as a template and opens the template's page. */
export function SaveAsTemplateDialog({ report }: { report: HydratedReport }) {
  const [open, setOpen] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button ref={trigger} type="button" className={CONTROL}>
          Save as a template…
        </button>
      </DialogTrigger>
      {open ? <SaveForm report={report} onSaved={() => setOpen(false)} trigger={trigger} /> : null}
    </Dialog>
  )
}
