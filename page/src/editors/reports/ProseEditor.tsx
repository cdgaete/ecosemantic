import { useCallback, useEffect, useId, useRef, useState, type FocusEvent, type FormEvent, type KeyboardEvent } from 'react'
import { api } from '@/api/client'
import { useReportWrite } from '@/api/queries'
import type {
  BodyPart,
  HydratedNarrative,
  HydratedReport,
  NarrativeBlock,
  NarrativeCheck,
  PlacedBlock,
  ReportBlock,
  ReportWritten,
} from '@/api/types'
import { sameValue } from '@/editors/reports/drafts'
import { FigurePicker } from '@/editors/reports/pickers'
import { bodyOf, chipOf, drawBody } from '@/editors/reports/prose'
import { useEditing, useProseEditing, type ProseTarget } from '@/editors/reports/selection'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { useUndo } from '@/editors/reports/undo'
import { useIdentity } from '@/window/identity'

const CONTROL = 'rounded-sm border px-1.5 py-0.5 text-xs disabled:opacity-50'
const BODY =
  'min-h-[58px] rounded-sm border bg-background px-2 py-1.5 text-sm break-words whitespace-pre-wrap outline-none focus:outline-2 focus:outline-ring'

function caretIn(root: HTMLElement | null): Range | null {
  if (root === null) return null
  const selection = window.getSelection()
  if (selection === null || selection.rangeCount === 0) return null
  const range = selection.getRangeAt(0)
  return root.contains(range.commonAncestorContainer) ? range.cloneRange() : null
}

function endOf(root: HTMLElement): Range {
  const range = document.createRange()
  range.selectNodeContents(root)
  range.collapse(false)
  return range
}

function placeAt(root: HTMLElement, held: Range | null, node: Node): Range {
  const range = held !== null && root.contains(held.commonAncestorContainer) ? held : endOf(root)
  range.deleteContents()
  range.insertNode(node)
  const after = document.createRange()
  after.setStartAfter(node)
  after.collapse(true)
  return after
}

function putCaret(range: Range): void {
  const selection = window.getSelection()
  if (selection === null) return
  selection.removeAllRanges()
  selection.addRange(range)
}

type Write = () => Promise<ReportWritten<PlacedBlock>>

interface Base {
  block: ReportBlock | null
  seq: number
}

interface EditableBodyProps {
  report: HydratedReport
  title: string
  prompt: string
  parts: BodyPart[]
  moved: string[]
  stale: boolean
  held: NarrativeBlock | null
  commit: (body: string) => Write | null
  accept: Write | null
  onPlaced?: (placed: PlacedBlock) => void
  onWritten?: (answer: ReportWritten<PlacedBlock>) => void
  onNothing?: () => void
}

