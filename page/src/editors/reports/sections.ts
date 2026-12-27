import type { HydratedBlock, HydratedReport, HydratedSection, SectionItem } from '@/api/types'

const ONE_COLUMN_ROW = '@container'
const FULL_WIDTH = '@container @5xl:col-span-2'

/** The number and title a section is read by, and the title alone where it takes no number, as the opening does. */
export function sectionName(section: Pick<HydratedSection, 'number' | 'title'>): string {
  return section.number === null ? section.title : section.number + ' ' + section.title
}

/** The caption of every block the report reads, the opening's items included, by the block's id. */
export function captionsOf(report: HydratedReport): Record<string, string> {
  const captions: Record<string, string> = {}
  if (report.opening !== null) for (const item of report.opening.items) captions[item.id] = item.caption
  for (const section of report.sections) for (const item of section.items) captions[item.id] = item.caption
  return captions
}

/** Whether a block of the opening stands under its own title alone, with no caption and no footnote: the headline, the graph and the image. */
export function namesItself(block: HydratedBlock): boolean {
  return block.form === 'headline' || block.form === 'graph' || block.form === 'image'
}

/** The width an item takes in the document's grid: a half-width item stands two to a row from 64rem, and a table of seven or more columns takes the whole width whatever its width says. */
export function itemSpan(item: SectionItem, block: HydratedBlock): string {
  const wide = block.form === 'table' && block.columns.length >= 7
  return item.width === 'half' && !wide ? ONE_COLUMN_ROW : FULL_WIDTH
}
