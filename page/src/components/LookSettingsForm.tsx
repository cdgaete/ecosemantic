import { useId, type ReactNode } from 'react'
import type { LookSettings, Paper, Spacing, TextSize } from '@/api/types'

const ROW = 'grid grid-cols-[120px_minmax(0,1fr)] items-center gap-2 text-sm'
const SELECT = 'h-7 w-full min-w-0 truncate rounded-md border bg-background pl-1 pr-6 text-sm'

export interface LookChoice {
  name: string
  held: boolean
}

export interface LookSectionChoice {
  id: string
  name: string
}

export interface LookWords {
  look: string | null
  settings: string
}

export interface LookBrand {
  primary: string
  accent: string
}

interface Pick {
  value: string
  label: string
}

const TEXT_SIZES: Pick[] = [
  { value: 'small', label: 'Small' },
  { value: 'normal', label: 'Normal' },
  { value: 'large', label: 'Large' },
]

const SPACINGS: Pick[] = [
  { value: 'narrow', label: 'Narrow' },
  { value: 'normal', label: 'Normal' },
  { value: 'wide', label: 'Wide' },
]

const PAPERS: Pick[] = [
  { value: 'a4', label: 'A4' },
  { value: 'letter', label: 'Letter' },
]

const CONTENTS: Pick[] = [
  { value: 'true', label: 'After page 1' },
  { value: 'false', label: 'None' },
]

const PAGES: Pick[] = [
  { value: 'true', label: 'Yes' },
  { value: 'false', label: 'No' },
]

function SelectRow({
  id,
  label,
  value,
  options,
  onChange,
}: {
  id: string
  label: string
  value: string
  options: Pick[]
  onChange: (value: string) => void
}) {
  return (
    <div className={ROW}>
      <label htmlFor={id} className="text-muted-foreground">
        {label}
      </label>
      <select id={id} className={SELECT} value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  )
}

function ColourRow({
  id,
  label,
  value,
  unstated,
  brand,
  onChange,
}: {
  id: string
  label: string
  value: string | null
  unstated: string
  brand: string
  onChange: (value: string | null) => void
}) {
  const valueId = id + '-value'
  return (
    <div className={ROW}>
      <label htmlFor={id} className="text-muted-foreground">
        {label}
      </label>
      <div className="flex min-w-0 items-center gap-1">
        <select
          id={id}
          className={SELECT}
          value={value === null ? '' : 'custom'}
          onChange={(event) => onChange(event.target.value === '' ? null : (value ?? brand))}
        >
          <option value="">{unstated}</option>
          <option value="custom">Another colour</option>
        </select>
        {value === null ? null : (
          <>
            <label htmlFor={valueId} className="sr-only">
              {label} value
            </label>
            <input
              id={valueId}
              type="color"
              className="h-7 w-12 shrink-0 rounded-sm border bg-background"
              value={value}
              onChange={(event) => onChange(event.target.value)}
            />
          </>
        )}
      </div>
    </div>
  )
}

function withUnstated(unstated: string, options: Pick[]): Pick[] {
  return [{ value: '', label: unstated }, ...options]
}

/** The look a report prints in and each setting that stands over it, every unstated choice left to what stands under. */
export function LookSettingsForm({
  look,
  looks,
  settings,
  sections,
  unstated,
  brand,
  onChange,
}: {
  look: string
  looks: LookChoice[]
  settings: LookSettings
  sections: LookSectionChoice[]
  unstated: LookWords
  brand: LookBrand
  onChange: (look: string, settings: LookSettings) => void
}): ReactNode {
  const ids = useId()
  const set = (patch: Partial<LookSettings>) => onChange(look, { ...settings, ...patch })
  const lookPicks = looks.map((one) => ({ value: one.name, label: one.held ? one.name : one.name + ' (not held)' }))
  const lookOptions = unstated.look === null ? lookPicks : withUnstated(unstated.look, lookPicks)
  const sectionPicks = sections.map((section) => ({ value: section.id, label: section.name }))
  const appendixPicks =
    settings.appendix !== null && !sections.some((section) => section.id === settings.appendix)
      ? [{ value: settings.appendix, label: settings.appendix + ' (not a section)' }, ...sectionPicks]
      : sectionPicks
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <SelectRow
        id={ids + '-look'}
        label="Look"
        value={look}
        options={lookOptions}
        onChange={(value) => onChange(value, settings)}
      />
      <SelectRow
        id={ids + '-text-size'}
        label="Text size"
        value={settings.text_size ?? ''}
        options={withUnstated(unstated.settings, TEXT_SIZES)}
        onChange={(value) => set({ text_size: value === '' ? null : (value as TextSize) })}
      />
      <SelectRow
        id={ids + '-margins'}
        label="Margins"
        value={settings.margins ?? ''}
        options={withUnstated(unstated.settings, SPACINGS)}
        onChange={(value) => set({ margins: value === '' ? null : (value as Spacing) })}
      />
      <SelectRow
        id={ids + '-spacing'}
        label="Space between parts"
        value={settings.spacing ?? ''}
        options={withUnstated(unstated.settings, SPACINGS)}
        onChange={(value) => set({ spacing: value === '' ? null : (value as Spacing) })}
      />
      <SelectRow
        id={ids + '-paper'}
        label="Paper"
        value={settings.paper ?? ''}
        options={withUnstated(unstated.settings, PAPERS)}
        onChange={(value) => set({ paper: value === '' ? null : (value as Paper) })}
      />
      <ColourRow
        id={ids + '-primary'}
        label="Primary colour"
        value={settings.primary}
        unstated={unstated.settings}
        brand={brand.primary}
        onChange={(value) => set({ primary: value })}
      />
      <ColourRow
        id={ids + '-accent'}
        label="Accent colour"
        value={settings.accent}
        unstated={unstated.settings}
        brand={brand.accent}
        onChange={(value) => set({ accent: value })}
      />
      <SelectRow
        id={ids + '-contents'}
        label="Contents"
        value={settings.contents === null ? '' : String(settings.contents)}
        options={withUnstated(unstated.settings, CONTENTS)}
        onChange={(value) => set({ contents: value === '' ? null : value === 'true' })}
      />
      <SelectRow
        id={ids + '-section-page'}
        label="Each section starts a page"
        value={settings.section_page === null ? '' : String(settings.section_page)}
        options={withUnstated(unstated.settings, PAGES)}
        onChange={(value) => set({ section_page: value === '' ? null : value === 'true' })}
      />
      <SelectRow
        id={ids + '-appendix'}
        label="Appendix starts at"
        value={settings.appendix ?? ''}
        options={withUnstated(unstated.settings, appendixPicks)}
        onChange={(value) => set({ appendix: value === '' ? null : value })}
      />
    </div>
  )
}
