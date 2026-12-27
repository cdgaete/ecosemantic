import type { CSSProperties, ReactNode } from 'react'
import type { BandMark, Bar, BarsChart, Chart as ChartData, DistributionChart, DistributionPanel, IntervalChart, Point, PointPanel, PointsChart, ReportWords, Step, StepsChart, Tick, WaterfallChart } from '@/api/types'

function percent(fraction: number): string {
  return Number((fraction * 100).toFixed(12)) + '%'
}

function extent(start: number, end: number): { left: string; width: string } {
  const low = start < end ? start : end
  const high = start < end ? end : start
  return { left: percent(low), width: percent(high - low) }
}

function verticalExtent(start: number, end: number): { bottom: string; height: string } {
  const low = start < end ? start : end
  const high = start < end ? end : start
  return { bottom: percent(low), height: percent(high - low) }
}

function tickFigureStyle(at: number): { transform: string } {
  return { transform: 'translateX(' + -100 * at + '%)' }
}

function tickStyle(at: number): { transform: string } {
  if (at >= 0.06 && at <= 0.94) return { transform: 'translateX(-50%)' }
  return tickFigureStyle(at)
}

function ticks(scale: BarsChart['panels'][number]['scale']): ReactNode {
  return (
    <>
      {scale.ticks.map((tick) => (
        <span key={tick.at + tick.printed} className="chart-tick absolute top-0" style={{ left: percent(tick.at) }}>
          <span className="chart-tick-mark block h-1 w-px bg-muted-foreground/70" />
          <span className="chart-tick-figure absolute top-1 text-[10px] whitespace-nowrap tabular-nums text-muted-foreground" style={tickStyle(tick.at)}>
            {tick.printed}
          </span>
        </span>
      ))}
    </>
  )
}

function barsRowsName(bars: Bar[]): string {
  return bars.map((bar) => bar.label + ': ' + [bar.printed, bar.share].filter((part) => part !== '').join(', ')).join('; ')
}

function barsPanelName(heading: string, rows: string): string {
  if (rows === '') return ''
  return heading === '' ? rows : heading + ': ' + rows
}

function barsName(chart: BarsChart, words: ReportWords): string {
  const panels = chart.panels.map((panel) => barsPanelName(panel.heading, barsRowsName(panel.bars))).join('; ')
  const separate = chart.panels
    .map((panel) => barsPanelName(panel.heading, barsRowsName(panel.separate)))
    .filter((part) => part !== '')
    .join('; ')
  const held = chart.total === '' ? panels : panels === '' ? words.total + ': ' + chart.total : panels + '; ' + words.total + ': ' + chart.total
  if (separate === '') return held
  return held === '' ? separate : held + '; ' + separate
}

