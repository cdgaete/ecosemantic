import { useState } from 'react'
import { useDatabases, useHome, useSources } from '@/api/queries'
import type { LogEntry, SystemCard, SystemRow } from '@/api/types'
import { useAddress } from '@/lib/address'
import { copyOrigin } from '@/lib/copies'
import { formatAgo, shortHash } from '@/lib/format'
import { hosted } from '@/lib/hosted'
import { beginsAWord } from '@/lib/matching'
import { distinguishingId, sharedNames } from '@/lib/names'
import { paths, useGo } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { useUi } from '@/store/ui'
import { CanvasBadge, ValidationMark } from '@/window/Badges'
import { DataTable, type Column } from '@/window/DataTable'
import { FilterField } from '@/window/FilterField'
import { Icon } from '@/window/Icon'
import { NARROW_BELOW } from '@/window/inspector'
import { PinnedPage } from '@/window/PinnedPage'
import { useMinWidth } from '@/window/useMinWidth'
import { validationState } from '@/window/validation'
import { SourceList } from './databases/SourceList'

const VALIDATION_OPTIONS = [
  { value: '', label: 'any' },
  { value: 'valid', label: 'valid' },
  { value: 'issues', label: 'with issues' },
  { value: 'unvalidated', label: 'not validated' },
]

function Name({ card, shared, current, open }: { card: SystemCard; shared: Set<string>; current: boolean; open: boolean }) {
  const id = distinguishingId(card, shared)
  const origin = copyOrigin(card.copied_from)
  const narrow = !useMinWidth(NARROW_BELOW)
  return (
    <span className="block min-w-0">
      <AppLink to={paths.systemEntry(card.id, narrow)} aria-current={current ? 'true' : undefined} className="flex items-center gap-2 text-[13.5px] font-semibold hover:underline">
        <Icon name="system" />
        <span className="break-words">{card.name}</span>
        {id ? <span className="shrink-0 text-xs font-normal text-muted-foreground">{id}</span> : null}
        {current ? <CanvasBadge /> : null}
      </AppLink>
      {card.description ? (
        <span className={open ? 'block text-xs text-muted-foreground' : 'block truncate text-xs text-muted-foreground'}>
          {card.description}
        </span>
      ) : null}
      {open ? (
        <span className="block text-xs text-muted-foreground">{origin ?? `content hash ${shortHash(card.hash)}`}</span>
      ) : null}
    </span>
  )
}

function LastChange({ last }: { last: LogEntry }) {
  return (
    <span>
      #{last.seq} {last.actor.id ?? last.actor.name ?? last.actor.kind}{' '}
      <time dateTime={last.timestamp} title={last.timestamp} className="text-muted-foreground">
        {formatAgo(last.timestamp)}
      </time>
    </span>
  )
}

function OpenRequests({ id, open }: { id: string; open: number }) {
  return open > 0 ? (
    <AppLink to={paths.systemPage(id, 'requests')} className="hover:underline">
      {open} open
    </AppLink>
  ) : null
}

function columns(shared: Set<string>, canvasSystemId: string | null): Column<SystemRow>[] {
  return [
    {
      key: 'name',
      header: 'Name',
      width: 'rest',
      clamp: true,
      toggles: true,
      render: (row, open) => <Name card={row.system} shared={shared} current={row.system.id === canvasSystemId} open={open} />,
    },
    { key: 'database', header: 'Database', width: 'content', render: (row) => row.system.database },
    { key: 'processes', header: 'Processes', align: 'right', width: 'content', render: (row) => row.processes },
    { key: 'change', header: 'Last change', width: 'content', render: (row) => <LastChange last={row.last} /> },
    {
      key: 'validation',
      header: 'Validation',
      width: 'content',
      render: (row) => (
        <ValidationMark
          id={row.system.id}
          issues={row.validation ? row.validation.errors.length : null}
          error={row.unvalidated ? row.unvalidated.message : null}
        />
      ),
    },
    { key: 'requests', header: 'Requests', width: 'content', render: (row) => <OpenRequests id={row.system.id} open={row.open_requests} /> },
  ]
}

export function Welcome() {
  const home = useHome()
  const databases = useDatabases()
  const sources = useSources()
  const canvasSystemId = useUi((s) => s.canvasSystemId)
  const go = useGo()
  const address = useAddress()
  const q = address.read('q')
  const chosenDatabase = address.read('database')
  const chosenValidation = address.read('validation')
  const [open, setOpen] = useState<Set<string>>(new Set())
  const rows = home.data?.value ?? []
  const shared = sharedNames(rows.map((row) => row.system))
  const installed = databases.data?.value ?? []
  const database = installed[0]?.name ?? null
  const databaseNames = [...new Set(rows.map((row) => row.system.database))].sort()
  const shown = rows.filter(
    (row) =>
      beginsAWord(q, [row.system.name]) &&
      (chosenDatabase === '' || row.system.database === chosenDatabase) &&
      (chosenValidation === '' || validationState(row) === chosenValidation),
  )
  const toggleRow = (id: string) =>
    setOpen((seen) => {
      const next = new Set(seen)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  return (
    <div className="p-4 text-sm">
      <h1 className="mb-2 text-base font-semibold">Product systems</h1>
      {home.data === undefined && home.error === null ? (
        <p role="status" className="text-muted-foreground">
          Loading the product systems…
        </p>
      ) : null}
      {home.error ? <p className="text-destructive">{home.error.message}</p> : null}
      {rows.length > 0 ? (
        <PinnedPage
          bar={
            <div className="flex flex-wrap items-center gap-2 pb-2 text-xs">
              <FilterField
                id="systems-filter"
                label="Filter the product systems"
                placeholder="Filter by name…"
                value={q}
                onChange={(value) => address.write({ q: value })}
                className="min-w-0 flex-1 basis-60"
              />
              <span className="flex min-w-0 items-center gap-1">
                <label htmlFor="systems-database">Database</label>
                <select
                  id="systems-database"
                  className="min-w-0 max-w-full rounded-sm border bg-background px-1"
                  value={chosenDatabase}
                  onChange={(event) => address.write({ database: event.target.value })}
                >
                  <option value="">any</option>
                  {databaseNames.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </span>
              <span className="flex min-w-0 items-center gap-1">
                <label htmlFor="systems-validation">Validation</label>
                <select
                  id="systems-validation"
                  className="min-w-0 max-w-full rounded-sm border bg-background px-1"
                  value={chosenValidation}
                  onChange={(event) => address.write({ validation: event.target.value })}
                >
                  {VALIDATION_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </span>
              <span className="ml-auto text-muted-foreground">
                {shown.length} of {rows.length}
              </span>
            </div>
          }
        >
          <DataTable
            columns={columns(shared, canvasSystemId)}
            rows={shown}
            rowKey={(row) => row.system.id}
            empty="No product system matches."
            open={open}
            onToggle={toggleRow}
          />
        </PinnedPage>
      ) : null}
      {home.data && rows.length === 0 && databases.data && installed.length === 0 ? (
        <div className="flex max-w-md flex-col gap-2">
          <p className="text-muted-foreground">No background database is installed. Install one to model on:</p>
          <SourceList sources={sources.data?.value ?? []} onPick={() => go(paths.databases())} />
        </div>
      ) : null}
      {home.data && rows.length === 0 && database !== null ? (
        <p className="text-muted-foreground">
          {hosted(window)
            ? 'There are no product systems yet.'
            : `Ask your chatbot for a model, for example: "On ${database}, model one bicycle frame of 2 kg of low-alloyed steel and calculate its climate change score."`}
        </p>
      ) : null}
    </div>
  )
}
