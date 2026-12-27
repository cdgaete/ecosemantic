import { useState, type DragEvent } from 'react'
import type { BlockWidth, GroupPlace, NarrativeBlock, Outline, TemplateEntry, TemplateGroup } from '@/api/types'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { buttonVariants } from '@/components/ui/button-variants'
import { freshId } from '@/editors/reports/drafts'
import { blockMove, placesOfOutline, sectionMove, stepped } from '@/editors/reports/moves'
import { startDrag, type Dragged } from '@/editors/reports/outlineDrag'
import { DropPlace, OutlineHandle } from '@/editors/reports/outlineHandle'
import { useStepFocus, type StepControl } from '@/editors/reports/outlineFocus'
import {
  ATTRIBUTION_BY,
  COMPARISON_ORDER,
  CONTRIBUTION_LIMITS,
  DEFAULT_DIGITS,
  DRAWS,
  GROUPING,
  KIND_NAMES,
  KINDS as BLOCK_KINDS,
  PARAMETER_ONLY,
  SHOW_AS,
  SPLIT_BY,
  SPLIT_WORDS,
  STAGE_ORDER,
  STUDIES,
  STUDY_WORDS,
  choiceLabel,
  mentionsId,
  newBlock,
} from '@/editors/reports/settings'
import { said } from '@/lib/format'
import { ConfirmRemove } from '@/window/ConfirmRemove'

const ROW = 'grid grid-cols-[120px_minmax(0,1fr)] items-center gap-2 text-xs'
const ENTRY_ROW = 'grid grid-cols-[120px_minmax(0,1fr)] items-center gap-2 text-xs @3xl:grid-cols-[auto_minmax(0,1fr)]'
const CONTROLS = 'grid min-w-0 grid-cols-1 gap-1 @3xl:grid-cols-[repeat(auto-fit,minmax(12rem,1fr))] @3xl:gap-2'
const SELECT = 'h-7 w-full min-w-0 truncate rounded-md border bg-background pl-1 pr-6 text-xs'
const SOURCE_SLOTS = [
  { value: '@base', label: 'The base' },
  { value: '@case', label: 'The one other source' },
]
const SOURCE_MANY = [
  { value: '@base', label: 'The base' },
  { value: '@cases', label: 'The other sources' },
]
const KINDS: TemplateEntry['kind'][] = [...BLOCK_KINDS, 'monte_carlo_entry', 'stage_inputs_entry']
const OUTLINE_SLOTS = { alias: '@base', aliases: ['@base', '@cases'], other_alias: '@case', method_id: '@method1', method_ids: ['@method1'] }

/** A new outline entry of the kind: its block over the outline slots, or one of the two entries alone. */
function newEntry(kind: TemplateEntry['kind']): TemplateEntry {
  const id = freshId('b')
  if (kind === 'monte_carlo_entry') return { kind, id, title: '', width: 'full', show_as: 'chart', digits: DEFAULT_DIGITS, alias: '@base', draw: 'interval' }
  if (kind === 'stage_inputs_entry') return { kind, id, title: '', width: 'full', show_as: 'chart', digits: DEFAULT_DIGITS, alias: '@base', method_id: '@method1', top_n: CONTRIBUTION_LIMITS.top_n, cutoff: CONTRIBUTION_LIMITS.cutoff }
  return newBlock(kind, OUTLINE_SLOTS)
}

function methodSlots(entry: TemplateEntry): string[] {
  if ('method_ids' in entry) return entry.method_ids
  if ('method_id' in entry) return [entry.method_id]
  return []
}

function firstNaming(outline: Outline, slot: string): TemplateEntry | null {
  for (const group of outline.groups) {
    for (const entry of group.entries) {
      const named = methodSlots(entry)
      if (named.includes(slot) || named.includes('@methods')) return entry
    }
  }
  return null
}

function methodChoices(outline: Outline): { value: string; label: string }[] {
  return outline.methods.map((words, at) => ({
    value: '@method' + (at + 1),
    label: words.trim() === '' ? '@method' + (at + 1) : words,
  }))
}

function entryName(entry: TemplateEntry): string {
  return entry.title.trim() === '' ? KIND_NAMES[entry.kind] : entry.title.trim()
}