function Bars({ chart, words }: { chart: BarsChart; words: ReportWords }): ReactNode {
  return (
    <div role="img" aria-label={barsName(chart, words)} className="chart flex flex-col gap-2 text-xs">
      {chart.panels.map((panel, panelAt) => {
        const bars = [...panel.bars, ...panel.separate]
        const hasCredit = bars.some((bar) => bar.credit)
        const hasShare = bars.some((bar) => bar.share !== '')
        const columns = 'minmax(0, 1fr) minmax(0, 2.5fr) auto' + (hasShare ? ' auto' : '')
        const narrowColumns = 'minmax(0, 1fr) auto' + (hasShare ? ' auto' : '')
        const last = panelAt === chart.panels.length - 1
        const showsTotal = last && chart.total !== ''
        const barRow = (bar: Bar, row: number, separateRow: number | null) => {
          const place = extent(bar.start, bar.end)
          const separate = separateRow !== null
          const style = (separate ? { '--row': row, '--separate-row': separateRow } : { '--row': row }) as unknown as CSSProperties
          return (
            <div key={bar.key} className={separate ? 'chart-separate-row' : undefined} style={{ display: 'contents' }}>
              <span className="chart-label break-words" style={style}>
                {bar.label}
              </span>
              <span className="chart-plot relative block w-full" style={style}>
                <span className="chart-track relative block h-2.5 w-full rounded-sm bg-primary/10">
                  {bar.start !== bar.end ? (
                    <span
                      className={'chart-mark bar-min absolute inset-y-0 rounded-sm ' + (bar.credit ? 'chart-credit' + (separate ? ' chart-separate' : '') : separate ? 'chart-separate' : 'bg-primary')}
                      style={place}
                    />
                  ) : null}
                </span>
                {hasCredit && panel.scale.zero !== null ? (
                  <span className="chart-zero-line absolute w-px bg-muted-foreground/70" style={{ left: percent(panel.scale.zero) }} />
                ) : null}
              </span>
              <span className="chart-value text-right tabular-nums" style={style}>
                {bar.printed}
              </span>
              {hasShare ? (
                <span className="chart-share text-right tabular-nums text-muted-foreground" style={style}>
                  {bar.share}
                </span>
              ) : null}
            </div>
          )
        }
        return (
          <div key={panelAt} className="chart-panel flex flex-col gap-1">
            {panel.heading === '' ? null : <p className="text-[11px] text-muted-foreground">{panel.heading}</p>}
            <div
              className="chart-bars-grid grid items-center gap-x-2"
              style={{ gridTemplateColumns: columns, '--rows': panel.bars.length, '--narrow-columns': narrowColumns } as CSSProperties}
            >
              {panel.bars.map((bar, rowAt) => barRow(bar, rowAt + 1, null))}
              {showsTotal ? (
                <>
                  <span className="chart-total-rule border-t" />
                  <span className="chart-total-word text-muted-foreground">
                    {words.total}
                  </span>
                  <span className="chart-total-value text-right font-semibold tabular-nums">
                    {chart.total}
                  </span>
                </>
              ) : null}
              {panel.separate.map((bar, separateAt) =>
                barRow(bar, panel.bars.length + (showsTotal ? 3 : 1) + separateAt, panel.bars.length + (showsTotal ? 2 : 1) + separateAt),
              )}
            </div>
          </div>
        )
      })}
    </div>
  )
}

function intervalsName(chart: IntervalChart): string {
  return chart.rows
    .map((row) => row.label + ': ' + chart.heads.map((head, at) => head + ' ' + row.printed[at] + (at === 0 && chart.unit !== null ? ' ' + chart.unit : '')).join(', '))
    .join('; ')
}

function Intervals({ chart }: { chart: IntervalChart }): ReactNode {
  return (
    <div role="img" aria-label={intervalsName(chart)} className="chart flex flex-col gap-1 text-xs">
      <div className="chart-interval-grid grid items-center gap-x-2 gap-y-1">
        <div style={{ display: 'contents' }}>
          {chart.heads.map((head, at) => (
            <span key={head + at} className={'chart-head chart-figure chart-figure-' + (at + 1) + ' flex flex-col text-right text-[11px] text-muted-foreground'}>
              <span className="font-semibold">{head}</span>
              {at === 0 && chart.unit !== null ? <span className="text-muted-foreground">{chart.unit}</span> : null}
            </span>
          ))}
        </div>
        {chart.rows.map((row) => {
          const span = extent(row.low, row.high)
          return (
            <div key={row.key} style={{ display: 'contents' }}>
              <span className="chart-label break-words">
                {row.label}
              </span>
              <span className="chart-plot chart-track relative block h-2.5 w-full rounded-sm bg-primary/10">
                <span className="chart-span absolute inset-y-0 rounded-sm bg-primary/40" style={span} />
                <span className="chart-mid absolute inset-y-0 w-0.5 bg-primary" style={{ left: percent(row.mid) }} />
              </span>
              {row.printed.map((printed, figureAt) => (
                <span key={figureAt} className={'chart-figure chart-figure-' + (figureAt + 1) + ' text-right tabular-nums' + (figureAt === 0 ? '' : ' text-muted-foreground')}>
                  {printed}
                </span>
              ))}
            </div>
          )
        })}
        <div style={{ display: 'contents' }}>
          <span className="chart-interval-axis relative h-4">
            {ticks(chart.scale)}
          </span>
        </div>
      </div>
    </div>
  )
}

