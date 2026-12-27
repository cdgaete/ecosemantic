import { useEffect, useRef, useState } from 'react'
import { api } from '@/api/client'
import { useReports } from '@/api/queries'
import type { ListedReport, LookSettings } from '@/api/types'
import { Button } from '@/components/ui/button'
import { useMinWidth } from '@/window/useMinWidth'

const WIDE = 1024
const DELAY = 600
const SELECT = 'h-7 w-full min-w-0 truncate rounded-md border bg-background pl-1 pr-6 text-sm'

function latestReport(listed: ListedReport[]): ListedReport | null {
  if (listed.length === 0) return null
  return listed.reduce((latest, one) =>
    Date.parse(one.updated_at) > Date.parse(latest.updated_at) ? one : latest,
  )
}

interface Sample {
  url: string
  reportTitle: string
}

/** The PDF of a held report drawn under a template's look and settings. */
export function SamplePage({ templateName, look, settings }: { templateName: string; look: string; settings: LookSettings }) {
  const wide = useMinWidth(WIDE)
  const [shown, setShown] = useState(false)
  const open = wide || shown
  const read = useReports()
  const listed = read.data?.value ?? []
  const [picked, setPicked] = useState<string | null>(null)
  const chosen = listed.find((one) => one.id === picked) ?? latestReport(listed)
  const [sample, setSample] = useState<Sample | null>(null)
  const [drawing, setDrawing] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const address = useRef<string | null>(null)
  useEffect(() => () => {
    if (address.current !== null) {
      URL.revokeObjectURL(address.current)
      address.current = null
    }
  }, [])
  useEffect(() => {
    if (!open || chosen === null) return
    let live = true
    const stop = new AbortController()
    setDrawing(true)
    setFailure(null)
    const timer = window.setTimeout(() => {
      api.previewReport(chosen.id, { look, settings }, stop.signal).then(
        (blob) => {
          if (!live) return
          const url = URL.createObjectURL(blob)
          if (address.current !== null) URL.revokeObjectURL(address.current)
          address.current = url
          setSample({ url, reportTitle: chosen.title })
          setDrawing(false)
        },
        (error: unknown) => {
          if (!live) return
          setDrawing(false)
          setFailure(error instanceof Error ? error.message : String(error))
        },
      )
    }, DELAY)
    return () => {
      live = false
      window.clearTimeout(timer)
      stop.abort()
    }
  }, [open, chosen, look, settings])
  if (!open) {
    return (
      <section aria-label="Sample" className="flex min-w-0 flex-col gap-2 text-sm">
        <div>
          <Button type="button" size="sm" variant="outline" onClick={() => setShown(true)}>
            Show a sample
          </Button>
        </div>
      </section>
    )
  }
  return (
    <section aria-label="Sample" className="flex min-w-0 flex-col gap-2 text-sm">
      {read.error === null ? null : (
        <p role="alert" className="text-xs text-destructive">{read.error.message}</p>
      )}
      {read.data === undefined && read.error === null ? (
        <p className="text-xs text-muted-foreground">Loading…</p>
      ) : null}
      {read.data !== undefined && listed.length === 0 ? (
        <p className="text-xs text-muted-foreground">No report to show it on yet</p>
      ) : null}
      {chosen === null ? null : (
        <label className="grid grid-cols-[120px_minmax(0,1fr)] items-center gap-2 text-sm">
          <span className="text-muted-foreground">Shown on</span>
          <select className={SELECT} value={chosen.id} onChange={(event) => setPicked(event.target.value)}>
            {listed.map((report) => (
              <option key={report.id} value={report.id}>
                {report.title}
              </option>
            ))}
          </select>
        </label>
      )}
      <p role="status" aria-live="polite" className="text-xs text-muted-foreground">
        {drawing ? 'Drawing…' : ''}
      </p>
      {sample === null ? null : (
        <div className="relative min-w-0">
          <iframe
            title={'Sample of ' + templateName + ' on ' + sample.reportTitle}
            src={sample.url + '#toolbar=0&view=FitH'}
            className="h-[640px] w-full rounded-md border bg-background"
          />
          {failure === null ? null : (
            <p role="alert" className="absolute inset-x-0 top-0 rounded-md border bg-background/95 p-2 text-xs text-destructive">
              {failure}
            </p>
          )}
        </div>
      )}
      {sample !== null || failure === null ? null : (
        <p role="alert" className="text-xs text-destructive">{failure}</p>
      )}
      <p className="text-xs text-muted-foreground">The sample shows the look. Its sections are the report's own.</p>
    </section>
  )
}
