import { Handle, Position, useStore, type NodeProps } from '@xyflow/react'
import { memo, type CSSProperties, type ReactNode } from 'react'
import type { CardGeometry, Exchange } from '@/api/types'
import { ExchangeWord } from '@/editors/ExchangeWord'
import { TreatsWaste } from '@/editors/TreatsWaste'
import { exchangeWord } from '@/editors/exchangeColumns'
import { formatAmount, formatShare } from '@/lib/format'
import { paths } from '@/lib/paths'
import { rowsOf } from '@/lib/placement'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'
import { DetailLink } from '@/window/DetailLink'
import { Icon, type IconName } from '@/window/Icon'
import type { ProcessNodeType } from './build'
import { CardToolbar, ProcessMenuItems } from './CardMenu'
import { detailAt } from './layout'

function iconOf(exchange: Exchange): IconName {
  if (exchange.type === 'elementary') return 'elementary'
  if (exchange.input?.kind === 'foreground') return 'process'
  return 'product'
}

function foldLabel(hidden: Exchange[]): string {
  const idle = hidden.filter((e) => e.amount === 0).length
  return `Show ${hidden.length} more inputs${idle > 0 ? `, ${idle} of them at zero` : ''}`
}

function FoldRow({ label, height, onClick }: { label: string; height: number; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      style={{ height, lineHeight: `${height}px` }}
      className="nodrag nopan block w-full rounded-md text-center text-muted-foreground hover:bg-foreground/8 hover:text-foreground"
    >
      {label}
    </button>
  )
}

function FoldToggle({ expanded, top, height, onClick }: { expanded: boolean; top: number; height: number; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-expanded={expanded}
      aria-label={expanded ? 'Collapse the rows' : 'Expand the rows'}
      title={expanded ? 'Collapse the rows' : 'Expand the rows'}
      style={{ top, height }}
      className="nodrag nopan absolute right-2 flex items-center rounded-sm px-1 text-xs text-muted-foreground hover:bg-foreground/8 hover:text-foreground"
    >
      {expanded ? '▾' : '▸'}
    </button>
  )
}

function amountCell(exchange: Exchange, scaled: Record<string, number> | null, values: boolean): ReactNode {
  if (scaled !== null) {
    const value = scaled[exchange.id]
    if (value === undefined) return <span title="No scaled amount for this row">?</span>
    if (exchange.formula && !values) return <span title={exchange.formula}>ƒ {formatAmount(value)}</span>
    return <span title={exchange.formula ?? undefined}>{formatAmount(value)}</span>
  }
  if (exchange.formula && !values) return <span title={exchange.formula}>ƒ</span>
  return <span title={exchange.formula ?? undefined}>{formatAmount(exchange.amount)}</span>
}

function Row({ exchange, systemId, hot, scaled, card }: { exchange: Exchange; systemId: string; hot: boolean; scaled: Record<string, number> | null; card: CardGeometry }) {
  const values = useUi((s) => s.formulaValues)
  const amount = amountCell(exchange, scaled, values)
  const name =
    exchange.input?.kind === 'background' ? (
      <DetailLink to={paths.dataset(systemId, exchange.input.database, exchange.input.id)} title={exchange.name} className="min-w-[33%] truncate hover:underline nodrag nopan">
        {exchange.name}
      </DetailLink>
    ) : exchange.input?.kind === 'foreground' ? (
      <DetailLink to={paths.process(systemId, exchange.input.code)} title={exchange.name} className="min-w-[33%] truncate hover:underline nodrag nopan">
        {exchange.name}
      </DetailLink>
    ) : (
      <span title={exchange.name} className="min-w-[33%] truncate">
        {exchange.name}
      </span>
    )
  return (
    <div
      data-zero={exchange.amount === 0}
      style={{ height: card.row_height }}
      className={cn(
        exchangeWord(exchange) === null ? 'grid-cols-[16px_minmax(0,1fr)_auto_auto]' : 'grid-cols-[16px_minmax(0,1fr)_auto_auto_auto]',
        'grid items-center gap-2 rounded-md px-1',
        exchange.type === 'production' && 'font-semibold',
        exchange.amount === 0 && 'text-muted-foreground opacity-60',
        hot && 'flash shadow-[0_0_0_2px_rgb(var(--highlight))]',
      )}
    >
      <Icon name={iconOf(exchange)} />
      {name}
      <ExchangeWord exchange={exchange} compact />
      <span className="text-right tabular-nums">{amount}</span>
      <span className="text-muted-foreground">{exchange.unit}</span>
    </div>
  )
}

