import { toast } from 'sonner'
import { ApiError } from '@/api/client'
import { undoToastId, useRestoreReport, withdrawUndo } from '@/api/queries'
import { dropUndoOffer, offerUndo } from '@/api/undoOffers'
import { paths, useGo } from '@/lib/paths'
import { useIdentity } from '@/window/identity'

/** The version a remove wrote over: the seq its own write answered, and the one before it. */
export interface UndoTarget {
  base: number
  seq?: number
}

export type Undo = (reportId: string, target: UndoTarget, said: string) => void

let offered = 0

/**
 * Answers the function a remove calls once its write landed: a toast that stays until the person
 * dismisses it or their next write on the report withdraws it, and whose *Undo* restores the
 * version the remove wrote over, as the edit bar's *Undo* offers it too. A restore the store has
 * moved past opens the report's history instead of writing over another writer's work.
 */
export function useUndo(): Undo {
  const restore = useRestoreReport()
  const go = useGo()
  const { actor } = useIdentity()
  return (reportId, target, said) => {
    const undo = async (): Promise<void> => {
      try {
        await restore.mutateAsync({ id: reportId, body: { actor, ...target } })
      } catch (error) {
        withdrawUndo(reportId)
        if (error instanceof ApiError && error.status === 409) {
          toast.error(error.message)
          go(paths.reportHistory(reportId))
          return
        }
        toast.error(error instanceof Error ? error.message : String(error))
      }
    }
    offered += 1
    const toastId = undoToastId(reportId) + ':' + offered
    const offer = { reportId, said, toastId, undo: () => void undo(), ...target }
    offerUndo(offer)
    toast(said, {
      id: toastId,
      duration: Infinity,
      action: { label: 'Undo', onClick: () => void undo() },
      onDismiss: () => dropUndoOffer(offer),
    })
  }
}
