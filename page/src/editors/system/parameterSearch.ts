import type { Parameter } from '@/api/types'
import { beginsAWord } from '@/lib/matching'

/** Whether a query begins a word of a parameter's name, formula or description. */
export function matchesParameter(query: string, parameter: Parameter): boolean {
  return beginsAWord(query, [parameter.name, parameter.formula ?? '', parameter.description])
}
