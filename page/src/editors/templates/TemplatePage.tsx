import { useId } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '@/api/client'
import { useBrand, useReportLooks, useReportTemplate, useReportTemplateWrite } from '@/api/queries'
import type { Brand, Language, LookSettings, Outline, ReportTemplate, ReportWritten, StoredTemplate } from '@/api/types'
import { LookSettingsForm, type LookChoice } from '@/components/LookSettingsForm'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { sameValue, useDraft } from '@/editors/reports/drafts'
import { LANGUAGES, languageOf } from '@/editors/reports/settings'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { OutlineEditor } from '@/editors/templates/OutlineEditor'
import { SamplePage } from '@/editors/templates/SamplePage'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { EditorHeader } from '@/window/EditorHeader'
import { useIdentity } from '@/window/identity'
import { Section } from '@/window/Section'
import { useMinWidth } from '@/window/useMinWidth'

const ROW = 'grid grid-cols-[120px_minmax(0,1fr)] items-center gap-2 text-sm'
const SELECT = 'h-7 w-full min-w-0 truncate rounded-md border bg-background pl-1 pr-6 text-sm'

interface TemplateFields {
  name: string
  description: string
  language: Language
  look: string
  settings: LookSettings
  outline: Outline
}

function fieldsOf(document: ReportTemplate): TemplateFields {
  return {
    name: document.name,
    description: document.description,
    language: document.language,
    look: document.look,
    settings: document.settings,
    outline: document.outline,
  }
}

function changesOf(draft: TemplateFields, base: TemplateFields): Partial<TemplateFields> {
  const changes: Partial<TemplateFields> = {}
  if (draft.name !== base.name) changes.name = draft.name
  if (draft.description !== base.description) changes.description = draft.description
  if (draft.language !== base.language) changes.language = draft.language
  if (draft.look !== base.look) changes.look = draft.look
  if (!sameValue(draft.settings, base.settings)) changes.settings = draft.settings
  if (!sameValue(draft.outline, base.outline)) changes.outline = draft.outline
  return changes
}

function lookChoices(held: string[], look: string): LookChoice[] {
  const known = held.map((name) => ({ name, held: true }))
  return held.includes(look) ? known : [{ name: look, held: false }, ...known]
}

function sectionsOf(outline: Outline): { id: string; name: string }[] {
  return outline.groups
    .filter((group) => group.place === 'section')
    .map((group) => ({ id: group.id, name: group.title }))
}

function seqOf(template: StoredTemplate): number {
  return template.log[template.log.length - 1].seq
}

