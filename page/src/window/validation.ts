import type { SystemRow } from '@/api/types'

export type ValidationState = 'valid' | 'issues' | 'unvalidated'

export function validationState(row: SystemRow): ValidationState {
  if (row.unvalidated !== null || row.validation === null) return 'unvalidated'
  return row.validation.errors.length === 0 ? 'valid' : 'issues'
}