function stepsName(chart: StepsChart | WaterfallChart, words: ReportWords): string {
  const rows = [
    chart.base_label + ': ' + chart.base.printed,
    ...chart.steps.map((step) => step.label + ': ' + words.variation + ' ' + step.printed + ', ' + words.running + ' ' + step.running),
    chart.other_label + ': ' + chart.other.printed,
  ]
  return rows.join('; ')
}

function DifferenceRows({
  base,
  other,
  baseLabel,
  otherLabel,
  steps,
  words,
  className,
}: {
  base: Tick
  other: Tick
  baseLabel: string
  otherLabel: string
  steps: Step[]
  words: ReportWords
  className: string
}): ReactNode {
  return (
    <div className={className + ' grid'}>
      <div style={{ display: 'contents' }}>
        <span className="chart-head chart-head-label chart-cell text-[11px] font-semibold text-muted-foreground">{words.stage}</span>
        <span className="chart-head chart-head-plot" />
        <span className="chart-head chart-head-change chart-cell chart-cell-figure text-right text-[11px] font-semibold text-muted-foreground">{words.variation}</span>
        <span className="chart-head chart-head-running chart-cell chart-cell-figure text-right text-[11px] font-semibold text-muted-foreground">{words.running}</span>
      </div>
      {[
        { key: 'base', label: baseLabel, tick: base, above: false },
        ...steps.map((step) => ({ key: step.key, step })),
        { key: 'other', label: otherLabel, tick: other, above: true },
      ].map((entry) => {
        if ('step' in entry) {
          const step = entry.step
          return (
            <div key={'step-' + step.key} style={{ display: 'contents' }}>
              <span className="chart-label chart-cell break-words">{step.label}</span>
              <span className="chart-plot chart-plot-cell chart-track relative block w-full">
                <span className="chart-connector absolute top-0 bottom-1/2 w-px bg-muted-foreground/60" style={{ left: percent(step.start) }} />
                <span className="chart-connector absolute top-1/2 bottom-0 w-px bg-muted-foreground/60" style={{ left: percent(step.end) }} />
                {step.start === step.end ? (
                  <span
                    className="chart-mark chart-step-zero absolute top-1/2 size-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-primary bg-background"
                    style={{ left: percent(step.start) }}
                  />
                ) : (
                  <span
                    className={'chart-mark chart-step bar-min absolute top-1/2 h-1.5 -translate-y-1/2 rounded-sm ' + (step.rises ? 'chart-rise' : 'chart-credit')}
                    style={extent(step.start, step.end)}
                  />
                )}
              </span>
              <span className="chart-change chart-cell chart-cell-figure text-right tabular-nums">{step.printed}</span>
              <span className="chart-running chart-cell chart-cell-figure text-right font-semibold tabular-nums">{step.running}</span>
            </div>
          )
        }
        const tick = entry.tick as Tick
        const tinted = entry.key === 'base' ? ' chart-base-cell bg-muted/60' : ''
        return (
          <div key={entry.key} style={{ display: 'contents' }}>
            <span className={'chart-label chart-cell break-words' + tinted}>{entry.label}</span>
            <span className={'chart-plot chart-plot-cell chart-track relative block w-full' + tinted}>
              <span
                className={'chart-connector absolute w-px bg-muted-foreground/60 ' + (entry.above ? 'top-0 bottom-1/2' : 'top-1/2 bottom-0')}
                style={{ left: percent(tick.at) }}
              />
              <span
                className="chart-marker chart-mark absolute top-1/2 size-1.5 -translate-x-1/2 -translate-y-1/2 rounded-none bg-primary"
                style={{ left: percent(tick.at) }}
              />
            </span>
            <span className={'chart-change chart-cell chart-cell-figure' + tinted} />
            <span className={'chart-running chart-cell chart-cell-figure text-right font-semibold tabular-nums' + tinted}>{tick.printed}</span>
          </div>
        )
      })}
    </div>
  )
}

function Steps({ chart, words }: { chart: StepsChart; words: ReportWords }): ReactNode {
  return (
    <div role="img" aria-label={stepsName(chart, words)} className="chart flex flex-col gap-1 text-xs">
      <DifferenceRows
        base={chart.base}
        other={chart.other}
        baseLabel={chart.base_label}
        otherLabel={chart.other_label}
        steps={chart.steps}
        words={words}
        className="chart-steps-grid"
      />
    </div>
  )
}