function groupName(group: TemplateGroup): string {
  return group.title.trim() === '' ? 'Untitled section' : group.title.trim()
}

function entryNamesOf(outline: Outline): Map<string, string> {
  const total = new Map<string, number>()
  for (const group of outline.groups) {
    for (const entry of group.entries) {
      const base = entryName(entry)
      total.set(base, (total.get(base) ?? 0) + 1)
    }
  }
  const placed = new Map<string, number>()
  const names = new Map<string, string>()
  for (const group of outline.groups) {
    for (const entry of group.entries) {
      const base = entryName(entry)
      if ((total.get(base) ?? 0) > 1) {
        const at = (placed.get(base) ?? 0) + 1
        placed.set(base, at)
        names.set(entry.id, base + ' ' + at + ' of ' + groupName(group))
      } else {
        names.set(entry.id, base)
      }
    }
  }
  return names
}

function toggledAliases(current: string[], slot: string, on: boolean): string[] {
  const next = on ? (current.includes(slot) ? current : [...current, slot]) : current.filter((one) => one !== slot)
  return SOURCE_MANY.map((one) => one.value).filter((one) => next.includes(one))
}

function toggledMethods(current: string[], slot: string, on: boolean): string[] {
  if (slot === '@methods') return on ? ['@methods'] : current.filter((one) => one !== '@methods')
  const without = current.filter((one) => one !== '@methods')
  return on ? (without.includes(slot) ? without : [...without, slot]) : without.filter((one) => one !== slot)
}

function setEntryTitle(entry: TemplateEntry, title: string): TemplateEntry {
  return { ...entry, title } as TemplateEntry
}

function setEntryWidth(entry: TemplateEntry, width: BlockWidth): TemplateEntry {
  return { ...entry, width } as TemplateEntry
}

function setEntryAlias(entry: TemplateEntry, alias: string): TemplateEntry {
  return 'alias' in entry ? ({ ...entry, alias } as TemplateEntry) : entry
}

function setEntryAliases(entry: TemplateEntry, aliases: string[]): TemplateEntry {
  if (!('aliases' in entry)) return entry
  if (entry.kind !== 'comparison_matrix') return { ...entry, aliases } as TemplateEntry
  const base = entry.base !== null && aliases.includes(entry.base) ? entry.base : null
  const bands =
    base === null
      ? []
      : entry.bands
          .map((band) => ({ ...band, aliases: band.aliases.filter((alias) => aliases.includes(alias)) }))
          .filter((band) => band.aliases.length > 0)
  return { ...entry, aliases, base, bands }
}

function setEntryMethod(entry: TemplateEntry, method_id: string): TemplateEntry {
  return 'method_id' in entry ? ({ ...entry, method_id } as TemplateEntry) : entry
}

function setEntryMethods(entry: TemplateEntry, method_ids: string[]): TemplateEntry {
  return 'method_ids' in entry ? ({ ...entry, method_ids } as TemplateEntry) : entry
}

function lowerFirst(words: string): string {
  return words === '' ? '' : words[0].toLowerCase() + words.slice(1)
}

function noticeLabel(text: string): string {
  const words = text.trim().split(/\s+/).filter((word) => word !== '')
  return words.length > 4 ? words.slice(0, 4).join(' ') + '…' : words.join(' ')
}

function byWords(entry: TemplateEntry): string | null {
  if (entry.kind === 'portfolio_rollup') return lowerFirst(choiceLabel(GROUPING, entry.by))
  if (entry.kind === 'contribution') return lowerFirst(choiceLabel(SPLIT_BY, entry.by, SPLIT_WORDS))
  if (entry.kind === 'difference_attribution' && entry.by !== null) return lowerFirst(choiceLabel(ATTRIBUTION_BY, entry.by))
  return null
}

function methodSummary(methods: { value: string; label: string }[], chosen: string[]): string {
  if (chosen.includes('@methods')) return 'Every method'
  const labels = methods.filter((one) => chosen.includes(one.value)).map((one) => one.label)
  if (labels.length === 0) return 'No method'
  const shown = labels.slice(0, 3)
  return labels.length > 3 ? shown.join(', ') + ' and ' + (labels.length - 3) + ' more' : shown.join(', ')
}

