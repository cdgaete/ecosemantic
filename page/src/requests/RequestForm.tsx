import { useState } from 'react'
import { usePostRequest } from '@/api/queries'
import type { Entity, ProductSystem, RequestKind } from '@/api/types'
import { entityKind, entityName } from '@/lib/names'
import { Button } from '@/components/ui/button'
import { Icon } from '@/window/Icon'
import { ProfileLink } from '@/window/Profile'
import { useIdentity } from '@/window/identity'
import { KIND_WORDS, kindLabel } from './kinds'

const NOTE = "An open return or change is counted in the answer to the agent's next write and when it reads the product system."

const ENTITY_ICON: Record<Entity, 'system' | 'process' | 'product' | 'parameter'> = {
  product_system: 'system',
  process: 'process',
  exchange: 'product',
  parameter: 'parameter',
  case: 'parameter',
  scenario: 'parameter',
}

export function RequestForm({ systemId, atHash, system, entity, entityId, onDone }: { systemId: string; atHash: string; system: ProductSystem; entity?: Entity; entityId?: string; onDone: () => void }) {
  const { actor, unnamed } = useIdentity()
  const named = entity !== undefined && entityId !== undefined
  const [kind, setKind] = useState<RequestKind>(named ? 'edit' : 'return')
  const [message, setMessage] = useState('')
  const post = usePostRequest(systemId)
  const kinds: RequestKind[] = named ? ['edit', 'return', 'approve'] : ['return', 'approve']
  const submit = () =>
    post.mutate(
      {
        ...(actor === null ? {} : { actor }),
        kind,
        at_hash: atHash,
        message,
        ...(entity !== undefined ? { entity } : {}),
        ...(entity !== undefined && entityId !== undefined ? { entity_id: entityId } : {}),
      },
      { onSuccess: onDone },
    )
  return (
    <form
      className="grid max-w-xl grid-cols-[110px_minmax(0,1fr)] items-center gap-2 text-sm"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <label htmlFor="request-kind">Kind</label>
      <select id="request-kind" className="rounded-sm border bg-background px-1.5 py-0.5" value={kind} onChange={(e) => setKind(e.target.value as RequestKind)}>
        {kinds.map((k) => (
          <option key={k} value={k}>
            {kindLabel(k, entity)}
          </option>
        ))}
      </select>
      <span />
      <span className="text-xs text-muted-foreground">{KIND_WORDS[kind].line}</span>
      {entity !== undefined ? (
        <>
          <span>Entity</span>
          <span className="flex items-center gap-1.5" title={entityId}>
            <Icon name={ENTITY_ICON[entity]} />
            {entityId !== undefined ? entityName(system, entity, entityId) : entityKind(entity)}
          </span>
        </>
      ) : null}
      <label htmlFor="request-message">Message</label>
      <textarea id="request-message" className="min-h-16 rounded-sm border bg-background px-1.5 py-0.5" value={message} onChange={(e) => setMessage(e.target.value)} required />
      <span />
      <span className="flex items-center gap-3">
        <Button type="submit" size="sm" disabled={post.isPending || unnamed}>
          Post request
        </Button>
        <span className="text-xs text-muted-foreground">
          {unnamed ? (
            <>
              Add your name in <ProfileLink onOpen={onDone} /> to post requests.
            </>
          ) : (
            NOTE
          )}
        </span>
      </span>
      {post.error ? <p className="col-span-2 text-destructive">{post.error.message}</p> : null}
    </form>
  )
}
