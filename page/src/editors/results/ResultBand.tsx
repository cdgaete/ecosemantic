import { ChevronDown, ExternalLink, Ellipsis, Play, RotateCw } from 'lucide-react'
import type { Call } from '@/api/types'
import { useSystem } from '@/api/queries'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { CalculateButton } from '@/editors/system/CalculateButton'
import { categoryLabel, formatAmount, formatAgo, methodById } from '@/lib/format'
import { paths, useGo } from '@/lib/paths'
import { cn } from '@/lib/utils'
import { IconButton } from '@/window/IconButton'
import { useMinWidth } from '@/window/useMinWidth'
import type { CanvasVariant } from '@/window/useCanvasState'
import { useChooseCase } from '@/window/useChooseCase'
import { NEW_CALCULATION, ranBy, resultSearch, runAgainLabel } from './calculations'
import { serializeParams, type ResultParams } from './params'
import { methodOf } from './recorded'
import { useStartImpact } from './useStartImpact'
import { useBand, type Band } from './useBand'

function Unscored({ systemId, params, state }: { systemId: string; params: ResultParams; state: CanvasVariant }) {
  const startImpact = useStartImpact(systemId)
  return (
    <span className="flex flex-wrap items-center justify-center gap-1">
      {`${state.kind} ${state.name}: not in this calculation`}
      <Button
        size="sm"
        variant="ghost"
        onClick={() => startImpact('impact', serializeParams({ ...params, variants: [...params.variants, state.name] }))}
      >
        Calculate with it
      </Button>
    </span>
  )
}

/** Opens the result a calculation computed, repeats it, or opens the form that starts another. Words from
 * 1280 px, icons with tooltips from 768 px, and below 768 px the first in words beside a labelled menu. */
export function CalculationActions({ systemId, call, search = '' }: { systemId: string; call?: Call; search?: string }) {
  const go = useGo()
  const startImpact = useStartImpact(systemId)
  const database = useSystem(systemId).data?.value.database.name ?? ''
  const labelled = useMinWidth(1280)
  const wide = useMinWidth(768)
  const repeat = call === undefined ? '' : runAgainLabel(call, database)
  const open = () => go(paths.results(systemId, 'impact', search))
  const again = () => call !== undefined && startImpact('impact', `?call=${call.id}`)
  const fresh = () => go(paths.results(systemId, 'setup', ''))
  const buttons = call === undefined ? (
    <Button size="sm" variant="ghost" onClick={fresh}>
      <Play className="size-3.5" /> {NEW_CALCULATION}
    </Button>
  ) : !wide ? (
    <>
      <Button size="sm" variant="ghost" onClick={open}>
        <ExternalLink className="size-3.5" /> Open result
      </Button>
      <DropdownMenu>
        <DropdownMenuTrigger className={buttonVariants({ variant: 'ghost', size: 'sm' })}>
          <Ellipsis /> More calculation actions
        </DropdownMenuTrigger>
        <DropdownMenuContent side="bottom" align="end" className="w-72">
          <DropdownMenuItem onSelect={again}>{repeat}</DropdownMenuItem>
          <DropdownMenuItem onSelect={fresh}>{NEW_CALCULATION}</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  ) : !labelled ? (
    <>
      <IconButton label="Open result" onClick={open}>
        <ExternalLink />
      </IconButton>
      <IconButton label={repeat} onClick={again}>
        <RotateCw />
      </IconButton>
      <IconButton label={NEW_CALCULATION} onClick={fresh}>
        <Play />
      </IconButton>
    </>
  ) : (
    <>
      <Button size="sm" variant="ghost" onClick={open}>
        <ExternalLink className="size-3.5" /> Open result
      </Button>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button size="sm" variant="ghost" aria-label={repeat} onClick={again}>
            <RotateCw className="size-3.5" /> Run again
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom" sideOffset={6}>
          {repeat}
        </TooltipContent>
      </Tooltip>
      <Button size="sm" variant="ghost" onClick={fresh}>
        <Play className="size-3.5" /> {NEW_CALCULATION}
      </Button>
    </>
  )
  return (
    <span role="group" aria-label="Calculation actions" className="flex shrink-0 items-center gap-1">
      {buttons}
    </span>
  )
}

/** The state the canvas shows among the cases the calculation scored, or undefined while none is shown. */
function activeCase(band: Band) {
  return band.cases.find((one) =>
    one.name === null ? band.variant === null && band.unscored === null : one.name === band.variant,
  )
}