function entrySummary(entry: TemplateEntry): string | null {
  const parts: string[] = []
  if ('show_as' in entry) {
    parts.push(entry.show_as === 'both' ? 'Shown as a chart and a table' : 'Shown as a ' + choiceLabel(SHOW_AS, entry.show_as))
  }
  const by = byWords(entry)
  if (by !== null) parts.push('by ' + by)
  if ('order' in entry) {
    if (entry.kind === 'comparison_matrix') {
      if (entry.order !== 'given') parts.push('ordered ' + lowerFirst(choiceLabel(COMPARISON_ORDER, entry.order)))
    } else if (entry.order !== 'chain') {
      parts.push('ordered ' + lowerFirst(choiceLabel(STAGE_ORDER, entry.order)))
    }
  }
  if (entry.kind === 'comparison_matrix' && entry.base !== null) parts.push('change against the base')
  if ('digits' in entry) parts.push(entry.digits + (entry.digits === 1 ? ' digit' : ' digits'))
  if ('top_n' in entry) parts.push('top ' + entry.top_n)
  if ('cutoff' in entry) parts.push('cut-off ' + entry.cutoff)
  if ('max_level' in entry) parts.push(entry.max_level + ' levels')
  if ('max_nodes' in entry) parts.push(entry.max_nodes + ' nodes')
  if ('mode' in entry) {
    const mode = choiceLabel(STUDIES, entry.mode, STUDY_WORDS)
    parts.push(entry.mode === 'monte_carlo' ? mode : lowerFirst(mode))
  }
  if ('draw' in entry) parts.push(lowerFirst(choiceLabel(DRAWS, entry.draw)) + ' draw')
  if ('only' in entry && entry.only !== null) parts.push('only ' + lowerFirst(choiceLabel(PARAMETER_ONLY, entry.only)))
  if ('total' in entry) parts.push(entry.total ? 'with total' : 'without total')
  if ('per' in entry && entry.per !== null) parts.push('per ' + entry.per)
  if ('facts' in entry && entry.facts.length > 0) parts.push(said(entry.facts.length, 'fact', 'facts'))
  if ('checks' in entry && entry.checks.length > 0) parts.push(said(entry.checks.length, 'check', 'checks'))
  return parts.length === 0 ? null : parts.join(', ')
}

function applyEntryMove(outline: Outline, entryId: string, groupId: string, position: number): Outline {
  const held = outline.groups.flatMap((group) => group.entries).find((entry) => entry.id === entryId)
  if (held === undefined) return outline
  const groups = outline.groups.map((group) => ({ ...group, entries: group.entries.filter((entry) => entry.id !== entryId) }))
  const target = groups.findIndex((group) => group.id === groupId)
  if (target < 0) return outline
  const group = groups[target]
  groups[target] = {
    ...group,
    entries: [...group.entries.slice(0, position), held, ...group.entries.slice(position)],
  }
  return { ...outline, groups }
}

function removeEntry(outline: Outline, entryId: string): Outline {
  return {
    ...outline,
    groups: outline.groups.map((group) => ({
      ...group,
      entries: group.entries.filter((entry) => entry.id !== entryId),
    })),
  }
}

function applySectionMove(outline: Outline, groupId: string, position: number): Outline {
  const moved = outline.groups.find((group) => group.id === groupId)
  if (moved === undefined) return outline
  const groups = outline.groups.filter((group) => group.id !== groupId)
  groups.splice(position, 0, moved)
  return { ...outline, groups }
}

function makeOpening(outline: Outline, groupId: string): Outline {
  const moved = outline.groups.find((group) => group.id === groupId)
  if (moved === undefined) return outline
  return { ...outline, groups: [{ ...moved, place: 'opening' }, ...outline.groups.filter((group) => group.id !== groupId)] }
}

function applyStep(outline: Outline, id: string, by: -1 | 1): Outline {
  const move = stepped(placesOfOutline(outline), id, by)
  if (move === null) return outline
  if (move.kind === 'block') return applyEntryMove(outline, id, move.groupId, move.position)
  return applySectionMove(outline, id, move.position)
}

