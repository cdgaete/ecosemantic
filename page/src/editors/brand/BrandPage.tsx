import { useState } from 'react'
import { api } from '@/api/client'
import { useBrand, useBrandWrite } from '@/api/queries'
import type { Brand } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Field } from '@/editors/databases/Field'

/** The organisation's brand: the name a look prints, its two colours and the logo it draws. */
export function BrandPage() {
  const held = useBrand()
  const brand = held.data
  return (
    <div className="flex max-w-md flex-col gap-4 px-4 py-3">
      <h1 className="text-xl font-semibold">Brand</h1>
      <p className="text-xs text-muted-foreground">The name, the two colours and the logo every look prints on a report.</p>
      {held.error === null ? null : <p role="alert" className="text-xs text-destructive">{held.error.message}</p>}
      {brand === undefined ? <p className="text-muted-foreground">Loading…</p> : <BrandForm brand={brand} />}
    </div>
  )
}

function BrandForm({ brand }: { brand: Brand }) {
  const [name, setName] = useState(brand.name)
  const [primary, setPrimary] = useState(brand.primary)
  const [accent, setAccent] = useState(brand.accent)
  const write = useBrandWrite()
  const apply = () => write.mutate(() => api.setBrand({ name, primary, accent }))
  const upload = (file: File) => write.mutate(() => api.uploadBrandLogo(file))
  const remove = () => write.mutate(() => api.deleteBrandLogo())
  return (
    <div className="flex flex-col gap-2 text-xs">
      <Field label="Organisation name">
        <Input value={name} onChange={(event) => setName(event.target.value)} />
      </Field>
      <Field label="Primary colour">
        <input type="color" className="h-7 w-16" value={primary} onChange={(event) => setPrimary(event.target.value)} />
      </Field>
      <Field label="Accent colour">
        <input type="color" className="h-7 w-16" value={accent} onChange={(event) => setAccent(event.target.value)} />
      </Field>
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button type="button" size="sm" onClick={apply} disabled={write.isPending}>
          Apply
        </Button>
      </div>
      {write.error === null ? null : <p role="alert" className="text-destructive">{write.error.message}</p>}
      <div className="flex flex-col gap-2 border-t pt-3">
        <span className="text-muted-foreground">Logo</span>
        {brand.logo === null ? null : <img src={api.brandLogoUrl(brand.logo.sha256)} alt="Logo" className="max-h-16 w-auto self-start object-contain" />}
        <Field label="Upload a logo">
          <input
            type="file"
            accept="image/png,image/jpeg"
            className="text-xs"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file !== undefined) upload(file)
            }}
          />
        </Field>
        {brand.logo === null ? (
          <p className="text-muted-foreground">No logo is set. A PNG or a JPEG of at most 2 MB.</p>
        ) : (
          <div>
            <Button type="button" size="sm" variant="outline" onClick={remove} disabled={write.isPending}>
              Remove the logo
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}

