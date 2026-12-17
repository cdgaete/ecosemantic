import type { UseMutationResult } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { useCancelCopy, useConfirmCopy, usePendingCopy } from '@/api/queries'
import type { CloudCopy, PendingCopy, WaitingCopy } from '@/api/types'
import { Button } from '@/components/ui/button'
import { formatAgo, shortHash } from '@/lib/format'
import { paths } from '@/lib/paths'
import { AppLink } from '@/lib/router'
import { EditorHeader } from '@/window/EditorHeader'
import { FieldGrid } from '@/window/FieldGrid'
import { Section } from '@/window/Section'

type Sent = UseMutationResult<CloudCopy, Error, void>
type Forgotten = UseMutationResult<PendingCopy, Error, void>

/** The pending copy the engine holds, confirmed on the engine's own computer or on the person's page
 * through the bridge before anything reaches the cloud, and forgotten where the person cancels it; a
 * page that reached the engine across the network says where the copy is confirmed and offers neither. */
export function CopyScreen() {
  const { pending = '' } = useParams()
  const held = usePendingCopy(pending)
  const sent = useConfirmCopy(pending)
  const forgotten = useCancelCopy(pending)
  if (held.error) {
    return (
      <p role="alert" className="p-4 text-destructive">
        {held.error.message}
      </p>
    )
  }
  if (!held.data) {
    return (
      <p role="status" className="p-4 text-muted-foreground">
        Loading the copy…
      </p>
    )
  }
  return <Confirmation copied={held.data} sent={sent} forgotten={forgotten} />
}

function Confirmation({ copied, sent, forgotten }: { copied: WaitingCopy; sent: Sent; forgotten: Forgotten }) {
  const running = sent.isPending || forgotten.isPending
  const done = sent.data !== undefined || forgotten.data !== undefined
  const key = `copy:${copied.id}`
  return (
    <>
      <EditorHeader icon="system" page="Send a copy to EcoSemantic Cloud" entity={copied.system_name} />
      <Section title="The copy" sectionKey={key}>
        <p className="mb-2 max-w-4xl text-muted-foreground">
          {copied.reach === 'here'
            ? 'The package is written on this computer and reaches EcoSemantic Cloud only when you send it. Nothing has left this computer yet.'
            : 'The package waits on the computer where EcoSemantic runs and reaches EcoSemantic Cloud only when you send it. Nothing has left that computer yet.'}
        </p>
        <FieldGrid
          rows={[
            { label: 'Product system', value: copied.system_name },
            { label: 'Organisation', value: `${copied.organisation_name} · ${copied.organisation}` },
            { label: 'State', value: <span title={copied.hash}>{shortHash(copied.hash)}</span> },
            {
              label: 'Prepared',
              value: (
                <time dateTime={copied.created} title={copied.created}>
                  {formatAgo(copied.created)}
                </time>
              ),
            },
          ]}
        />
      </Section>
      <Section title="Send or cancel" sectionKey={`${key}:send`}>
        {!copied.confirms ? (
          <div className="flex max-w-4xl flex-col gap-2">
            <p className="text-muted-foreground">{copied.why}</p>
            <p className="break-words">{copied.steps}</p>
          </div>
        ) : done ? (
          <div className="flex flex-col gap-2">
            {sent.data ? (
              <p role="status">
                Sent. EcoSemantic Cloud holds the copy at <span title={sent.data.hash}>{shortHash(sent.data.hash)}</span>.
              </p>
            ) : null}
            {forgotten.data ? <p role="status">Cancelled. The copy is forgotten and nothing was sent.</p> : null}
            <AppLink to={paths.system(copied.product_system_id)} className="text-accent">
              Open the product system
            </AppLink>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              disabled={running}
              onClick={() => {
                forgotten.reset()
                sent.mutate()
              }}
            >
              Send the copy
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={running}
              onClick={() => {
                sent.reset()
                forgotten.mutate()
              }}
            >
              Cancel the copy
            </Button>
          </div>
        )}
        {sent.error ? (
          <p role="alert" className="text-destructive">
            {sent.error.message}
          </p>
        ) : null}
        {forgotten.error ? (
          <p role="alert" className="text-destructive">
            {forgotten.error.message}
          </p>
        ) : null}
      </Section>
    </>
  )
}