function ProcessNodeComponent({ data }: NodeProps<ProcessNodeType>) {
  const { process, reference, hot, hotExchanges, outline, systemId, placement, card, own, supplies, rows } = data
  const { inputs, outputs } = rowsOf(process, placement)
  const detail = useStore((s) => detailAt(s.transform[2]))
  const chosen = useUi((s) => s.chosenProcess === process.id)
  const listed = inputs.slice(0, placement.shown_inputs)
  const hidden = inputs.slice(placement.shown_inputs)
  const listedOutputs = outputs.slice(0, placement.shown_outputs)
  const hiddenOutputs = outputs.slice(placement.shown_outputs)
  const foldable = placement.folded_inputs + placement.folded_outputs > 0
  const expand = () => rows.toggle(placement.code)
  return (
    <>
      <CardToolbar size={{ width: card.width, height: placement.height }} shown={chosen}>
        <ProcessMenuItems systemId={systemId} process={process} />
      </CardToolbar>
      <div
        style={{ width: card.width, height: placement.height, ...(outline ? ({ '--outline': outline } as CSSProperties) : {}) }}
        data-chosen={chosen || undefined}
        className={cn(
          'overflow-hidden rounded-xl bg-background text-xs shadow-sm outline outline-[1.5px] -outline-offset-[1.5px] outline-node-border',
          reference && 'outline-[2.5px] -outline-offset-[2.5px]',
          hot && !outline && 'shadow-[0_0_0_3px_rgb(var(--highlight))]',
          outline && 'shadow-[0_0_0_3px_var(--outline)]',
        )}
      >
        {placement.inputs.map((port) => (
          <Handle key={port.exchange_id} type="target" position={Position.Left} id={port.exchange_id} style={{ top: port.y }} className="!bg-link-stroke" />
        ))}
        <Handle type="source" position={Position.Right} id="out" style={{ top: placement.output }} className="!bg-link-stroke" />
        <div
          style={{ height: detail === 'rows' ? card.header_height : '100%' }}
          className={cn(
            'grid grid-cols-[auto_minmax(0,1fr)_auto] gap-x-2 overflow-hidden px-3 font-semibold leading-snug',
            detail === 'rows' ? 'content-start items-start py-1' : 'content-start items-start py-3 text-2xl',
          )}
        >
          <Icon name="process" />
          <DetailLink to={paths.process(systemId, process.code)} data-title title={process.name} className={cn('min-w-0 hover:underline nodrag nopan', detail === 'rows' ? 'line-clamp-1 break-all' : 'line-clamp-3 [overflow-wrap:anywhere]')}>
            {process.name}
          </DetailLink>
          <span className="shrink-0 rounded-full bg-muted px-1.5 font-normal text-muted-foreground">{process.location}</span>
          {supplies === null && !(detail === 'rows' && process.treats_waste) ? null : (
            <span className="col-span-2 col-start-2 row-start-2 flex min-w-0 items-center gap-1.5 text-xs font-normal leading-tight text-muted-foreground">
              {supplies === null ? null : <span className="min-w-0">{'supplies ' + supplies.processes + ' processes in ' + supplies.stages + ' stages'}</span>}
              {detail === 'rows' && process.treats_waste ? <TreatsWaste /> : null}
            </span>
          )}
        </div>
        {detail === 'rows' ? (
          <>
            <div style={{ paddingTop: card.section_padding, paddingBottom: card.section_padding }} className="relative px-2">
              <div style={{ height: card.section_label }} className="px-1 text-xs text-muted-foreground">›› Input flows</div>
              {foldable ? <FoldToggle expanded={rows.expanded} top={card.section_padding} height={card.section_label} onClick={expand} /> : null}
              {listed.map((e) => (
                <Row key={e.id} exchange={e} systemId={systemId} hot={hotExchanges.includes(e.id)} scaled={placement.scaled} card={card} />
              ))}
              {hidden.length > 0 ? <FoldRow label={foldLabel(hidden)} height={card.row_height} onClick={expand} /> : null}
            </div>
            <div style={{ paddingTop: card.section_padding, paddingBottom: card.section_padding }} className="relative px-2 shadow-[inset_0_1px_0_rgb(var(--node-border))]">
              <div style={{ height: card.section_label }} className="px-1 text-right text-xs text-muted-foreground">Output flows ››</div>
              {listedOutputs.map((e) => (
                <Row key={e.id} exchange={e} systemId={systemId} hot={hotExchanges.includes(e.id)} scaled={placement.scaled} card={card} />
              ))}
              {hiddenOutputs.length > 0 ? <FoldRow label={`Show ${hiddenOutputs.length} more outputs`} height={card.row_height} onClick={expand} /> : null}
            </div>
          </>
        ) : null}
      </div>
      {own !== null ? (
        <span
          data-own
          title={`Own part: ${formatAmount(own.score)} ${own.unit}, ${formatShare(own.fraction)}`}
          className="nodrag nopan absolute bottom-0 right-1 z-10 translate-y-1/2 rounded-full border bg-background px-1.5 text-xs tabular-nums shadow-[0_0_0_2px_rgb(var(--background))]"
        >
          own {formatAmount(own.score)}
        </span>
      ) : null}
      {chosen ? <div aria-hidden data-selection className="pointer-events-none absolute inset-0 rounded-xl outline outline-2 outline-dashed outline-foreground outline-offset-[6px]" /> : null}
    </>
  )
}

export const ProcessNode = memo(ProcessNodeComponent)