function EditableBody({ report, title, prompt, parts, moved, stale, held, commit, accept, onPlaced, onWritten, onNothing }: EditableBodyProps) {
  const { unnamed } = useIdentity()
  const editing = useProseEditing()
  const descriptionId = useId()
  const root = useRef<HTMLDivElement | null>(null)
  const wrapper = useRef<HTMLDivElement | null>(null)
  const drawn = useRef(false)
  const picking = useRef(false)
  const caret = useRef<Range | null>(null)
  const [check, setCheck] = useState<NarrativeCheck | null>(null)
  const [touched, setTouched] = useState(false)
  const [blank, setBlank] = useState(parts.length === 0)
  const [base, setBase] = useState<Base>({ block: held, seq: report.seq })
  const write = useReportWrite<ReportWritten<PlacedBlock>>(report.document.id)
  const changed = held !== null && report.seq > base.seq && !sameValue(held, base.block)
  const asking = touched && changed
  const target = useRef<ProseTarget>({
    insert: (figure) => {
      const element = root.current
      if (element === null) return
      caret.current = placeAt(element, caret.current, chipOf(figure))
      putCaret(caret.current)
      setBlank(bodyOf(element) === '')
      setTouched(true)
    },
  })

  const paint = useCallback((): void => {
    const element = root.current
    if (element === null) return
    drawBody(element, parts, report.figures)
    drawn.current = true
  }, [parts, report.figures])

  const hold = (element: HTMLDivElement | null): void => {
    root.current = element
    if (element === null || drawn.current) return
    paint()
  }

  useEffect(() => {
    if (touched || held === null || !changed) return
    paint()
    setBlank(parts.length === 0)
    setBase({ block: held, seq: report.seq })
  }, [touched, held, changed, paint, report.seq, parts.length])

  const remember = (): void => {
    const held = caretIn(root.current)
    if (held !== null) caret.current = held
  }

  const pressed = (event: KeyboardEvent<HTMLDivElement>): void => {
    if (event.key !== 'Enter') return
    event.preventDefault()
    const element = event.currentTarget
    caret.current = placeAt(element, caretIn(element), document.createTextNode('\n'))
    putCaret(caret.current)
    setBlank(bodyOf(element) === '')
    setTouched(true)
  }

  const typed = (event: FormEvent<HTMLDivElement>): void => {
    setBlank(bodyOf(event.currentTarget) === '')
    setTouched(true)
  }

  const inside = (node: Node | null): boolean => {
    if (node === null) return false
    if (wrapper.current !== null && wrapper.current.contains(node)) return true
    const element = node instanceof Element ? node : node.parentElement
    return element !== null && element !== undefined && element.closest('[role="dialog"]') !== null
  }

  const release = (): void => {
    if (editing.target === target.current) editing.hold(null)
  }

  const settle = (): void => {
    const element = root.current
    if (element === null) return
    const body = bodyOf(element)
    const send = unnamed || asking ? null : commit(body)
    if (send === null) {
      onNothing?.()
      release()
      return
    }
    write.mutate(send, {
      onSuccess: (answer) => {
        setCheck(answer.value.check)
        setBase({ block: answer.value.block, seq: answer.logged.seq })
        setTouched(false)
        onPlaced?.(answer.value)
        onWritten?.(answer)
      },
    })
    release()
  }

  const leaving = (event: FocusEvent<HTMLDivElement>): void => {
    if (picking.current) return
    const next = event.relatedTarget as Node | null
    if (inside(next === null ? document.activeElement : next)) return
    settle()
  }

  const status =
    check === null ? null : check.open_points.length === 0 ? (
      <span className="text-success">✓ every figure resolves</span>
    ) : (
      <ul className="flex flex-col gap-0.5 text-warning">
        {check.open_points.map((point) => (
          <li key={point}>{point}</li>
        ))}
      </ul>
    )

  const waiting = prompt !== '' && blank

  return (
    <div ref={wrapper} className="flex flex-col gap-1" onBlur={leaving}>
      {waiting ? (
        <p className="text-xs text-muted-foreground">Still to be written</p>
      ) : moved.length === 0 ? null : (
        <ul aria-label="Moved since the figures were pinned" className="flex flex-col gap-0.5 text-xs text-warning">
          {moved.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {stale && accept !== null ? (
        <div>
          <button
            type="button"
            className={CONTROL}
            disabled={unnamed}
            onClick={() => write.mutate(accept, { onSuccess: (answer) => setCheck(answer.value.check) })}
          >
            Accept the current figures
          </button>
        </div>
      ) : null}
      {asking ? (
        <MovedNotice
          what="block"
          onKeep={() => setBase({ block: held, seq: report.seq })}
          onTake={() => {
            paint()
            setBase({ block: held, seq: report.seq })
            setTouched(false)
          }}
        />
      ) : null}
      <div className="relative">
        <div
          ref={hold}
          role="textbox"
          aria-label={title === '' ? 'Prose' : 'Body of ' + title}
          aria-describedby={waiting ? descriptionId : undefined}
          aria-multiline="true"
          contentEditable
          suppressContentEditableWarning
          className={BODY}
          onFocus={() => editing.hold(target.current)}
          onInput={typed}
          onKeyDown={pressed}
          onKeyUp={remember}
          onMouseUp={remember}
        />
        {waiting ? (
          <span id={descriptionId} className="pointer-events-none absolute top-1.5 right-2 left-2 text-sm break-words whitespace-pre-wrap text-muted-foreground">
            {prompt}
          </span>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span onMouseDownCapture={remember}>
          <FigurePicker
            report={report}
            label="Insert a figure…"
            choose="Insert a figure…"
            value={null}
            onOpenChange={(open) => {
              picking.current = open
              if (open) remember()
            }}
            onChange={(key) => {
              const figure = report.figures.find((one) => one.key === key)
              if (figure === undefined) throw new Error('the report holds no figure ' + String(key))
              target.current.insert(figure)
            }}
          />
        </span>
        <span>or click a cell in any table</span>
        {status}
      </div>
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
      {unnamed ? <p className="text-xs text-muted-foreground">Add your name to the page to change a report.</p> : null}
    </div>
  )
}

/** A narrative's prose typed where it stands: its body with each figure a chip, the figures it has moved past, and the check its last write answered. */
export function ProseEditor({ report, block, written }: { report: HydratedReport; block: HydratedNarrative; written: NarrativeBlock }) {
  const { actor } = useIdentity()
  const undo = useUndo()
  const stale = block.check.staleness === 'review' || block.check.staleness === 'rewrite'
  return (
    <EditableBody
      report={report}
      title={block.title}
      prompt={block.prompt}
      parts={block.parts}
      moved={block.moved}
      stale={stale}
      held={written}
      commit={(body) =>
        body === written.body
          ? null
          : () => api.replaceReportBlock(report.document.id, block.id, { actor, base: report.seq, block: { ...written, body, prompt: '' } })
      }
      accept={stale ? () => api.replaceReportBlock(report.document.id, block.id, { actor, base: report.seq, block: written }) : null}
      onWritten={
        written.prompt === ''
          ? undefined
          : (answer) => undo(report.document.id, { base: answer.logged.seq, seq: answer.logged.seq - 1 }, 'Wrote the text')
      }
    />
  )
}

/** The empty prose a new *Text* block holds where "+" was pressed, placed once it holds a character and dropped otherwise. */
export function NewProse({
  report,
  groupId,
  position,
  block,
}: {
  report: HydratedReport
  groupId: string
  position: number
  block: NarrativeBlock
}) {
  const { actor } = useIdentity()
  const { select } = useEditing()
  return (
    <EditableBody
      report={report}
      title=""
      prompt=""
      parts={[]}
      moved={[]}
      stale={false}
      held={null}
      commit={(body) =>
        body.trim() === ''
          ? null
          : () => api.addReportBlock(report.document.id, { actor, base: report.seq, group_id: groupId, block: { ...block, body }, position })
      }
      accept={null}
      onPlaced={(placed) => select({ kind: 'block', blockId: placed.block.id })}
      onNothing={() => select(null)}
    />
  )
}
