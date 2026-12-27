import { useRef } from 'react'
import type { HydratedGraph, ReportWords } from '@/api/types'
import { useWidth } from '@/window/useWidth'
import { POINT, boxStyle, described, drawnAt, headOf, lineOf } from './graph'

const BOX = 'absolute flex flex-col justify-between gap-y-1 rounded-sm border bg-muted px-1.5 py-1 text-center'
const BAND = 'absolute flex items-center justify-between gap-2 rounded-sm border border-t-2 bg-muted px-2'

/** One model as its stages: the drawing where the server lays it out and the width holds it, the stages as a list otherwise, and the line its figures are read by under either. */
export function StageGraph({ block, words, name }: { block: HydratedGraph; words: ReportWords; name: string }) {
  const held = useRef<HTMLDivElement>(null)
  const width = useWidth(held)
  const drawing = drawnAt(block.layout, width)
  const graph = block.graph
  if (graph === null) return null
  const alternative = described(block, words.supplies)
  const placed = (drawing === null ? [] : drawing.stages).map((stage) => {
    const node = graph.nodes.find((one) => one.key === stage.key)
    if (node === undefined) throw new Error('the layout draws the stage ' + stage.key + ' the graph does not hold')
    return { stage, node }
  })
  const description = block.id + '-described'
  const rows = (
    <ul role="list" aria-label={name} className="flex flex-col gap-1 text-xs">
      {graph.nodes.map((node) => (
        <li key={node.key} className="flex flex-wrap items-baseline gap-x-2">
          <span className="font-medium">{node.label}</span>
          <span className="tabular-nums">{node.listed}</span>
          {block.supplies[node.key] === undefined || block.supplies[node.key] === '' ? null : (
            <span className="text-muted-foreground">{words.supplies + ': ' + block.supplies[node.key]}</span>
          )}
        </li>
      ))}
    </ul>
  )
  return (
    <div ref={held} className="flex flex-col gap-2">
      {drawing === null ? (
        rows
      ) : (
        <>
          <p id={description} className="sr-only">
            {alternative}
          </p>
          <div
            role="img"
            aria-label={name}
            aria-describedby={description}
            className="relative w-full"
            style={{ height: drawing.height + 'pt' }}
          >
            <svg
              className="pointer-events-none absolute inset-0 h-full w-full"
              viewBox={'0 0 ' + width + ' ' + drawing.height * POINT}
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              {drawing.arrows.map((arrow) => (
                <g key={arrow.provider + '>' + arrow.consumer}>
                  <polyline points={lineOf(arrow, width)} fill="none" strokeWidth={1} vectorEffect="non-scaling-stroke" className="stroke-link-stroke" />
                  <polygon points={headOf(arrow, width)} className="fill-link-stroke" />
                </g>
              ))}
            </svg>
            {placed.map(({ stage, node }) =>
              stage.band ? (
                <div key={stage.key} data-stage={stage.key} style={boxStyle(stage)} className={BAND + (node.separate || !node.named ? ' border-dashed' : '')}>
                  <span className="break-words font-medium [overflow-wrap:anywhere]">{stage.lines.join(' ')}</span>
                  <span className="text-xs font-semibold tabular-nums text-accent">{node.printed}</span>
                </div>
              ) : (
                <div key={stage.key} data-stage={stage.key} style={boxStyle(stage)} className={BOX + (node.separate || !node.named ? ' border-dashed' : '')}>
                  <span className="break-words text-[11px] font-medium [overflow-wrap:anywhere]">{stage.lines.join(' ')}</span>
                  <span className="text-xs font-semibold tabular-nums text-accent">{node.printed}</span>
                </div>
              ),
            )}
          </div>
        </>
      )}
      <p className="text-xs text-muted-foreground">{block.note}</p>
    </div>
  )
}
