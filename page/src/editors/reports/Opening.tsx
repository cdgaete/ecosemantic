import type { ReactNode } from 'react'
import { api } from '@/api/client'
import type { HydratedBlock, HydratedHeadline, HydratedImage, HydratedReport, SectionItem } from '@/api/types'
import { ReportItem, type BodyEdit } from './blocks'
import { UploadImage } from './pickers'
import { captionsOf, namesItself, sectionName } from './sections'

const IMAGE_BOX = 'h-auto w-auto max-h-[18rem] max-w-[18rem] rounded-md border'

/** The one number a report opens with: the figure as the server prints it, its unit, what it is per, its case, its method and each fact beside it. */
export function Headline({ block }: { block: HydratedHeadline }) {
  return (
    <div className="flex flex-col gap-1.5">
      <p className="flex flex-wrap items-baseline gap-2">
        <span className="text-[3.5rem] font-semibold leading-none tabular-nums">{block.printed}</span>
        {block.unit === null ? null : <span className="text-xl">{block.unit}</span>}
      </p>
      {block.per === '' ? null : <p className="text-base font-medium">{block.per}</p>}
      {block.separate === '' ? null : <p className="text-sm text-muted-foreground">{block.separate}</p>}
      {block.taken === '' ? null : <p className="text-sm text-muted-foreground">{block.taken}</p>}
      {block.case === '' ? null : <p className="text-sm text-muted-foreground">{block.case}</p>}
      {block.method === '' ? null : <p className="text-sm text-muted-foreground">{block.method}</p>}
      {block.facts.length === 0 ? null : (
        <dl className="flex flex-col gap-1 text-xs">
          {block.facts.map((fact) => (
            <div key={fact.label} className="flex flex-col">
              <dt className="font-medium">{fact.label}</dt>
              <dd className="text-muted-foreground">{fact.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  )
}

/** The person's image of the product, at the pixels the report records, inside 18rem each way in its own proportions with its credit under it; a block the report holds no image for draws nothing. */
export function ProductImage({ reportId, block }: { reportId: string; block: HydratedImage }) {
  const image = block.image
  if (image === null) return null
  return (
    <figure className="flex flex-col items-start gap-1">
      <img src={api.reportImageUrl(reportId, image.sha256)} alt={block.alt} width={image.width} height={image.height} className={IMAGE_BOX} />
      {block.credit === '' ? null : <p className="text-xs text-muted-foreground">{block.credit}</p>}
    </figure>
  )
}

/** The title a block of the opening takes where the author gave one, with what counts beside it at the right and under it where the two do not fit. */
function Title({ block, counts }: { block: HydratedBlock; counts?: string }) {
  if (block.title === '' && counts === undefined) return null
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
      {block.title === '' ? null : <h3 className="text-base font-semibold">{block.title}</h3>}
      {counts === undefined ? null : <p className="text-xs text-muted-foreground">{counts}</p>}
    </div>
  )
}

/** The frame a product image of the opening stands in while the report holds no bytes for it, and the upload a person makes. */
function AwaitingImage({ report, block }: { report: HydratedReport; block: HydratedImage }) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-md border border-dashed p-3">
      <UploadImage report={report} blockId={block.id} />
    </div>
  )
}

/**
 * The report's opening: the first headline with the first image beside it, a rule and 1.5rem of air
 * under them, the first graph at full width, and every other block of the group in its order, each
 * under its own title or the caption the report gives it, in the page's tokens and under no figure
 * number. Edited, each of its items stands in one column under a place a block is added at, and an
 * image awaiting its bytes stands as the frame the upload fills.
 */
export function Opening({ report, edit }: { report: HydratedReport; edit?: BodyEdit }) {
  const opening = report.opening
  if (opening === null) return null
  const captions = captionsOf(report)
  const holds = (item: SectionItem): boolean => {
    const block = report.blocks[item.id]
    return !(block.form === 'image' && block.awaiting)
  }
  const items = edit === undefined ? opening.items.filter(holds) : opening.items
  const first = (form: HydratedBlock['form']): SectionItem | undefined => items.find((item) => report.blocks[item.id].form === form)
  const cell = (item: SectionItem): ReactNode => {
    const block = report.blocks[item.id]
    const drawn = (
      <div className="flex flex-col gap-2">
        {namesItself(block) ? (
          <Title block={block} counts={block.form === 'graph' ? block.counts : undefined} />
        ) : null}
        {edit !== undefined && block.form === 'image' && block.awaiting ? (
          <AwaitingImage report={report} block={block} />
        ) : (
          <ReportItem
            item={item}
            block={block}
            reportId={report.document.id}
            captions={captions}
            figures={report.figures}
            words={report.words}
            editing={edit !== undefined}
            opening
          />
        )}
      </div>
    )
    return <div key={item.id}>{edit === undefined ? drawn : edit.item(opening, item, drawn)}</div>
  }
  const heading = edit === undefined ? null : (
    <div className="flex flex-col gap-1">
      {edit.heading(opening, <h2 className="border-b pb-1 text-sm font-semibold">{sectionName(opening)}</h2>)}
    </div>
  )
  const description = opening.description === '' ? null : <p className="text-xs text-muted-foreground">{opening.description}</p>
  if (edit !== undefined) {
    return (
      <section id={'section-' + opening.id} className="flex flex-col gap-6">
        {heading}
        {description}
        {opening.items.map((item, position) => (
          <div key={item.id} className="flex flex-col gap-3">
            {edit.slot(opening, position)}
            {cell(item)}
          </div>
        ))}
        {edit.slot(opening, opening.items.length)}
      </section>
    )
  }
  const result = first('headline')
  const photo = first('image')
  const model = first('graph')
  const rest = items.filter((item) => item !== result && item !== photo && item !== model)
  const sideBySide = result !== undefined && photo !== undefined
  const lead =
    result === undefined && photo === undefined ? null : (
      <div className={sideBySide ? 'grid items-start gap-3 @lg:grid-cols-[minmax(0,1fr)_fit-content(18rem)]' : 'flex flex-col items-start gap-3'}>
        {result === undefined ? null : cell(result)}
        {photo === undefined ? null : cell(photo)}
      </div>
    )
  const under = model === undefined ? null : cell(model)
  return (
    <section id={'section-' + opening.id} className="flex flex-col gap-6">
      {description}
      {lead}
      {lead === null || under === null ? (
        under
      ) : (
        <div className="flex flex-col gap-6">
          <hr className="border-t" />
          {under}
        </div>
      )}
      {rest.length === 0 ? null : <div className="grid gap-x-3 gap-y-6 @5xl:grid-cols-2">{rest.map((item) => cell(item))}</div>}
    </section>
  )
}
