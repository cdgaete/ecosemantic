import { BaseEdge, EdgeLabelRenderer, Handle, Position, getStraightPath, useStore, type EdgeProps, type NodeProps } from '@xyflow/react'
import { memo } from 'react'
import type { StageNodeType } from './build'
import { placeRows, scaledBack, wayAt, type DrawnStageLabel } from './stageLabels'

function StageBoxComponent({ data, width, height }: NodeProps<StageNodeType>) {
  return (
    <div
      data-stage={data.stage}
      style={{ width, height, backgroundColor: data.fill, borderColor: data.line }}
      className="pointer-events-none relative overflow-hidden rounded-xl border-[1.5px]"
    >
      <Handle id="in" type="target" position={Position.Left} isConnectable={false} className="!size-0 !border-0 !opacity-0" />
      <Handle id="out" type="source" position={Position.Right} isConnectable={false} className="!size-0 !border-0 !opacity-0" />
    </div>
  )
}

function StageLabelsComponent({ labels, top }: { labels: DrawnStageLabel[]; top: number }) {
  const zoom = useStore((s) => s.transform[2])
  if (wayAt(labels, zoom) === 'tabs')
    return (
      <EdgeLabelRenderer>
        {labels.map((label) => (
          <span
            key={label.stage}
            data-stage-tab={label.stage}
            style={{
              position: 'absolute',
              left: 0,
              top: 0,
              maxWidth: label.region.width * zoom,
              transform: scaledBack(label.region.x, label.region.y, zoom),
              transformOrigin: '0 0',
              backgroundColor: label.colour,
            }}
            className="pointer-events-none rounded-tl-xl rounded-r-md px-2 py-0.5 text-xs font-semibold text-background"
          >
            {label.text}
          </span>
        ))}
      </EdgeLabelRenderer>
    )
  const placed = placeRows(labels, zoom, top)
  const byStage = new Map(labels.map((label) => [label.stage, label]))
  return (
    <EdgeLabelRenderer>
      {placed.map((pill) => {
        const label = byStage.get(pill.stage)!
        return (
          <div
            key={`leader-${pill.stage}`}
            data-stage-leader={pill.stage}
            style={{
              position: 'absolute',
              left: pill.leader.x - 0.75 / zoom,
              top: pill.leader.top,
              width: 1.5 / zoom,
              height: pill.leader.bottom - pill.leader.top,
              backgroundColor: label.line,
            }}
          />
        )
      })}
      {placed.map((pill) => {
        const label = byStage.get(pill.stage)!
        return (
          <div
            key={pill.stage}
            data-stage-pill={pill.stage}
            title={label.text}
            style={{
              position: 'absolute',
              left: 0,
              top: 0,
              width: pill.width,
              transform: scaledBack(pill.x, pill.y, zoom),
              transformOrigin: '0 0',
              backgroundColor: label.colour,
            }}
            className="pointer-events-auto rounded-lg px-2 py-0.5 text-center text-xs text-background"
          >
            <span className="sr-only">{label.text}</span>
            <span aria-hidden className="block">
              <span className="font-semibold truncate block">{label.stage}</span>
              {label.share === null ? null : <span className="tabular-nums block">{label.share}</span>}
            </span>
          </div>
        )
      })}
    </EdgeLabelRenderer>
  )
}

function TetherEdgeComponent({ id, style, sourceX, sourceY, targetX, targetY }: EdgeProps) {
  const [path] = getStraightPath({ sourceX, sourceY, targetX, targetY })
  return <BaseEdge id={id} path={path} style={style} interactionWidth={0} />
}

export const StageBox = memo(StageBoxComponent)

export const StageLabels = memo(StageLabelsComponent)

export const TetherEdge = memo(TetherEdgeComponent)