function waterfallLines(chart: WaterfallChart, label: string): string[] {
  const lines = chart.lines[label]
  if (lines === undefined) throw new Error('the waterfall holds no lines for ' + label)
  return lines
}

function waterfallLabelCell(chart: WaterfallChart, label: string): ReactNode {
  return (
    <span className="chart-waterfall-label flex flex-col items-center text-[11px]">
      {waterfallLines(chart, label).map((line, at) => (
        <span key={at} className="chart-waterfall-label-line block text-center break-words">
          {line}
        </span>
      ))}
    </span>
  )
}

function Waterfall({ chart, words }: { chart: WaterfallChart; words: ReportWords }): ReactNode {
  const columns = chart.steps.length + 2
  return (
    <div role="img" aria-label={stepsName(chart, words)} className="chart flex flex-col gap-2 text-xs">
      <div className="chart-waterfall-wide">
        <div className="chart-waterfall-grid grid items-center" style={{ gridTemplateColumns: 'repeat(' + columns + ', minmax(0, 1fr))' }}>
          <div style={{ display: 'contents' }}>
            <span className="chart-waterfall-plot chart-track relative block w-full">
              <span className="chart-waterfall-inner absolute inset-x-0 top-5 bottom-5">
                {chart.steps.length === 0 ? null : (
                  <span
                    className="chart-connector absolute border-t border-dashed border-muted-foreground/60"
                    style={{ bottom: percent(chart.base.at), left: '50%', right: '-20%' }}
                  />
                )}
                <span
                  className="chart-waterfall-figure absolute inset-x-0 text-center text-[11px] font-semibold tabular-nums"
                  style={{ bottom: 'calc(' + percent(chart.base.at) + ' + 8px)' }}
                >
                  {chart.base.printed}
                </span>
                <span
                  className="chart-mark chart-waterfall-end absolute left-1/2 size-2 translate-y-1/2 -translate-x-1/2 rounded-full bg-primary"
                  style={{ bottom: percent(chart.base.at) }}
                />
              </span>
            </span>
            {chart.steps.map((step, stepAt) => {
              const high = step.start < step.end ? step.end : step.start
              const low = step.start < step.end ? step.start : step.end
              const last = stepAt === chart.steps.length - 1
              return (
                <span key={step.key} className="chart-waterfall-plot chart-track relative block w-full">
                  <span className="chart-waterfall-inner absolute inset-x-0 top-5 bottom-5">
                    <span
                      className="chart-connector absolute border-t border-dashed border-muted-foreground/60"
                      style={{ bottom: percent(step.end), left: '80%', right: last ? '-50%' : '-20%' }}
                    />
                    {step.rises ? (
                      <span
                        className="chart-waterfall-figure absolute inset-x-0 text-center text-[11px] tabular-nums"
                        style={{ bottom: 'calc(' + percent(high) + ' + 4px)' }}
                      >
                        {step.printed}
                      </span>
                    ) : (
                      <span
                        className="chart-waterfall-figure absolute inset-x-0 text-center text-[11px] tabular-nums"
                        style={{ top: 'calc(100% - ' + percent(low) + ' + 4px)' }}
                      >
                        {step.printed}
                      </span>
                    )}
                    <span
                      className={'chart-mark chart-waterfall-step bar-min absolute left-1/2 w-3/5 -translate-x-1/2 rounded-sm ' + (step.rises ? 'chart-rise' : 'chart-credit')}
                      style={verticalExtent(step.start, step.end)}
                    />
                  </span>
                </span>
              )
            })}
            <span className="chart-waterfall-plot chart-track relative block w-full">
              <span className="chart-waterfall-inner absolute inset-x-0 top-5 bottom-5">
                <span
                  className="chart-waterfall-figure absolute inset-x-0 text-center text-[11px] font-semibold tabular-nums"
                  style={{ bottom: 'calc(' + percent(chart.other.at) + ' + 8px)' }}
                >
                  {chart.other.printed}
                </span>
                <span
                  className="chart-mark chart-waterfall-end absolute left-1/2 size-2 translate-y-1/2 -translate-x-1/2 rounded-full bg-primary"
                  style={{ bottom: percent(chart.other.at) }}
                />
              </span>
            </span>
          </div>
          <div style={{ display: 'contents' }}>
            {waterfallLabelCell(chart, chart.base_label)}
            {chart.steps.map((step) => (
              <span key={step.key} style={{ display: 'contents' }}>
                {waterfallLabelCell(chart, step.label)}
              </span>
            ))}
            {waterfallLabelCell(chart, chart.other_label)}
          </div>
        </div>
      </div>
      <div className="chart-waterfall-rows">
        <DifferenceRows
          base={chart.base}
          other={chart.other}
          baseLabel={chart.base_label}
          otherLabel={chart.other_label}
          steps={chart.steps}
          words={words}
          className="chart-steps-grid chart-waterfall-rows-grid"
        />
      </div>
    </div>
  )
}