function Row({ systemId, band }: { systemId: string; band: Band }) {
  const system = useSystem(systemId).data?.value
  const go = useGo()
  const startImpact = useStartImpact(systemId)
  const chooseCase = useChooseCase(systemId)
  const labelled = useMinWidth(1280)
  const method = methodOf(band.call, system?.database.name ?? '')
  const repeat = runAgainLabel(band.call, system?.database.name ?? '')
  const unit = band.chosen === undefined ? null : band.chosen.unit
  const active = activeCase(band)
  const score = active === undefined || active.score === null || unit === null ? null : `${formatAmount(active.score)} ${unit}`
  const named = band.categories.length > 1 && band.chosen !== undefined ? categoryLabel(methodById(band.methods, band.chosen.method_id)) : method
  const activeText = band.unscored !== null || score === null ? 'not scored' : score
  const summary = `${named} · ${activeText}`
  const open = () => go(paths.results(systemId, 'impact', resultSearch(band)))
  const again = () => startImpact('impact', `?call=${band.call.id}`)
  const fresh = () => go(paths.results(systemId, 'setup', ''))
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          aria-label={`${summary}, calculation summary`}
          title={summary}
          className={cn(buttonVariants({ variant: 'ghost', size: 'sm' }), 'nodrag min-w-0 max-w-60 xl:max-w-72 justify-start font-normal')}
        >
          <span className="min-w-0 truncate text-muted-foreground">{named}</span>
          <span className="shrink-0 text-muted-foreground">{' · '}</span>
          <span className="shrink-0 tabular-nums font-medium">{activeText}</span>
          {band.hashLine === null && band.unscored === null ? null : (
            <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-warning" />
          )}
          <ChevronDown className="size-3.5 shrink-0 opacity-70" />
        </DropdownMenuTrigger>
        <DropdownMenuContent side="bottom" align="start" className="w-80 max-w-[calc(100vw-24px)] p-2">
          <div className="flex flex-col gap-2">
            <div className="flex flex-col gap-1">
              <span className="min-w-0 truncate text-xs font-medium" title={method}>
                {method}
              </span>
              {band.categories.length > 1 ? (
                <select
                  aria-label="Category"
                  className="nodrag w-full rounded-sm border bg-background px-1 py-0.5 text-xs"
                  value={band.chosen?.method_id ?? ''}
                  onChange={(e) => band.choose(e.target.value)}
                  onKeyDown={(e) => e.stopPropagation()}
                >
                  {band.categories.map((category) => (
                    <option key={category.method_id} value={category.method_id}>
                      {categoryLabel(methodById(band.methods, category.method_id))}
                    </option>
                  ))}
                </select>
              ) : band.chosen === undefined ? null : (
                <span className="text-xs text-muted-foreground">{categoryLabel(methodById(band.methods, band.chosen.method_id))}</span>
              )}
              <p className="text-xs text-muted-foreground">
                {`Ran by ${ranBy(band.call)} · `}
                <time dateTime={band.call.started_at} title={band.call.started_at}>
                  {formatAgo(band.call.started_at)}
                </time>
              </p>
            </div>
            {band.hashLine === null && band.unscored === null ? null : (
              <div role="status" className="flex flex-col gap-1 rounded-md bg-muted/50 px-2 py-1 text-xs">
                {band.hashLine === null ? null : <span>{band.hashLine}</span>}
                {band.unscored === null ? null : <Unscored systemId={systemId} params={band.params} state={band.unscored} />}
              </div>
            )}
            <div role="group" aria-label="Case shown" className="flex flex-col gap-0.5">
              {band.cases.map((one) => {
                const pressed = one.name === null ? band.variant === null && band.unscored === null : one.name === band.variant
                const caseName = one.name ?? 'Base values'
                const stated = !one.held ? 'not in the system' : one.score === null || unit === null ? 'not scored' : `${formatAmount(one.score)} ${unit}`
                return (
                  <button
                    key={one.name ?? 'base'}
                    type="button"
                    aria-label={`${caseName} ${stated}`}
                    aria-pressed={pressed}
                    disabled={!one.held}
                    onClick={() => chooseCase(one.name)}
                    className="flex w-full items-baseline justify-between gap-2 rounded-sm px-2 py-1 text-left text-xs transition-colors duration-150 hover:bg-foreground/8 aria-pressed:bg-foreground/8 disabled:pointer-events-none disabled:opacity-50"
                  >
                    <span className="min-w-0 truncate">{caseName}</span>
                    <span className="shrink-0 tabular-nums text-muted-foreground">{stated}</span>
                  </button>
                )
              })}
            </div>
            <DropdownMenuSeparator />
            <DropdownMenuItem aria-label={repeat} title={repeat} onSelect={again}>
              Run again
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={fresh}>{NEW_CALCULATION}</DropdownMenuItem>
          </div>
        </DropdownMenuContent>
      </DropdownMenu>
      {labelled ? (
        <Button size="sm" variant="ghost" onClick={open} className="shrink-0">
          <ExternalLink className="size-3.5" /> Open result
        </Button>
      ) : (
        <IconButton label="Open result" onClick={open}>
          <ExternalLink />
        </IconButton>
      )}
    </>
  )
}

/** The canvas's first group: one chip naming the latest successful calculation's method or category and the
 * score of the state the canvas shows, opening its cases, its provenance and its actions, beside the way to
 * open its result. */
export function ResultBand({ systemId }: { systemId: string }) {
  const band = useBand(systemId)
  return (
    <div role="group" aria-label="Result band" className="contents">
      {band === null ? <CalculateButton systemId={systemId} /> : <Row systemId={systemId} band={band} />}
    </div>
  )
}
