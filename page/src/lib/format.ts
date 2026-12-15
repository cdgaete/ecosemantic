import type { Cut, Database, Method } from '@/api/types'

export function formatRelease(database: Database): string {
  return database.revision === null ? database.version : `${database.version} · revision ${database.revision}`
}

export function formatAmount(value: number): string {
  const magnitude = Math.abs(value)
  if (magnitude >= 1000) return value.toLocaleString(undefined, { maximumFractionDigits: 0 })
  if (magnitude >= 1) return value.toLocaleString(undefined, { maximumFractionDigits: 2 })
  if (magnitude >= 0.001) return value.toLocaleString(undefined, { maximumFractionDigits: 4 })
  if (magnitude === 0) return '0'
  return value.toExponential(2)
}

export function formatShare(fraction: number | null): string {
  if (fraction === null) return '–'
  const percent = 100 * fraction
  if (percent > 0 && percent < 0.1) return '< 0.1 %'
  if (percent < 0 && percent > -0.1) return '> -0.1 %'
  return `${percent.toFixed(1)} %`
}

export function cutNotice(cut: Cut | undefined): string | null {
  if (cut === undefined) return null
  const items = (count: number) => (count === 1 ? '1 item' : `${count} items`)
  const cutoff = `the ${formatShare(cut.cutoff)} cut-off`
  const together = (share: number | null) => (share === null ? 'together no share of a total of 0' : `together ${formatShare(share)} of the total`)
  const notices: string[] = []
  if (cut.below > 0) notices.push(`${items(cut.below)} under ${cutoff} ${cut.below === 1 ? 'is' : 'are'} not shown, ${together(cut.share)}.`)
  if (cut.unlisted > 0)
    notices.push(
      `${items(cut.unlisted)} that ${cut.unlisted === 1 ? 'reaches' : 'reach'} ${cutoff} ${cut.unlisted === 1 ? 'is' : 'are'} past the end of the list, ${together(cut.unlisted_share)}.`,
    )
  return notices.length === 0 ? null : notices.join(' ')
}

export function shortHash(hash: string | null): string {
  if (hash === null) return ''
  return `${hash.slice(0, 6)}…${hash.slice(-4)}`
}

export function shortId(id: string): string {
  return id.slice(0, 8)
}

export function creditLoopNote(codes: string[], variant?: string): string {
  const loop = `the loop through ${codes.join(', ')} holds a credit; whether it delivers what it makes is not checked.`
  return variant === undefined ? `${loop[0].toUpperCase()}${loop.slice(1)}` : `In ${variant}, ${loop}`
}

export function backwardsTreatmentNote(named: string, variant?: string): string {
  const sent = `${named} sends a positive amount to a treatment, which runs it backwards and counts its emissions as credits; waste goes to a treatment as a negative input.`
  return variant === undefined ? sent : `In ${variant}, ${sent}`
}

export function indicatorLabel(method: Method): string {
  return method.indicator === method.impact_category ? '' : method.indicator
}

export function categoryLabel(method: Method): string {
  return [method.impact_category, indicatorLabel(method)].filter(Boolean).join(' · ')
}

export function methodLabel(method: Method): string {
  return [method.impact_method, categoryLabel(method)].filter(Boolean).join(' › ')
}

export function methodById(methods: Method[], id: string): Method {
  const found = methods.find((method) => method.id === id)
  if (found === undefined) throw new Error(`No method ${id} is listed here.`)
  return found
}

export function weightingSetName(total: { weighting_set: string | null; position: number }): string {
  return total.weighting_set ?? `Unnamed set ${total.position + 1}`
}

export function formatUnit(unit: string | null): string {
  return unit ?? 'no unit stated'
}

export function formatAgo(instant: string, now: Date = new Date()): string {
  const seconds = Math.floor((now.getTime() - new Date(instant).getTime()) / 1000)
  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days} day${days === 1 ? '' : 's'} ago`
  return instant.slice(0, 10)
}

export function said(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`
}
