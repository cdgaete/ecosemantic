import type { ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import { create } from 'zustand'
import { useReleaseCards, useSystem } from '@/api/queries'
import { useResultParams } from '@/editors/results/useResultParams'
import { leave } from '@/lib/hosted'
import { useGo } from '@/lib/paths'
import { useRequestDialog } from '@/requests/useRequestDialog'
import { useUi } from '@/store/ui'
import { useAccountHref, type AccountPart } from './account'
import { useFiles } from './files'
import { closeInspector, openInspector, toggleWidened, useInspectorShown } from './inspector'
import { menus, type Menu } from './menus'
import { openNavigation } from './navigation'
import { toggleResultWidened } from './resize'
import { runCanvas } from './shortcuts'
import { useCanvasVariant } from './useCanvasState'

interface PinDialog {
  open: boolean
  show: () => void
  hide: () => void
}

/**
 * Whether the dialog that pins the result on screen to a report group is open: the state the
 * *Calculate ▸ Pin result to report…* command sets and the results editor draws.
 */
export const usePinResultDialog = create<PinDialog>()((set) => ({
  open: false,
  show: () => set({ open: true }),
  hide: () => set({ open: false }),
}))

export function useMenus(): { menus: Menu[]; dialog: ReactNode; go: (path: string) => void } {
  const go = useGo()
  const location = useLocation()
  const systemId = useUi((s) => s.canvasSystemId)
  const theme = useUi((s) => s.theme)
  const setTheme = useUi((s) => s.setTheme)
  const inspector = useUi((s) => s.inspector)
  const resultWidened = useUi((s) => s.resultWidened)
  const inspectorShown = useInspectorShown()
  const openRequest = useRequestDialog((s) => s.open)
  const read = useSystem(systemId ?? '', systemId !== null)
  const state = useCanvasVariant(read.data?.value)
  const resolved = useResultParams(systemId ?? '', location.search)
  const files = useFiles()
  const release = useReleaseCards(systemId ?? '', state?.name ?? null, [])
  const onResult = systemId !== null && location.pathname.startsWith(`/systems/${systemId}/results/`) && !location.pathname.endsWith('/setup')
  const toAccount = useAccountHref()
  const openAccount = toAccount === null ? null : (part: AccountPart) => {
    leave(window, toAccount(part))
  }
  const all = menus({
    systemId,
    resultOpen: onResult && resolved.params !== null,
    resultWidened,
    toggleResultWidened,
    openRequests: read.data?.open_requests ?? 0,
    theme,
    openNavigation,
    importFile: files.importFile,
    downloadResult: files.downloadResult,
    pinResult: () => usePinResultDialog.getState().show(),
    inspector,
    inspectorShown,
    openInspector,
    closeInspector,
    toggleWidened,
    setTheme,
    newRequest: () => systemId && openRequest({ systemId }),
    reorganise: () => runCanvas('reorganise'),
    resetLayout: () => release.mutate(),
    openAccount,
  })
  return { menus: all, dialog: files.dialog, go }
}
