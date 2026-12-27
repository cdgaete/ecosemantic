import type { Cut, Database, HydratedSource, Method, Separate } from '@/api/types'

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

export function cutNotice(cut: Cut | undefined, total: number, noun: 'process' | 'flow', length: number): string | null {
  if (cut === undefined || (cut.below === 0 && cut.unlisted === 0)) return null
  const nouns = noun === 'process' ? 'processes' : 'flows'
  const count = (value: number) => value.toLocaleString('en-US')
  const cutoff = `the ${formatShare(cut.cutoff)} cut-off`
  const split = (burdens: number, credits: number) => {
    if (total === 0) return 'together no share of a total of 0'
    if (burdens > 0 && credits < 0)
      return `net ${formatShare((burdens + credits) / total)} of the total: ${formatShare(burdens / total)} burdens and ${formatShare(credits / total)} credits`
    return `together ${formatShare((burdens + credits) / total)} of the total`
  }
  const notices: string[] = []
  if (cut.below > 0) {
    const subject = cut.below === 1 ? `1 ${noun}` : `${count(cut.below)} ${nouns}`
    notices.push(`${subject} under ${cutoff} ${cut.below === 1 ? 'is' : 'are'} not shown, ${split(cut.below_burdens, cut.below_credits)}.`)
  }
  if (cut.unlisted > 0) {
    const subject = cut.unlisted === 1 ? `1 more ${noun}` : `${count(cut.unlisted)} more ${nouns}`
    notices.push(
      `${subject} ${cut.unlisted === 1 ? 'reaches' : 'reach'} ${cutoff} past the first ${count(length)}, ${split(cut.unlisted_burdens, cut.unlisted_credits)}.`,
    )
  }
  return notices.join(' ')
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

export function creditInsideNote(named: string): string {
  return `${named} already credits what it recovers: beside an avoided product of the same process the credit may be counted twice.`
}

export function separateNames(separate: Separate): string | null {
  const parts = [...separate.stages]
  if (separate.avoided_products) parts.push('avoided products')
  return parts.length === 0 ? null : parts.join(', ')
}

export function sourceLeftOut(source: Pick<HydratedSource, 'stages_out' | 'avoided_label'>): string[] {
  const names = [...source.stages_out]
  if (source.avoided_label !== null && !names.includes(source.avoided_label)) names.push(source.avoided_label)
  return names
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
