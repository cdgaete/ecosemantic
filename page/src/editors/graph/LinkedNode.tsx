import { Handle, Position, useStore, type NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { useSystems } from '@/api/queries'
import { TreatsWaste } from '@/editors/TreatsWaste'
import { formatAmount, shortHash } from '@/lib/format'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'
import { Icon } from '@/window/Icon'
import type { LinkedNodeType } from './build'
import { CardToolbar, LinkedMenuItems } from './CardMenu'
import { detailAt } from './layout'

function LinkedNodeComponent({ id, data, selected }: NodeProps<LinkedNodeType>) {
  const systems = useSystems()
  const system = systems.data?.value.find((s) => s.id === data.productSystemId)
  const name = system?.name ?? data.productSystemId
  const detail = useStore((s) => detailAt(s.transform[2]))
  const noProcessChosen = useUi((s) => s.chosenProcess === null)
  const { placement, card } = data
  const output = placement.scaled === null ? undefined : Object.values(placement.scaled)[0]
  const target = data.atHash === null ? paths.system(data.productSystemId) : paths.version(data.productSystemId, data.atHash)
  return (
    <>
      <CardToolbar size={{ width: card.width, height: placement.height }} shown={selected && noProcessChosen}>
        <LinkedMenuItems to={target} node={id} />
      </CardToolbar>
      <div style={{ width: card.width, height: placement.height }} className="overflow-hidden rounded-xl outline outline-[1.5px] -outline-offset-[1.5px] outline-dashed outline-node-border bg-muted/40 text-xs shadow-sm">
        <Handle type="source" position={Position.Right} id="out" style={{ top: placement.output }} className="!bg-link-stroke" />
        <div
          style={{ height: card.header_height }}
          className={cn(
            'grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 overflow-hidden px-3 font-semibold leading-snug',
            detail === 'rows' ? 'content-start items-start py-1' : 'content-start items-start py-3 text-2xl',
          )}
        >
          <Icon name="system" />
          <AppLink to={target} title={name} className={cn('min-w-0 break-words hover:underline nodrag nopan', detail === 'rows' && system?.treats_waste === true ? 'line-clamp-1' : 'line-clamp-2')}>
            {name}
          </AppLink>
          {detail === 'rows' && system?.treats_waste === true ? (
            <span className="col-start-2 row-start-2">
              <TreatsWaste />
            </span>
          ) : null}
        </div>
        {detail === 'rows' ? (
          <div style={{ height: card.row_height + 2 * card.section_padding, padding: card.section_padding }} className="flex items-center gap-2 px-3 text-muted-foreground shadow-[inset_0_1px_0_rgb(var(--node-border))]">
            <span className="font-mono">{shortHash(data.atHash)}</span>
            <span>{data.case === null ? 'base values' : `case ${data.case}`}</span>
            {output === undefined ? null : <span className="ml-auto tabular-nums text-foreground">{formatAmount(output)}</span>}
          </div>
        ) : null}
      </div>
    </>
  )
}

export const LinkedNode = memo(LinkedNodeComponent)
