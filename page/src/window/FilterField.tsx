import type { ReactElement } from 'react'
import { cn } from '@/lib/utils'

/** A labelled text input that filters a page's rows. */
export function FilterField({
  id,
  label,
  placeholder,
  value,
  onChange,
  className,
}: {
  id: string
  label: string
  placeholder: string
  value: string
  onChange: (value: string) => void
  className?: string
}): ReactElement {
  return (
    <input
      id={id}
      type="text"
      aria-label={label}
      className={cn('rounded-sm border bg-background px-1.5 py-0.5 text-xs', className)}
      placeholder={placeholder}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  )
}
