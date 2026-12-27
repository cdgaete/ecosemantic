import { ChevronUp, User } from 'lucide-react'
import { useState } from 'react'
import { colourOf } from '@/activity/agents'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { hosted } from '@/lib/hosted'
import { useUi, type ProfilePlacement } from '@/store/ui'
import { useAccountHref } from './account'
import { useIdentity } from './identity'
import { useMinWidth } from './useMinWidth'

const AVATAR = 'flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold uppercase'
const FIELD = 'rounded-sm border bg-background px-1.5 py-0.5 text-xs'

/** The initials an avatar shows for a name: its first word's first letter and its last word's. */
function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/).filter((word) => word !== '')
  if (words.length === 0) return ''
  const [first, second] = words.length === 1 ? [...words[0]].slice(0, 2) : [[...words[0]][0], [...words[words.length - 1]][0]]
  return `${first ?? ''}${second ?? ''}`.toUpperCase()
}

/** Opens the profile's menu, in the dock where its compact corner stands. */
function openProfile(): void {
  useUi.getState().setProfileMenu('dock')
}

function Avatar({ name }: { name: string | null }) {
  if (name === null) {
    return (
      <span aria-hidden data-avatar="none" className={`${AVATAR} bg-foreground/10 text-muted-foreground`}>
        <User className="size-3.5" />
      </span>
    )
  }
  return (
    <span aria-hidden data-avatar="initials" className={`${AVATAR} text-foreground`} style={{ backgroundColor: `color-mix(in srgb, ${colourOf(name)} 32%, transparent)` }}>
      {initialsOf(name)}
    </span>
  )
}

/**
 * The corner that says who the page writes as: this browser's own name on a local engine, with the
 * engine as a line of fact, or the person a bridge or a platform signed in, with the account page
 * it serves. Its menu is the one place the name is set. The navigation holds the full row; the dock
 * holds a compact avatar beside the dark theme button. Each placement opens its own menu.
 */
export function Profile({ placement = 'nav' }: { placement?: ProfilePlacement }) {
  const { person, name, version } = useIdentity()
  const accountPage = useAccountHref()
  const setHeld = useUi((s) => s.setPerson)
  const menu = useUi((s) => s.profileMenu)
  const setMenu = useUi((s) => s.setProfileMenu)
  const narrow = !useMinWidth(768)
  const [draft, setDraft] = useState('')
  const signedIn = person === null ? null : (person.name ?? person.id)
  const shown = signedIn ?? name
  const dock = placement === 'dock'
  const label = `Profile: ${shown ?? 'Add your name'}`
  const field = `profile-name-${placement}`
  const save = () => {
    setHeld(draft)
    setMenu(null)
  }
  return (
    <DropdownMenu
      open={menu === placement}
      onOpenChange={(next) => {
        if (next) setDraft(name ?? '')
        setMenu(next ? placement : null)
      }}
    >
      {dock ? (
        <Tooltip>
          <TooltipTrigger asChild>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                aria-label={label}
                className="flex size-7 shrink-0 items-center justify-center rounded-md transition-colors duration-150 hover:bg-foreground/8 aria-expanded:bg-foreground/8"
              >
                <Avatar name={shown} />
              </button>
            </DropdownMenuTrigger>
          </TooltipTrigger>
          <TooltipContent side={narrow ? 'bottom' : 'right'} sideOffset={6}>
            {label}
          </TooltipContent>
        </Tooltip>
      ) : (
        <DropdownMenuTrigger
          aria-label={label}
          className="flex w-full min-w-0 items-center gap-2 rounded-md px-2 py-1.5 text-left transition-colors duration-150 hover:bg-foreground/8 aria-expanded:bg-foreground/8"
        >
          <Avatar name={shown} />
          <span className="min-w-0 flex-1 truncate text-xs" title={shown ?? undefined}>
            {shown ?? 'Add your name'}
          </span>
          <ChevronUp className="size-3 shrink-0 text-muted-foreground" aria-hidden />
        </DropdownMenuTrigger>
      )}
      <DropdownMenuContent
        side={dock ? (narrow ? 'bottom' : 'right') : 'top'}
        align={dock ? 'end' : 'start'}
        className="w-[280px] max-w-[calc(100vw-24px)]"
      >
        {person === null ? (
          <>
            <label htmlFor={field} className="block px-2 py-1 text-xs text-muted-foreground">
              Your name on this browser
            </label>
            <div className="px-1 pb-1">
              <input
                id={field}
                className={`${FIELD} w-full`}
                placeholder="Add your name"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key !== 'Enter') return
                  e.preventDefault()
                  save()
                }}
              />
            </div>
            <DropdownMenuSeparator />
            <p className="px-2 py-1 text-xs text-muted-foreground">
              {`Engine ${window.location.host}${version === null ? '' : ` · version ${version}`}`}
            </p>
          </>
        ) : (
          <>
            <p className="px-2 py-1 text-xs text-muted-foreground">
              Signed in as <span className="font-medium text-foreground">{signedIn}</span>
            </p>
            {accountPage === null ? null : (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <a href={accountPage('profile')} target={hosted(window) ? '_top' : undefined}>
                    Your account
                  </a>
                </DropdownMenuItem>
              </>
            )}
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** The word Profile inside a sentence: the menu it opens stands in the dock, so the dialog
 * holding the sentence closes first, rather than leaving the menu behind its scrim. */
export function ProfileLink({ onOpen }: { onOpen?: () => void }) {
  return (
    <button
      type="button"
      className="underline underline-offset-2 transition-colors duration-150 hover:text-foreground"
      onClick={() => {
        onOpen?.()
        openProfile()
      }}
    >
      Profile
    </button>
  )
}
