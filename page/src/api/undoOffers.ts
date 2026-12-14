import { useCallback, useSyncExternalStore } from 'react'

/** The *Undo* a remove of one report left on offer: what it said, and the write that restores the version it wrote over. */
export interface UndoOffer {
  reportId: string
  base: number
  seq?: number
  said: string
  toastId: string
  undo: () => void
}

const offers = new Map<string, UndoOffer>()
const listeners = new Set<() => void>()

function emit(): void {
  for (const listener of listeners) listener()
}

/** Keeps an offer as the latest *Undo* of its report, replacing the one a former remove left. */
export function offerUndo(offer: UndoOffer): void {
  offers.set(offer.reportId, offer)
  emit()
}

/** Takes away the *Undo* its report still offers, answering it so the caller dismisses its toast. */
export function clearUndoOffer(reportId: string): UndoOffer | null {
  const offer = offers.get(reportId)
  if (offer === undefined) return null
  offers.delete(reportId)
  emit()
  return offer
}

/** Takes away this offer once its toast is dismissed, keeping the offer a later remove left in its place. */
export function dropUndoOffer(offer: UndoOffer): void {
  if (offers.get(offer.reportId) !== offer) return
  offers.delete(offer.reportId)
  emit()
}

/** The latest *Undo* a remove of this report offers, or null where it offers none. */
export function useUndoOffer(reportId: string): UndoOffer | null {
  const subscribe = useCallback((listener: () => void) => {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  }, [])
  return useSyncExternalStore(subscribe, () => offers.get(reportId) ?? null)
}
