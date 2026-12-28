import { api } from '@/api/client'
import { paths } from '@/lib/paths'
import type { ThemeChoice } from '@/lib/theme'
import type { InspectorMode } from '@/store/ui'
import { ACCOUNT_PARTS, type AccountPart } from './account'

export interface MenuItem {
  key: string
  label: string
  disabled?: boolean
  href?: string
  to?: string
  run?: () => void
  items?: MenuItem[]
}

export interface Menu {
  key: string
  label: string
  items: MenuItem[]
}

export type Format = 'tables' | 'openlca'
export type ResultKind = 'impact' | 'contributions' | 'inventory'

export interface MenuContext {
  systemId: string | null
  resultOpen: boolean
  resultWidened: boolean
  toggleResultWidened: () => void
  openRequests: number
  theme: ThemeChoice
  openNavigation: () => void
  importFile: (format: Format) => void
  downloadResult: (kind: ResultKind) => void
  pinResult: () => void
  inspector: InspectorMode
  inspectorShown: boolean
  openInspector: () => void
  closeInspector: () => void
  toggleWidened: () => void
  setTheme: (theme: ThemeChoice) => void
  newRequest: () => void
  reorganise: () => void
  resetLayout: () => void
  openAccount: ((part: AccountPart) => void) | null
}

export function menus(context: MenuContext): Menu[] {
  const id = context.systemId
  const none = id === null
  const system = id ?? ''
  const openAccount = context.openAccount
  const accountItems: MenuItem[] = []
  if (openAccount !== null) {
    accountItems.push({
      key: 'account',
      label: 'Account',
      items: ACCOUNT_PARTS.map(({ part, label }) => ({ key: `account-${part}`, label, run: () => openAccount(part) })),
    })
  }
  return [
    {
      key: 'file',
      label: 'File',
      items: [
        { key: 'all-systems', label: 'All product systems', to: paths.home() },
        { key: 'reports', label: 'Reports', to: paths.reports() },
        { key: 'brand', label: 'Brand…', to: paths.brand() },
        { key: 'templates', label: 'Report templates…', to: paths.templates() },
        { key: 'open', label: 'Open product system…', run: context.openNavigation },
        {
          key: 'export',
          label: 'Export',
          disabled: none,
          items: [
            { key: 'export-tables', label: 'Tables (CSV + YAML)', href: api.tablesUrl(system) },
            { key: 'export-openlca', label: 'openLCA package', href: api.packageUrl(system) },
          ],
        },
        {
          key: 'import',
          label: 'Import',
          disabled: none,
          items: [
            { key: 'import-tables', label: 'Tables…', run: () => context.importFile('tables') },
            { key: 'import-openlca', label: 'openLCA package…', run: () => context.importFile('openlca') },
          ],
        },
        ...accountItems,
      ],
    },
    {
      key: 'calculate',
      label: 'Calculate',
      items: [
        { key: 'impact', label: 'Impact result…', disabled: none, to: paths.results(system, 'setup', '') },
        { key: 'simulation', label: 'Monte Carlo simulation…', disabled: none, to: paths.results(system, 'setup', '?kind=simulation') },
        { key: 'results', label: 'All results', disabled: none, to: paths.resultList(system) },
        { key: 'pin-result', label: 'Pin result to report…', disabled: none || !context.resultOpen, run: context.pinResult },
        {
          key: 'download',
          label: 'Download result as files',
          disabled: none || !context.resultOpen,
          items: [
            { key: 'download-impact', label: 'Impact', run: () => context.downloadResult('impact') },
            { key: 'download-contributions', label: 'Contributions', run: () => context.downloadResult('contributions') },
            { key: 'download-inventory', label: 'Inventory', run: () => context.downloadResult('inventory') },
          ],
        },
      ],
    },
    {
      key: 'view',
      label: 'View',
      items: [
        { key: 'activity', label: 'Activity', disabled: none, to: paths.system(system) },
        { key: 'details', label: 'Details', disabled: none, to: paths.systemPage(system, 'general') },
        {
          key: 'inspector',
          label: 'Inspector',
          disabled: none,
          items: [
            { key: 'inspector-open', label: 'Open', disabled: context.inspectorShown, run: context.openInspector },
            { key: 'inspector-widen', label: context.inspector === 'widened' ? 'Return to width' : 'Widen', run: context.toggleWidened },
            { key: 'inspector-close', label: 'Close', disabled: !context.inspectorShown, run: context.closeInspector },
          ],
        },
        { key: 'result-widen', label: context.resultWidened ? 'Return the result to width' : 'Widen the result', disabled: !context.resultOpen, run: context.toggleResultWidened },
        { key: 'navigation', label: 'Navigation', run: context.openNavigation },
        { key: 'reorganise', label: 'Reorganise the graph', disabled: none, run: context.reorganise },
        { key: 'reset-layout', label: 'Reset layout', disabled: none, run: context.resetLayout },
        {
          key: 'theme',
          label: 'Theme',
          items: [
            { key: 'theme-light', label: context.theme === 'light' ? '✓ Light' : 'Light', run: () => context.setTheme('light') },
            { key: 'theme-dark', label: context.theme === 'dark' ? '✓ Dark' : 'Dark', run: () => context.setTheme('dark') },
            { key: 'theme-system', label: context.theme === 'system' ? '✓ System' : 'System', run: () => context.setTheme('system') },
          ],
        },
      ],
    },
    {
      key: 'requests',
      label: 'Requests',
      items: [
        { key: 'new-request', label: 'New request…', disabled: none, run: context.newRequest },
        { key: 'open-requests', label: `Open requests (${context.openRequests})`, disabled: none, to: paths.systemPage(system, 'requests') },
      ],
    },
  ]
}
