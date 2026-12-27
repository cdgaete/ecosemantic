import { api } from '@/api/client'
import { useBrand, useReportWrite } from '@/api/queries'
import type { HydratedReport, Language, LookSettings, ReportCover, ReportDocument, ReportWritten } from '@/api/types'
import { LookSettingsForm, type LookChoice } from '@/components/LookSettingsForm'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDraft } from '@/editors/reports/drafts'
import { sectionName } from '@/editors/reports/sections'
import { LANGUAGES, languageOf } from '@/editors/reports/settings'
import { MovedNotice } from '@/editors/reports/StandingNotice'
import { TemplatePicker } from '@/editors/reports/TemplatePicker'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { useIdentity } from '@/window/identity'

const ROW = 'grid grid-cols-[120px_minmax(0,1fr)] items-center gap-2 text-sm'
const PICKER = 'h-7 w-full min-w-0 rounded-md border bg-background px-1 text-sm'

interface LookAndCoverDraft {
  language: Language
  look: string
  settings: LookSettings
  client: string
  author: string
  version: string
  date: string
}

function lookAndCoverOf(report: HydratedReport): LookAndCoverDraft {
  const { client, author, version, date } = report.document.cover
  return {
    language: report.document.language,
    look: report.document.look ?? '',
    settings: report.document.settings,
    client,
    author,
    version,
    date,
  }
}

function looksOf(report: HydratedReport): LookChoice[] {
  const own = report.document.look
  const known = report.look.looks.map((name) => ({ name, held: true }))
  return own !== null && !report.look.looks.includes(own) ? [{ name: own, held: false }, ...known] : known
}

/** The look a report prints in, its settings, its prose language and the cover its PDF holds, applied as one write. */
export function LookAndCover({ report }: { report: HydratedReport }) {
  const { actor, unnamed } = useIdentity()
  const write = useReportWrite<ReportWritten<ReportDocument>>(report.document.id)
  const draft = useDraft<LookAndCoverDraft>(lookAndCoverOf(report), report.seq)
  const brand = useBrand()
  const cover: ReportCover = {
    client: draft.draft.client,
    author: draft.draft.author,
    version: draft.draft.version,
    date: draft.draft.date,
  }
  const templated = report.document.template !== null
  const under = report.look.under + (report.look.looks.includes(report.look.under) ? '' : ' (not held)')
  const lookWords = under + (templated ? ', as the template has it' : ', as the core draws it')
  const settingsWords = templated ? 'As the template has it' : 'As the look has it'
  const sections = report.sections.map((section) => ({ id: section.id, name: sectionName(section) }))
  const apply = () =>
    write.mutate(() =>
      api.updateReport(report.document.id, {
        actor,
        base: report.seq,
        language: draft.draft.language,
        look: draft.draft.look,
        cover,
        settings: draft.draft.settings,
      }),
    )
  return (
    <section aria-label="Look and cover" className="flex min-w-0 flex-col gap-2">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Look and cover</p>
      <TemplatePicker report={report} />
      {draft.moved === null ? null : (
        <MovedNotice what="look and cover" onKeep={draft.keepMine} onTake={draft.takeCurrent} />
      )}
      <label className={ROW}>
        <span className="text-muted-foreground">Language</span>
        <select
          className={PICKER}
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
      {brand.data === undefined ? (
        brand.error === null ? (
          <p className="text-xs text-muted-foreground">Loading…</p>
        ) : (
          <p className="text-xs text-destructive">{brand.error.message}</p>
        )
      ) : (
        <LookSettingsForm
          look={draft.draft.look}
          looks={looksOf(report)}
          settings={draft.draft.settings}
          sections={sections}
          unstated={{ look: lookWords, settings: settingsWords }}
          brand={{ primary: brand.data.primary, accent: brand.data.accent }}
          onChange={(look, settings) => draft.set({ look, settings })}
        />
      )}
      <label className={ROW}>
        <span className="text-muted-foreground">Client</span>
        <Input className="h-7" value={draft.draft.client} onChange={(event) => draft.set({ client: event.target.value })} />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Author</span>
        <Input className="h-7" value={draft.draft.author} onChange={(event) => draft.set({ author: event.target.value })} />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Version</span>
        <Input className="h-7" value={draft.draft.version} onChange={(event) => draft.set({ version: event.target.value })} />
      </label>
      <label className={ROW}>
        <span className="text-muted-foreground">Date</span>
        <Input className="h-7" value={draft.draft.date} onChange={(event) => draft.set({ date: event.target.value })} />
      </label>
      <p className="text-xs text-muted-foreground">
        <AppLink to={paths.brand()} className="underline">
          Set the brand…
        </AppLink>
      </p>
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button type="button" size="sm" onClick={apply} disabled={write.isPending || unnamed || draft.moved !== null}>
          Apply
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={draft.reset}>
          Reset
        </Button>
      </div>
      {write.error === null ? null : <p className="text-xs text-destructive">{write.error.message}</p>}
      {unnamed ? <p className="text-xs text-muted-foreground">Add your name to the page to change a report.</p> : null}
    </section>
  )
}
