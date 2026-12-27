import { useState } from 'react'
import { api } from '@/api/client'
import { useCreateReportTemplate, useReportTemplateWrite, useReportTemplates } from '@/api/queries'
import type { TemplateSummary } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { languageLabel } from '@/editors/reports/settings'
import { formatAgo, said } from '@/lib/format'
import { paths, useGo } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { EditorHeader } from '@/window/EditorHeader'
import { useIdentity } from '@/window/identity'
import { Section } from '@/window/Section'

function TemplateRow({ template, retired }: { template: TemplateSummary; retired: boolean }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportTemplateWrite(template.id)
  const change = () => write.mutate(() => api.updateReportTemplate(template.id, { actor, base: template.revision, retired: !retired }))
  return (
    <li className="border-b py-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <AppLink to={paths.template(template.id)} className="font-medium text-accent hover:underline">
          {template.name}
        </AppLink>
        <time dateTime={template.updated_at} title={template.updated_at} className="text-muted-foreground">
          {formatAgo(template.updated_at)}
        </time>
        <span className="ml-auto flex items-baseline gap-2">
          <span className="text-xs text-muted-foreground">{'revision ' + template.revision}</span>
          <button
            type="button"
            aria-label={(retired ? 'Bring back ' : 'Retire ') + template.name}
            className="text-xs disabled:opacity-50"
            disabled={write.isPending || unnamed}
            onClick={change}
          >
            {retired ? 'Bring back' : 'Retire'}
          </button>
        </span>
      </div>
      <p className="flex flex-wrap gap-x-2 text-muted-foreground">
        <span>{template.look}</span>
        <span>{languageLabel(template.language)}</span>
        <span>{said(template.groups.length, 'section', 'sections')}</span>
        <span>{'written by ' + (template.updated_by.name ?? template.updated_by.kind)}</span>
      </p>
      {write.error === null ? null : <p role="alert" className="text-xs text-destructive">{write.error.message}</p>}
    </li>
  )
}

function NewTemplate() {
  const go = useGo()
  const { actor, unnamed } = useIdentity()
  const create = useCreateReportTemplate()
  const [name, setName] = useState('')
  const submit = () => {
    create.mutate({ actor, name }, { onSuccess: (written) => go(paths.template(written.value.id)) })
  }
  return (
    <form
      className="grid max-w-xl grid-cols-[120px_minmax(0,1fr)] items-center gap-2 pb-3 text-sm"
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <label htmlFor="template-name">Name</label>
      <Input id="template-name" className="h-7" value={name} onChange={(event) => setName(event.target.value)} required />
      <span />
      <span className="flex flex-wrap items-center gap-3">
        <Button type="submit" size="sm" disabled={create.isPending || unnamed || name.trim() === ''}>
          New template
        </Button>
        {unnamed ? <span className="text-xs text-muted-foreground">Add your name to the page to save a template.</span> : null}
      </span>
      {create.error === null ? null : (
        <p role="alert" className="col-span-2 text-xs text-destructive">{create.error.message}</p>
      )}
    </form>
  )
}

/** The report templates the store holds, each with its look, language, revision and writer. */
export function TemplatesPage() {
  const read = useReportTemplates()
  const retiredRead = useReportTemplates(true)
  const listed = read.data?.value ?? []
  const retired = retiredRead.data?.value ?? []
  const showRetired = retired.length > 0 || retiredRead.error !== null
  return (
    <>
      <EditorHeader
        icon="report"
        page="Report templates"
        entity={read.data === undefined ? '' : said(read.data.value.length, 'template', 'templates')}
      />
      <Section title="Templates" sectionKey="templates">
        <NewTemplate />
        {read.error === null ? null : <p role="alert" className="text-destructive">{read.error.message}</p>}
        {read.data === undefined && read.error === null ? <p className="text-muted-foreground">Loading…</p> : null}
        {read.data !== undefined && listed.length === 0 ? (
          <p className="text-muted-foreground">
            A template keeps how reports look and the sections they start with. Save one from a report, or start one here.
          </p>
        ) : null}
        <ul className="text-[12.5px]">
          {listed.map((template) => (
            <TemplateRow key={template.id} template={template} retired={false} />
          ))}
        </ul>
      </Section>
      {showRetired ? (
        <Section title="Retired" sectionKey="templates-retired" startsCollapsed>
          {retiredRead.error === null ? null : (
            <p role="alert" className="text-destructive">{retiredRead.error.message}</p>
          )}
          <ul className="text-[12.5px]">
            {retired.map((template) => (
              <TemplateRow key={template.id} template={template} retired />
            ))}
          </ul>
        </Section>
      ) : null}
    </>
  )
}