function TemplateForm({ template, brand }: { template: StoredTemplate; brand: Brand }) {
  const ids = useId()
  const { actor, unnamed } = useIdentity()
  const write = useReportTemplateWrite<ReportWritten<ReportTemplate>>(template.document.id)
  const seq = seqOf(template)
  const base = fieldsOf(template.document)
  const draft = useDraft<TemplateFields>(base, seq)
  const wide = useMinWidth(1024)
  const looks = useReportLooks()
  const changes = changesOf(draft.draft, base)
  const unchanged = Object.keys(changes).length === 0
  const apply = () => write.mutate(() => api.updateReportTemplate(template.document.id, { actor, base: seq, ...changes }))
  const bringBack = () => write.mutate(() => api.updateReportTemplate(template.document.id, { actor, base: seq, retired: false }))
  const settingsKey = 'template:' + template.document.id + ':settings'
  const outlineKey = 'template:' + template.document.id + ':outline'
  if (looks.error !== null) {
    return (
      <Section title="Settings" sectionKey={settingsKey}>
        <p role="alert" className="text-sm text-destructive">{looks.error.message}</p>
      </Section>
    )
  }
  if (looks.data === undefined) {
    return (
      <Section title="Settings" sectionKey={settingsKey}>
        <p className="text-sm text-muted-foreground">Loading…</p>
      </Section>
    )
  }
  const fields = (
    <>
      <label className={ROW}>
        <span className="text-muted-foreground">Name</span>
        <Input
          id={ids + '-name'}
          className="h-7"
          value={draft.draft.name}
          onChange={(event) => draft.set({ name: event.target.value })}
        />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Description</span>
        <Input
          id={ids + '-description'}
          className="h-7"
          value={draft.draft.description}
          onChange={(event) => draft.set({ description: event.target.value })}
        />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Language</span>
        <select
          id={ids + '-language'}
          className={SELECT}
          value={draft.draft.language}
          onChange={(event) => draft.set({ language: languageOf(event.target.value) })}
        >
          {LANGUAGES.map((language) => (
            <option key={language.value} value={language.value}>
              {language.label}
            </option>
          ))}
        </select>
      </label>
      <LookSettingsForm
        look={draft.draft.look}
        looks={lookChoices(looks.data.looks, draft.draft.look)}
        settings={draft.draft.settings}
        sections={sectionsOf(draft.draft.outline)}
        unstated={{ look: null, settings: 'As the look has it' }}
        brand={{ primary: brand.primary, accent: brand.accent }}
        onChange={(look, settings) => draft.set({ look, settings })}
      />
    </>
  )
  if (template.retired) {
    return (
      <Section title="Settings" sectionKey={settingsKey}>
        <div className="flex min-w-0 flex-col gap-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-muted-foreground">This template is retired</p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              aria-label={'Bring back ' + template.document.name}
              disabled={write.isPending || unnamed}
              onClick={bringBack}
            >
              Bring back
            </Button>
          </div>
          {unnamed ? <p className="text-xs text-muted-foreground">Add your name to the page to bring a template back.</p> : null}
          {write.error === null ? null : (
            <p role="alert" className="text-xs text-destructive">{write.error.message}</p>
          )}
          <fieldset disabled className="flex min-w-0 flex-col gap-3 border-0 p-0 opacity-60">
            {fields}
          </fieldset>
        </div>
      </Section>
    )
  }
  return (
    <>
      <div className="flex-1">
        <Section title="Settings" sectionKey={settingsKey}>
          <div className={wide ? 'grid min-w-0 grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-start gap-4' : 'flex min-w-0 flex-col gap-4'}>
            <div className="flex min-w-0 flex-col gap-3 text-sm">{fields}</div>
            <SamplePage templateName={draft.draft.name} look={draft.draft.look} settings={draft.draft.settings} />
          </div>
        </Section>
      <Section title="Outline" sectionKey={outlineKey}>
          <OutlineEditor
            outline={draft.draft.outline}
            refusal={write.error === null ? null : write.error.message}
            onChange={(outline) => draft.set({ outline })}
          />
        </Section>
      </div>
      <div className="sticky bottom-0 z-[2] flex flex-wrap items-center gap-2 border-t bg-background px-4 py-2 text-sm">
        <Button
          type="button"
          size="sm"
          onClick={apply}
          disabled={write.isPending || unnamed || draft.moved !== null || unchanged}
        >
          Apply
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={draft.reset} disabled={write.isPending || !draft.edited}>
          Reset
        </Button>
        {unnamed ? <span className="text-xs text-muted-foreground">Add your name to the page to change a template.</span> : null}
        {draft.moved === null ? null : <MovedNotice what="template" onKeep={draft.keepMine} onTake={draft.takeCurrent} />}
        {write.error === null ? null : <p role="alert" className="text-xs text-destructive">{write.error.message}</p>}
      </div>
    </>
  )
}

/** One report template: its name, description, language, look and settings, written as one revision. */
export function TemplatePage() {
  const params = useParams()
  const id = params.id ?? ''
  const held = useReportTemplate(id)
  const brand = useBrand()
  if (held.error !== null) {
    return (
      <>
        <EditorHeader icon="report" page="Report template" entity="Not found" />
        <Section title="Report template" sectionKey={'template:' + id}>
          <div className="flex flex-col gap-2 text-sm">
            <p role="alert" className="text-destructive">{held.error.message}</p>
            <AppLink to={paths.templates()} className="self-start text-accent hover:underline">
              Back to report templates
            </AppLink>
          </div>
        </Section>
      </>
    )
  }
  if (brand.error !== null) {
    return (
      <>
        <EditorHeader icon="report" page="Report template" entity="Unavailable" />
        <Section title="Report template" sectionKey={'template:' + id}>
          <p role="alert" className="text-sm text-destructive">{brand.error.message}</p>
        </Section>
      </>
    )
  }
  if (held.data === undefined || brand.data === undefined) {
    return (
      <>
        <EditorHeader icon="report" page="Report template" entity="Loading…" />
        <Section title="Report template" sectionKey={'template:' + id}>
          <p className="text-sm text-muted-foreground">Loading…</p>
        </Section>
      </>
    )
  }
  const template = held.data.value
  return (
    <div className="flex min-h-full flex-col">
      <EditorHeader icon="report" page="Report template" entity={template.document.name} />
      <TemplateForm key={template.document.id} template={template} brand={brand.data} />
    </div>
  )
}
