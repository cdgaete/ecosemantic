import { Command } from 'cmdk'
import { useLocation } from 'react-router-dom'
import { useDatabases, useReportTemplates, useReports, useSystem, useSystems } from '@/api/queries'
import { places } from '@/editors/explorer/sections'
import { beginsAWord } from '@/lib/matching'
import { distinguishingId, sharedNames } from '@/lib/names'
import { paths } from '@/lib/paths'
import { useUi } from '@/store/ui'
import { CanvasBadge } from './Badges'
import { NARROW_BELOW } from './inspector'
import type { Menu } from './menus'
import { leaves } from './palette'
import { SHORTCUTS } from './shortcuts'
import { useMinWidth } from './useMinWidth'

const GROUP = '[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-muted-foreground'
const ITEM = 'flex cursor-pointer items-center justify-between gap-3 rounded-md px-2 py-1.5 data-[selected=true]:bg-foreground/8'
const PAGES = [
  { key: 'general', label: 'General information' },
  { key: 'parameters', label: 'Parameters' },
  { key: 'statistics', label: 'Statistics' },
  { key: 'requests', label: 'Requests' },
  { key: 'simulations', label: 'Simulations' },
]

const MATCHES_WORDS = (_value: string, search: string, keywords?: string[]): number => (keywords !== undefined && beginsAWord(search, keywords) ? 1 : 0)

export function Palette({ menus, go }: { menus: Menu[]; go: (path: string) => void }) {
  const open = useUi((s) => s.paletteOpen)
  const setOpen = useUi((s) => s.setPaletteOpen)
  const systemId = useUi((s) => s.canvasSystemId)
  const systems = useSystems()
  const databases = useDatabases()
  const reports = useReports()
  const templates = useReportTemplates()
  const system = useSystem(systemId ?? '', systemId !== null)
  const listed = systems.data?.value ?? []
  const shared = sharedNames(listed)
  const run = (act: () => void) => {
    setOpen(false)
    act()
  }
  const here = useLocation().pathname
  const narrow = !useMinWidth(NARROW_BELOW)
  return (
    <Command.Dialog open={open} onOpenChange={setOpen} label="Command palette" loop filter={MATCHES_WORDS} overlayClassName="fixed inset-0 z-40 bg-scrim/40" contentClassName="fixed top-[18%] left-1/2 z-50 w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-xl border bg-popover text-popover-foreground shadow-2xl">
      <Command.Input placeholder="Go to a process, a database, a page or a command…" className="w-full border-b bg-transparent px-3 py-2.5 text-sm outline-none placeholder:text-muted-foreground" />
      <Command.List className="max-h-[50vh] overflow-auto p-1 text-sm">
        <Command.Empty className="px-2 py-3 text-muted-foreground">Nothing matches.</Command.Empty>
        {systemId && system.data ? (
          <Command.Group heading={system.data.value.name} className={GROUP}>
            {system.data.value.processes.map((process) => (
              <Command.Item key={process.id} value={`process ${process.id}`} keywords={[process.name, process.code]} className={ITEM} onSelect={() => run(() => go(paths.process(systemId, process.code)))}>
                {process.name}
                <span className="shrink-0 text-xs text-muted-foreground">{process.code}</span>
              </Command.Item>
            ))}
            {PAGES.map((page) => (
              <Command.Item key={page.key} value={`page ${page.key}`} keywords={[page.label]} className={ITEM} onSelect={() => run(() => go(paths.systemPage(systemId, page.key)))}>
                {page.label}
                <span className="text-xs text-muted-foreground">page</span>
              </Command.Item>
            ))}
          </Command.Group>
        ) : null}
        <Command.Group heading="Product systems" className={GROUP}>
          {listed.map((card) => {
            const id = distinguishingId(card, shared)
            const current = card.id === systemId
            return (
              <Command.Item
                key={card.id}
                value={`system ${card.id}`}
                keywords={id === null ? [card.name, card.database] : [card.name, card.database, id]}
                aria-current={current ? 'true' : undefined}
                className={ITEM}
                onSelect={() => run(() => go(paths.systemEntry(card.id, narrow)))}
              >
                <span className="min-w-0 break-words">{card.name}</span>
                <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
                  {id ? <span>{id}</span> : null}
                  {current ? <CanvasBadge /> : null}
                  <span>{card.database}</span>
                </span>
              </Command.Item>
            )
          })}
        </Command.Group>
        <Command.Group heading="Reports" className={GROUP}>
          {(reports.data?.value ?? []).map((report) => (
            <Command.Item key={report.id} value={`report ${report.id}`} keywords={[report.title]} className={ITEM} onSelect={() => run(() => go(paths.report(report.id)))}>
              <span className="min-w-0 break-words">{report.title}</span>
            </Command.Item>
          ))}
        </Command.Group>
        <Command.Group heading="Report templates" className={GROUP}>
          {(templates.data?.value ?? []).map((template) => (
            <Command.Item key={template.id} value={`template ${template.id}`} keywords={[template.name]} className={ITEM} onSelect={() => run(() => go(paths.template(template.id)))}>
              <span className="min-w-0 break-words">{template.name}</span>
            </Command.Item>
          ))}
        </Command.Group>
        <Command.Group heading="Databases" className={GROUP}>
          {(databases.data?.value ?? []).flatMap((database) => [
            <Command.Item key={`database ${database.name}`} value={`database ${database.name}`} keywords={[database.name]} className={ITEM} onSelect={() => run(() => go(paths.explorer(database.name)))}>
              <span className="min-w-0 break-words">{database.name}</span>
            </Command.Item>,
            ...places(database.name).map((place) => (
              <Command.Item key={`place ${database.name} ${place.key}`} value={`place ${database.name} ${place.key}`} keywords={[database.name, place.title]} className={ITEM} onSelect={() => run(() => go(place.to))}>
                <span className="min-w-0 break-words">
                  {database.name} › {place.title}
                </span>
              </Command.Item>
            )),
          ])}
        </Command.Group>
        <Command.Group heading="Commands" className={GROUP}>
          {leaves(menus).map((leaf) =>
            leaf.item.href ? (
              <Command.Item key={leaf.key} value={`command ${leaf.key}`} keywords={[leaf.label]} className={ITEM} onSelect={() => run(() => window.location.assign(leaf.item.href ?? ''))}>
                {leaf.label}
              </Command.Item>
            ) : (
              <Command.Item key={leaf.key} value={`command ${leaf.key}`} keywords={[leaf.label]} className={ITEM} onSelect={() => run(() => (leaf.item.to ? go(leaf.item.to) : leaf.item.run?.()))}>
                {leaf.label}
              </Command.Item>
            ),
          )}
        </Command.Group>
        <Command.Group heading="Shortcuts" className={GROUP}>
          {SHORTCUTS.map((shortcut) => (
            <Command.Item key={shortcut.id} value={`shortcut ${shortcut.id}`} keywords={[shortcut.label, shortcut.keys]} className={ITEM} onSelect={() => run(() => shortcut.run(here))}>
              {shortcut.label}
              <kbd className="font-sans text-xs text-muted-foreground">{shortcut.keys}</kbd>
            </Command.Item>
          ))}
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  )
}