function pointsName(chart: PointsChart, words: ReportWords): string {
  return chart.panels
    .map((panel) => {
      const bands = panel.bands
        .map((band) => {
          const named = [band.title, band.note].filter((part) => part !== '').join(' — ')
          const rows = band.points
            .map((point) => {
              const figures = [point.printed]
              if (point.base) figures.push(words.base)
              else if (point.change !== '') figures.push(point.change)
              return point.label + ': ' + figures.join(', ')
            })
            .join('; ')
          return (named === '' ? '' : named + ': ') + rows
        })
        .join('; ')
      const label = [panel.heading, panel.unit].filter((part) => part !== '').join(' ')
      return (label === '' ? '' : label + ': ') + bands
    })
    .join('; ')
}

function PointMark({ point, mark }: { point: Point; mark: BandMark }): ReactNode {
  if (point.at === null) return null
  const place = { left: percent(point.at) }
  const centred = 'chart-mark absolute top-1/2 -translate-x-1/2 -translate-y-1/2 '
  if (point.base) return <span className={centred + 'chart-mark-square size-2 rounded-none bg-primary'} style={place} />
  if (mark === 'dot') return <span className={centred + 'chart-mark-dot size-2 rounded-full bg-primary'} style={place} />
  if (mark === 'diamond') {
    return <span className={centred + 'chart-mark-diamond size-2 rotate-45 border border-primary bg-background'} style={place} />
  }
  return (
    <svg className={centred + 'chart-mark-triangle size-2.5 text-primary'} style={place} viewBox="0 0 10 10" aria-hidden="true">
      <polygon points="5,0 10,10 0,10" fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  )
}

function PointPanelView({ panel, words }: { panel: PointPanel; words: ReportWords }): ReactNode {
  return (
    <div className="chart-panel flex flex-col gap-1">
      {panel.heading === '' ? null : <p className="text-[11px] text-muted-foreground">{panel.heading}</p>}
      <div className="chart-points-grid grid">
        <div style={{ display: 'contents' }}>
          <span className="chart-head chart-head-label chart-cell text-[11px] font-semibold text-muted-foreground">{words.case}</span>
          <span className="chart-axis chart-head-plot relative block h-5 border-t border-muted-foreground/70">{ticks(panel.scale)}</span>
          <span className="chart-head chart-head-value chart-cell chart-cell-figure text-right text-[11px] font-semibold text-muted-foreground">{panel.unit}</span>
          <span className="chart-head chart-head-point-change chart-cell chart-cell-figure text-right text-[11px] font-semibold text-muted-foreground">{words.change}</span>
        </div>
        {panel.bands.map((band, bandAt) => (
          <div key={bandAt} style={{ display: 'contents' }}>
            {band.title === '' && band.note === '' ? null : (
              <div className="chart-band chart-cell flex flex-wrap items-baseline justify-between gap-x-2" style={{ gridColumn: '1 / -1' }}>
                <span className="text-[11px] font-semibold uppercase text-primary">{band.title}</span>
                {band.note === '' ? null : <span className="text-[11px] text-muted-foreground">{band.note}</span>}
              </div>
            )}
            {band.points.map((point) => {
              const tinted = point.base ? ' chart-base-cell bg-muted/60' : ''
              return (
                <div key={point.key} style={{ display: 'contents' }}>
                  <span className={'chart-label chart-cell break-words' + tinted}>{point.label}</span>
                  <span className={'chart-plot chart-plot-cell chart-track relative block w-full' + tinted}>
                    {panel.scale.ticks.map((tick) => (
                      <span key={tick.at + tick.printed} className="chart-grid-line absolute top-0 bottom-0 border-l border-muted-foreground/20" style={{ left: percent(tick.at) }} />
                    ))}
                    <span className="chart-base-line absolute top-0 bottom-0 border-l border-dashed border-muted-foreground/70" style={{ left: percent(panel.base_at) }} />
                    {point.at === null || point.base || point.change === '' ? null : (
                      <span className="chart-point-line absolute top-1/2 h-px -translate-y-1/2 bg-foreground/60" style={extent(panel.base_at, point.at)} />
                    )}
                    <PointMark point={point} mark={band.mark} />
                  </span>
                  <span className={'chart-value chart-cell chart-cell-figure text-right tabular-nums' + tinted}>{point.printed}</span>
                  <span className={'chart-point-change chart-cell chart-cell-figure text-right tabular-nums' + tinted}>{point.base ? words.base : point.change}</span>
                </div>
              )
            })}
          </div>
        ))}
      </div>
    </div>
  )
}

