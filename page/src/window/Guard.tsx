import { Component, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { clearCentre } from '@/editors/graph/layout'
import { useClearance } from './clearance'

interface GuardProps {
  part: string
  path: string
  centred?: boolean
  children: ReactNode
}

interface GuardState {
  failed: boolean
  error: unknown
  path: string
}

interface PanelProps {
  title: string
  error: unknown
  action: ReactNode
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

const Panel = function Panel({ title, error, action }: PanelProps) {
  return (
    <div role="alert" className="rounded-xl border bg-chrome/95 p-3 shadow-lg">
      <p className="font-semibold">{title}</p>
      <p className="text-sm text-muted-foreground">{messageOf(error)}</p>
      {action}
    </div>
  )
}

const CentredPanel = function CentredPanel({ title, error, action }: PanelProps) {
  const clearance = useClearance((s) => s.clearance)
  const frame = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  useLayoutEffect(() => {
    const element = frame.current
    if (element === null) return
    const measure = () => setSize({ width: element.clientWidth, height: element.clientHeight })
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const at = clearCentre(size, clearance)
  return (
    <div ref={frame} className="pointer-events-none absolute inset-0">
      <div className="pointer-events-auto absolute -translate-x-1/2 -translate-y-1/2" style={{ left: at.x, top: at.y }}>
        <Panel title={title} error={error} action={action} />
      </div>
    </div>
  )
}

/** Guards one part of the window: names the part and the error in its place, and clears on a change of path. */
export class Guard extends Component<GuardProps, GuardState> {
  state: GuardState = { failed: false, error: null, path: '' }

  static getDerivedStateFromError(error: unknown): Partial<GuardState> {
    return { failed: true, error }
  }

  static getDerivedStateFromProps(props: GuardProps, state: GuardState): Partial<GuardState> | null {
    if (state.failed) return props.path === state.path ? null : { failed: false, error: null, path: props.path }
    return { path: props.path }
  }

  private retry = (): void => {
    this.setState({ failed: false, error: null })
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children
    const title = `${this.props.part} could not be drawn`
    const action = (
      <Button size="sm" variant="outline" onClick={this.retry}>
        Try again
      </Button>
    )
    if (this.props.centred === true) return <CentredPanel title={title} error={this.state.error} action={action} />
    return <Panel title={title} error={this.state.error} action={action} />
  }
}

/** Guards the whole page, outside the router and the query client, and offers Reload. */
export class PageGuard extends Component<{ children: ReactNode }, { failed: boolean; error: unknown }> {
  state: { failed: boolean; error: unknown } = { failed: false, error: null }

  static getDerivedStateFromError(error: unknown): Partial<{ failed: boolean; error: unknown }> {
    return { failed: true, error }
  }

  private reload = (): void => {
    window.location.reload()
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children
    return (
      <div className="min-h-screen p-3">
        <Panel
          title="The page could not be drawn"
          error={this.state.error}
          action={
            <Button size="sm" variant="outline" onClick={this.reload}>
              Reload
            </Button>
          }
        />
      </div>
    )
  }
}