function AddEntry({ outline, onAdd }: { outline: Outline; onAdd: (kind: TemplateEntry['kind']) => void }) {
  const noMethods = outline.methods.length === 0
  const offered = KINDS.filter((kind) => !noMethods || methodSlots(newEntry(kind)).length === 0)
  return (
    <div className="flex flex-wrap items-center gap-2 py-1">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" className="rounded-sm border border-dashed px-2 py-0.5 text-xs text-muted-foreground hover:text-foreground">
            Add an entry
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="max-h-72 overflow-y-auto">
          {offered.map((kind) => (
            <DropdownMenuItem key={kind} onSelect={() => onAdd(kind)}>
              {KIND_NAMES[kind]}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      {noMethods ? <p className="text-xs text-muted-foreground">Add a method to offer a kind that names one.</p> : null}
    </div>
  )
}

function EntryCard({
  name,
  entry,
  outline,
  refusal,
  up,
  down,
  mode,
  onMode,
  onChange,
  onRemove,
  onStep,
  onDragStart,
  onDragEnd,
}: {
  name: string
  entry: TemplateEntry
  outline: Outline
  refusal: string | null
  up: boolean
  down: boolean
  mode: 'text' | 'prompt'
  onMode: (mode: 'text' | 'prompt') => void
  onChange: (change: (entry: TemplateEntry) => TemplateEntry) => void
  onRemove: () => void
  onStep: (by: -1 | 1, control: StepControl) => void
  onDragStart: (event: DragEvent<HTMLElement>, dragged: Dragged) => void
  onDragEnd: () => void
}) {
  const summary = entrySummary(entry)
  const methods = methodChoices(outline)
  const fullOnly = entry.kind === 'stage_matrix' || entry.kind === 'parameter_table'
  const named = refusal !== null && mentionsId(refusal, entry.id)
  const sourceControl =
    entry.kind === 'difference_attribution' ? (
      <div className="flex min-w-0 flex-col gap-1">
        <label className={ENTRY_ROW}>
          <span className="text-muted-foreground">Base source</span>
          <select
            className={SELECT}
            value={entry.base_alias}
            onChange={(event) =>
              onChange((current) => (current.kind === 'difference_attribution' ? { ...current, base_alias: event.target.value } : current))
            }
          >
            {SOURCE_SLOTS.map((slot) => (
              <option key={slot.value} value={slot.value}>{slot.label}</option>
            ))}
          </select>
        </label>
        <label className={ENTRY_ROW}>
          <span className="text-muted-foreground">Other source</span>
          <select
            className={SELECT}
            value={entry.other_alias}
            onChange={(event) =>
              onChange((current) => (current.kind === 'difference_attribution' ? { ...current, other_alias: event.target.value } : current))
            }
          >
            {SOURCE_SLOTS.map((slot) => (
              <option key={slot.value} value={slot.value}>{slot.label}</option>
            ))}
          </select>
        </label>
      </div>
    ) : 'aliases' in entry ? (
      <div className={ENTRY_ROW}>
        <span className="text-muted-foreground">Sources</span>
        <fieldset aria-label="Sources" className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          {SOURCE_MANY.map((slot) => (
            <label key={slot.value} className="flex items-center gap-1 text-xs">
              <input
                type="checkbox"
                checked={entry.aliases.includes(slot.value)}
                onChange={(event) =>
                  onChange((current) => setEntryAliases(current, toggledAliases(entry.aliases, slot.value, event.target.checked)))
                }
              />
              {slot.label}
            </label>
          ))}
        </fieldset>
      </div>
    ) : 'alias' in entry ? (
      <label className={ENTRY_ROW}>
        <span className="text-muted-foreground">Source</span>
        <select
          className={SELECT}
          value={entry.alias}
          onChange={(event) => onChange((current) => setEntryAlias(current, event.target.value))}
        >
          {SOURCE_SLOTS.map((slot) => (
            <option key={slot.value} value={slot.value}>{slot.label}</option>
          ))}
        </select>
      </label>
    ) : null
  const methodControl =
    'method_ids' in entry ? (
      <div className={ENTRY_ROW}>
        <span className="text-muted-foreground">Methods</span>
        <details className="min-w-0">
          <summary className="cursor-pointer truncate text-xs">{methodSummary(methods, entry.method_ids)}</summary>
          <fieldset aria-label="Methods" className="mt-1 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
            {methods.map((slot) => (
              <label key={slot.value} className="flex items-center gap-1 text-xs">
                <input
                  type="checkbox"
                  checked={entry.method_ids.includes(slot.value)}
                  onChange={(event) =>
                    onChange((current) => setEntryMethods(current, toggledMethods(entry.method_ids, slot.value, event.target.checked)))
                  }
                />
                {slot.label}
              </label>
            ))}
            <label className="flex items-center gap-1 text-xs">
              <input
                type="checkbox"
                checked={entry.method_ids.includes('@methods')}
                onChange={(event) =>
                  onChange((current) => setEntryMethods(current, toggledMethods(entry.method_ids, '@methods', event.target.checked)))
                }
              />
              Every method
            </label>
          </fieldset>
        </details>
      </div>
    ) : 'method_id' in entry ? (
      <label className={ENTRY_ROW}>
        <span className="text-muted-foreground">Method</span>
        <select
          className={SELECT}
          value={entry.method_id}
          onChange={(event) => onChange((current) => setEntryMethod(current, event.target.value))}
        >
          {methods.map((slot) => (
            <option key={slot.value} value={slot.value}>{slot.label}</option>
          ))}
        </select>
      </label>
    ) : null
  return (
    <div role="group" aria-label={name} className="flex min-w-0 flex-col gap-1 rounded-md border p-2">
      <div className="flex flex-wrap items-center gap-2">
        <OutlineHandle
          ariaLabel={'Drag ' + name}
          dragged={{ kind: 'block', blockId: entry.id }}
          onDragStart={onDragStart}
          onDragEnd={onDragEnd}
          onStep={(by) => onStep(by, 'handle')}
          grip={false}
        >
          <span aria-hidden="true" title="Drag" className="cursor-grab text-muted-foreground">{'\u283f'}</span>
        </OutlineHandle>
        <span className="font-medium">{KIND_NAMES[entry.kind]}</span>
        <span className="ml-auto flex flex-wrap items-center gap-1">
          <Button
            type="button"
            size="sm"
            variant="outline"
            aria-label={'Move up ' + name}
            data-outline-id={entry.id}
            data-outline-control="up"
            disabled={!up}
            onClick={() => onStep(-1, 'up')}
          >
            Move up
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            aria-label={'Move down ' + name}
            data-outline-id={entry.id}
            data-outline-control="down"
            disabled={!down}
            onClick={() => onStep(1, 'down')}
          >
            Move down
          </Button>
          <Button type="button" size="sm" variant="outline" aria-label={'Remove ' + name} onClick={onRemove}>
            Remove
          </Button>
        </span>
      </div>
      <label className={ROW}>
        <span className="text-muted-foreground">Title</span>
        <Input
          aria-label="Title of the entry"
          className="h-7"
          value={entry.title}
          onChange={(event) => onChange((current) => setEntryTitle(current, event.target.value))}
        />
      </label>
      <div className={CONTROLS}>
        {fullOnly ? null : (
          <label className={ENTRY_ROW}>
            <span className="text-muted-foreground">Width</span>
            <select
              className={SELECT}
              value={entry.width}
              onChange={(event) => onChange((current) => setEntryWidth(current, event.target.value as BlockWidth))}
            >
              <option value="full">Full</option>
              <option value="half">Half</option>
            </select>
          </label>
        )}
        {sourceControl}
        {methodControl}
      </div>
      {entry.kind === 'narrative' ? (
        <div className="flex min-w-0 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="flex items-center gap-1">
              <input type="radio" name={'prose-mode-' + entry.id} checked={mode === 'text'} onChange={() => onMode('text')} />
              Text
            </label>
            <label className="flex items-center gap-1">
              <input type="radio" name={'prose-mode-' + entry.id} checked={mode === 'prompt'} onChange={() => onMode('prompt')} />
              Prompt
            </label>
          </div>
          {mode === 'text' ? (
            <p className="text-xs text-muted-foreground">Cite with @base and @method1, as {'{{score:@base:@method1}}'}</p>
          ) : null}
          <Textarea
            aria-label={mode === 'text' ? 'Prose text' : 'Prose prompt'}
            className="min-h-16 text-xs"
            value={mode === 'text' ? entry.body : entry.prompt}
            onChange={(event) => {
              onMode(mode)
              onChange((current) => {
                if (current.kind !== 'narrative') return current
                return mode === 'text'
                  ? { ...current, body: event.target.value }
                  : { ...current, prompt: event.target.value }
              })
            }}
          />
        </div>
      ) : null}
      {summary === null ? null : <p className="text-xs text-muted-foreground">{summary}</p>}
      {entry.kind === 'compliance_gate' && entry.notices.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-1 text-xs">
          <p className="text-muted-foreground">Prints in every report:</p>
          {entry.notices.map((notice, at) => (
            <div key={at} className="flex min-w-0 items-baseline gap-2">
              <p className="min-w-0 flex-1">{notice.text}</p>
              <Button
                type="button"
                size="sm"
                variant="outline"
                aria-label={'Remove the notice ' + noticeLabel(notice.text)}
                onClick={() =>
                  onChange((current) =>
                    current.kind === 'compliance_gate'
                      ? { ...current, notices: current.notices.filter((_, index) => index !== at) }
                      : current,
                  )
                }
              >
                Remove
              </Button>
            </div>
          ))}
        </div>
      ) : null}
      {named ? <p className="text-xs text-destructive">{refusal}</p> : null}
    </div>
  )
}

/** The methods, groups and entries of a template outline, edited over its draft. */
export function OutlineEditor({ outline, refusal, onChange }: { outline: Outline; refusal: string | null; onChange: (outline: Outline) => void }) {
  const [modes, setModes] = useState<Record<string, 'text' | 'prompt'>>({})
  const [held, setHeld] = useState<Dragged | null>(null)
  const places = placesOfOutline(outline)
  const names = entryNamesOf(outline)
  const focusAfter = useStepFocus(outline)
  const last = outline.methods.length - 1
  const lastSlot = '@method' + (last + 1)
  const naming = last < 0 ? null : firstNaming(outline, lastSlot)
  const namedBy = naming === null ? null : naming.title.trim() === '' ? naming.id : naming.title.trim()
  const hasOpening = outline.groups.some((group) => group.place === 'opening')
  const sections = outline.groups.filter((group) => group.place !== 'opening').length
  const changeGroup = (id: string, change: (group: TemplateGroup) => TemplateGroup): void =>
    onChange({ ...outline, groups: outline.groups.map((group) => (group.id === id ? change(group) : group)) })
  const changeEntry = (id: string, change: (entry: TemplateEntry) => TemplateEntry): void =>
    onChange({
      ...outline,
      groups: outline.groups.map((group) => ({
        ...group,
        entries: group.entries.map((entry) => (entry.id === id ? change(entry) : entry)),
      })),
    })
  const addMethod = (): void => onChange({ ...outline, methods: [...outline.methods, ''] })
  const removeMethod = (): void => onChange({ ...outline, methods: outline.methods.slice(0, -1) })
  const addSection = (): void =>
    onChange({
      ...outline,
      groups: [...outline.groups, { id: freshId('g'), title: 'New section', description: '', place: 'section', entries: [] }],
    })
  const addOpening = (): void =>
    onChange({
      ...outline,
      groups: [{ id: freshId('g'), title: 'Opening', description: '', place: 'opening', entries: [] }, ...outline.groups],
    })
  const removeGroup = (id: string): void => onChange({ ...outline, groups: outline.groups.filter((group) => group.id !== id) })
  const addEntry = (groupId: string, kind: TemplateEntry['kind']): void =>
    changeGroup(groupId, (group) => ({ ...group, entries: [...group.entries, newEntry(kind)] }))
  const dropEntry = (groupId: string, slot: number): void => {
    if (held === null || held.kind !== 'block') return
    const move = blockMove(places, held.blockId, groupId, slot)
    setHeld(null)
    if (move !== null) onChange(applyEntryMove(outline, held.blockId, move.groupId, move.position))
  }
  const dropSection = (slot: number): void => {
    if (held === null || held.kind !== 'section') return
    const position = sectionMove(places, held.groupId, slot)
    setHeld(null)
    if (position !== null) onChange(applySectionMove(outline, held.groupId, position))
  }
  const hold = (dragged: Dragged | null): void => setHeld(dragged)
  const stepRow = (id: string, by: -1 | 1, control: StepControl): void => {
    if (stepped(places, id, by) === null) return
    focusAfter(id, control)
    onChange(applyStep(outline, id, by))
  }
  const modeOf = (entry: NarrativeBlock): 'text' | 'prompt' => {
    const chosen = modes[entry.id]
    if (chosen !== undefined) return chosen
    return entry.body === '' && entry.prompt !== '' ? 'prompt' : 'text'
  }
  const setProseMode = (entry: NarrativeBlock, mode: 'text' | 'prompt'): void => {
    setModes((current) => ({ ...current, [entry.id]: mode }))
    if (modeOf(entry) === mode) return
    changeEntry(entry.id, (current) => {
      if (current.kind !== 'narrative') return current
      return mode === 'prompt'
        ? { ...current, body: '', prompt: current.prompt !== '' ? current.prompt : current.body }
        : { ...current, body: current.body !== '' ? current.body : current.prompt, prompt: '' }
    })
  }
  return (
    <section aria-label="Outline" className="@container flex min-w-0 flex-col gap-3 text-sm">
      <section aria-label="Methods" className="flex min-w-0 flex-col gap-1">
        <p className="font-semibold text-xs">Methods</p>
        {outline.methods.map((words, at) => (
          <div key={at} className="flex flex-wrap items-center gap-2">
            <label className="grid min-w-0 flex-1 grid-cols-[72px_minmax(0,1fr)] items-center gap-2 text-xs">
              <span className="shrink-0 tabular-nums text-muted-foreground">{'Method ' + (at + 1)}</span>
              <Input
                aria-label={'Method ' + (at + 1)}
                className="h-7 min-w-0"
                value={words}
                onChange={(event) =>
                  onChange({ ...outline, methods: outline.methods.map((one, index) => (index === at ? event.target.value : one)) })
                }
              />
            </label>
            {at === last ? (
              <Button type="button" size="sm" variant="outline" disabled={namedBy !== null} onClick={removeMethod}>
                Remove
              </Button>
            ) : null}
            {at === last && namedBy !== null ? <span className="text-xs text-muted-foreground">{'Named by ' + namedBy}</span> : null}
          </div>
        ))}
        <div>
          <Button type="button" size="sm" variant="outline" onClick={addMethod}>
            Add a method
          </Button>
        </div>
      </section>
      <ol className="flex flex-col gap-2">
        {outline.groups.map((group, at) => {
          const opening = group.place === 'opening'
          const before = outline.groups.slice(0, at).filter((one) => one.place !== 'opening').length
          const up = opening ? null : stepped(places, group.id, -1)
          const down = opening ? null : stepped(places, group.id, 1)
          const name = groupName(group)
          return (
            <li key={group.id} className="flex flex-col gap-1">
              {held !== null && held.kind === 'section' && !opening ? <DropPlace place={'section:' + before} onDrop={() => dropSection(before)} /> : null}
              <section aria-label={name} className="flex min-w-0 flex-col gap-2 rounded-md border p-2">
                <div className="flex flex-wrap items-center gap-2">
                  <OutlineHandle
                    ariaLabel={'Drag section ' + name}
                    dragged={opening ? undefined : { kind: 'section', groupId: group.id }}
                    onStep={opening ? undefined : (by) => stepRow(group.id, by, 'handle')}
                    onDragStart={(event, dragged) => startDrag(event, dragged, hold)}
                    onDragEnd={() => hold(null)}
                    grip={false}
                  >
                    <span aria-hidden="true" title="Drag" className="cursor-grab text-muted-foreground">{'\u283f'}</span>
                  </OutlineHandle>
                  <span className="font-medium">{opening ? 'Opening on page 1' : 'Section'}</span>
                  <span className="ml-auto flex flex-wrap items-center gap-1">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      aria-label={'Move up ' + name}
                      data-outline-id={group.id}
                      data-outline-control="up"
                      disabled={up === null}
                      onClick={() => stepRow(group.id, -1, 'up')}
                    >
                      Move up
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      aria-label={'Move down ' + name}
                      data-outline-id={group.id}
                      data-outline-control="down"
                      disabled={down === null}
                      onClick={() => stepRow(group.id, 1, 'down')}
                    >
                      Move down
                    </Button>
                    {group.entries.length === 0 ? (
                      <Button type="button" size="sm" variant="outline" aria-label={'Remove ' + name} onClick={() => removeGroup(group.id)}>
                        Remove
                      </Button>
                    ) : (
                      <ConfirmRemove
                        label="Remove"
                        ariaLabel={'Remove ' + name}
                        title={'Remove the section ' + name + '? It holds ' + said(group.entries.length, 'entry', 'entries') + '.'}
                        className={buttonVariants({ variant: 'outline', size: 'sm' })}
                        remove={() => removeGroup(group.id)}
                      />
                    )}
                  </span>
                </div>
                <div className="grid min-w-0 grid-cols-1 gap-2 @3xl:grid-cols-2">
                  <label className={ROW}>
                    <span className="text-muted-foreground">Section title</span>
                    <Input
                      aria-label="Title of the section"
                      className="h-7"
                      value={group.title}
                      onChange={(event) => changeGroup(group.id, (current) => ({ ...current, title: event.target.value }))}
                    />
                  </label>
                  <label className={ROW}>
                    <span className="text-muted-foreground">Section description</span>
                    <Input
                      aria-label="Description of the section"
                      className="h-7"
                      value={group.description}
                      onChange={(event) => changeGroup(group.id, (current) => ({ ...current, description: event.target.value }))}
                    />
                  </label>
                </div>
                <label className={ROW}>
                  <span className="text-muted-foreground">Place</span>
                  <select
                    className={SELECT}
                    value={group.place}
                    onChange={(event) => {
                      const place = event.target.value as GroupPlace
                      if (place === 'opening') onChange(makeOpening(outline, group.id))
                      else changeGroup(group.id, (current) => ({ ...current, place }))
                    }}
                  >
                    <option value="section">Section</option>
                    {group.place === 'opening' || !hasOpening ? <option value="opening">Opening on page 1</option> : null}
                  </select>
                </label>
                <ol className="flex flex-col gap-1">
                  {group.entries.map((entry, position) => (
                    <li key={entry.id} className="flex flex-col gap-1">
                      {held !== null && held.kind === 'block' ? (
                        <DropPlace place={'outline:' + group.id + ':' + position} onDrop={() => dropEntry(group.id, position)} />
                      ) : null}
                      <EntryCard
                        name={names.get(entry.id) as string}
                        entry={entry}
                        outline={outline}
                        refusal={refusal}
                        up={stepped(places, entry.id, -1) !== null}
                        down={stepped(places, entry.id, 1) !== null}
                        mode={entry.kind === 'narrative' ? modeOf(entry) : 'text'}
                        onMode={(mode) => {
                          if (entry.kind === 'narrative') setProseMode(entry, mode)
                        }}
                        onChange={(change) => changeEntry(entry.id, change)}
                        onRemove={() => onChange(removeEntry(outline, entry.id))}
                        onStep={(by, control) => stepRow(entry.id, by, control)}
                        onDragStart={(event, dragged) => startDrag(event, dragged, hold)}
                        onDragEnd={() => hold(null)}
                      />
                    </li>
                  ))}
                  <li className="flex flex-col gap-1">
                    {held !== null && held.kind === 'block' ? (
                      <DropPlace place={'outline:' + group.id + ':' + group.entries.length} onDrop={() => dropEntry(group.id, group.entries.length)} />
                    ) : null}
                    <AddEntry outline={outline} onAdd={(kind) => addEntry(group.id, kind)} />
                  </li>
                </ol>
              </section>
            </li>
          )
        })}
        <li>
          {held !== null && held.kind === 'section' ? <DropPlace place={'section:' + sections} onDrop={() => dropSection(sections)} /> : null}
        </li>
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" variant="outline" onClick={addSection}>
          Add a section
        </Button>
        {hasOpening ? null : (
          <Button type="button" size="sm" variant="outline" onClick={addOpening}>
            Add the opening
          </Button>
        )}
      </div>
    </section>
  )
}
