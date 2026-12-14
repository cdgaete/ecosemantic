import type { BlockKind } from '@/api/types'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { KIND_NAMES } from '@/editors/reports/settings'

/** The kind a new block is one of, in the order the screen names them. */
export type NewBlockKind = BlockKind

const KINDS: NewBlockKind[] = [
  'comparison_matrix',
  'contribution',
  'portfolio_rollup',
  'difference_attribution',
  'sensitivity',
  'narrative',
  'source_table',
  'compliance_gate',
]

/**
 * The picker of kinds a block added between two items is chosen from, each under the plain name the
 * screen offers it by; picking one hands the kind back and leaves the block to the side panel.
 */
export function KindPicker({ onPick }: { onPick: (kind: NewBlockKind) => void }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" className="rounded-sm border border-dashed px-2 py-0.5 text-xs text-muted-foreground hover:text-foreground">
          + add a block
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="max-h-72 overflow-y-auto">
        {KINDS.map((kind) => (
          <DropdownMenuItem key={kind} onSelect={() => onPick(kind)}>
            {KIND_NAMES[kind]}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