function Points({ chart, words }: { chart: PointsChart; words: ReportWords }): ReactNode {
  return (
    <div role="img" aria-label={pointsName(chart, words)} className="chart flex flex-col gap-2 text-xs">
      {chart.panels.map((panel, panelAt) => (
        <PointPanelView key={panelAt} panel={panel} words={words} />
      ))}
    </div>
  )
}

function distributionName(chart: DistributionChart, words: ReportWords): string {
  return chart.panels
    .map((panel) => {
      const parts = [
        words.median + ' ' + panel.median.printed,
        panel.low.printed + ' – ' + panel.high.printed + ' · ' + words.central,
      ]
      if (panel.reported !== null) parts.push(words.reported + ' ' + panel.reported.printed)
      parts.push(panel.note)
      return (panel.heading === '' ? '' : panel.heading + ': ') + parts.join('; ')
    })
    .join('; ')
}

function DistributionPanelView({ panel, words }: { panel: DistributionPanel; words: ReportWords }): ReactNode {
  const reported = panel.reported
  const distance = reported === null ? 1 : panel.median.at > reported.at ? panel.median.at - reported.at : reported.at - panel.median.at
  const meet = reported !== null && distance < 0.3
  const narrowBand = panel.high.at - panel.low.at < 0.3
  const bandMiddle = (panel.low.at + panel.high.at) / 2
  const bandOne =
    panel.low.printed + ' – ' + panel.high.printed + ' · ' + words.central
  return (
    <div className="chart-panel flex flex-col gap-1">
      {panel.heading === '' ? null : <p className="text-[11px] text-muted-foreground">{panel.heading}</p>}
      <div className="chart-distribution-grid grid items-center gap-x-2 gap-y-1">
        <div style={{ display: 'contents' }}>
          <div className="chart-distribution-labels relative" style={{ gridColumn: 2, height: meet ? '3.5rem' : '2.5rem' }}>
            {narrowBand ? null : (
              <span className="chart-band-separate absolute inset-0 block">
                <span className="chart-band-low absolute top-0 text-[11px] whitespace-nowrap tabular-nums" style={{ left: percent(panel.low.at), ...tickFigureStyle(panel.low.at) }}>
                  {panel.low.printed}
                </span>
                <span className="chart-band-high absolute top-0 text-[11px] whitespace-nowrap tabular-nums" style={{ left: percent(panel.high.at), ...tickFigureStyle(panel.high.at) }}>
                  {panel.high.printed}
                </span>
                <span className="chart-band-central absolute top-0 text-[11px] whitespace-nowrap" style={{ left: percent(bandMiddle), transform: 'translateX(-50%)' }}>{words.central}</span>
              </span>
            )}
            <span
              className={'chart-band-one absolute top-0 text-[11px] whitespace-nowrap tabular-nums' + (narrowBand ? ' chart-band-alone' : '')}
              style={{ left: percent(bandMiddle), ...tickFigureStyle(bandMiddle) }}
            >
              {bandOne}
            </span>
            <span className="chart-band-mark absolute top-4 block border-t border-primary" style={extent(panel.low.at, panel.high.at)}>
              <span className="chart-band-end absolute top-[-2px] left-0 h-1 border-l border-primary" />
              <span className="chart-band-end absolute top-[-2px] right-0 h-1 border-l border-primary" />
            </span>
            {reported === null ? null : (
              <span
                className="chart-reported-label absolute text-[11px] font-semibold whitespace-nowrap tabular-nums"
                style={{ left: percent(reported.at), top: '1.5rem', ...tickFigureStyle(reported.at) }}
              >
                {words.reported + ' ' + reported.printed}
              </span>
            )}
            <span
              className="chart-median-label absolute text-[11px] font-semibold whitespace-nowrap tabular-nums"
              style={{ left: percent(panel.median.at), top: meet ? '2.5rem' : '1.5rem', ...tickFigureStyle(panel.median.at) }}
            >
              {words.median + ' ' + panel.median.printed}
            </span>
          </div>
        </div>
        <div style={{ display: 'contents' }}>
          <div className="chart-count-column relative h-32 w-max" style={{ gridColumn: 1 }}>
            <span aria-hidden="true" className="invisible flex flex-col items-end">
              {panel.counts.map((tick) => (
                <span key={tick.at + tick.printed} className="whitespace-nowrap">
                  {tick.printed}
                </span>
              ))}
            </span>
            {panel.counts.map((tick) => (
              <span
                key={tick.at + tick.printed}
                className="chart-count-tick absolute right-0 translate-y-1/2 text-[10px] tabular-nums text-muted-foreground"
                style={{ bottom: percent(tick.at) }}
              >
                {tick.printed}
              </span>
            ))}
          </div>
          <div className="chart-distribution-plot chart-track relative block h-32 w-full" style={{ gridColumn: 2 }}>
            {panel.counts.map((tick) => (
              <span key={tick.at + tick.printed} className="chart-count-line absolute right-0 left-0 border-t border-muted-foreground/20" style={{ bottom: percent(tick.at) }} />
            ))}
            {panel.bins.map((bin, binAt) =>
              bin[2] > 0 ? (
                <span
                  key={binAt}
                  className="chart-mark chart-bin bar-min absolute bottom-0 bg-primary/70"
                  style={{ left: percent(bin[0]), width: percent(bin[1] - bin[0]), height: percent(bin[2]) }}
                />
              ) : null,
            )}
            <span className="chart-median absolute top-0 bottom-0 w-px bg-primary" style={{ left: percent(panel.median.at) }} />
            {reported === null ? null : (
              <span className="chart-reported absolute top-0 bottom-0 border-l border-dashed border-primary" style={{ left: percent(reported.at) }} />
            )}
          </div>
        </div>
        <div style={{ display: 'contents' }}>
          <span className="chart-distribution-axis chart-interval-axis relative block h-5">{ticks(panel.scale)}</span>
        </div>
      </div>
      <p className="chart-note text-[11px] text-muted-foreground">{panel.note}</p>
    </div>
  )
}

function Distribution({ chart, words }: { chart: DistributionChart; words: ReportWords }): ReactNode {
  return (
    <div role="img" aria-label={distributionName(chart, words)} className="chart flex flex-col gap-2 text-xs">
      {chart.panels.map((panel, panelAt) => (
        <DistributionPanelView key={panelAt} panel={panel} words={words} />
      ))}
    </div>
  )
}

/** One chart of a hydrated table, drawn from the marks, places and printed figures the answer carries. */
export function Chart({ chart, words }: { chart: ChartData; words: ReportWords }): ReactNode {
  if (chart.form === 'bars') return <Bars chart={chart} words={words} />
  if (chart.form === 'interval') return <Intervals chart={chart} />
  if (chart.form === 'steps') return <Steps chart={chart} words={words} />
  if (chart.form === 'waterfall') return <Waterfall chart={chart} words={words} />
  if (chart.form === 'points') return <Points chart={chart} words={words} />
  if (chart.form === 'distribution') return <Distribution chart={chart} words={words} />
  throw new Error('the report draws no chart of form ' + String((chart as { form?: unknown }).form))
}
