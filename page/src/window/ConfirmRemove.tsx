import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { buttonVariants } from '@/components/ui/button-variants'
import { cn } from '@/lib/utils'

/**
 * A remove behind a question: its trigger opens a dialog whose title names what goes and what
 * goes with it, and only its destructive *Remove* runs the remove, so a stray click on the
 * trigger removes nothing.
 */
export function ConfirmRemove({
  label,
  ariaLabel,
  title,
  className,
  disabled,
  remove,
}: {
  label: string
  ariaLabel?: string
  title: string
  className?: string
  disabled?: boolean
  remove: () => void
}) {
  return (
    <AlertDialog>
      <AlertDialogTrigger aria-label={ariaLabel} className={cn('text-xs disabled:opacity-50', className)} disabled={disabled}>
        {label}
      </AlertDialogTrigger>
      <AlertDialogContent aria-describedby={undefined}>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="h-8 px-3 text-xs">Cancel</AlertDialogCancel>
          <AlertDialogAction className={cn(buttonVariants({ variant: 'destructive' }), 'h-8 px-3 text-xs')} onClick={remove}>
            Remove
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
