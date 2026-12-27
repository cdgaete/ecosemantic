import { useLayoutEffect, useRef } from 'react'

export type StepControl = 'handle' | 'up' | 'down'

/** Puts focus after a step on the same control at the moved row, or on its handle where that control is off. */
export function useStepFocus(after: unknown): (id: string, control: StepControl) => void {
  const wanted = useRef<{ id: string; control: StepControl } | null>(null)
  useLayoutEffect(() => {
    void after
    const target = wanted.current
    if (target === null) return
    wanted.current = null
    const controls = Array.from(document.querySelectorAll<HTMLElement>('[data-outline-id]'))
    const same = (one: HTMLElement, control: StepControl) =>
      one.dataset.outlineId === target.id && one.dataset.outlineControl === control
    if (target.control !== 'handle') {
      const pressed = controls.find((one) => same(one, target.control))
      if (pressed !== undefined && !pressed.hasAttribute('disabled')) {
        pressed.focus()
        return
      }
    }
    controls.find((one) => same(one, 'handle'))?.focus()
  }, [after])
  return (id, control) => {
    wanted.current = { id, control }
  }
}
