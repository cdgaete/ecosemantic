import type { CopiedFrom } from '@/api/types'
import { copyOrigin } from '@/lib/copies'
import { shortHash } from '@/lib/format'

const HASH = 'ab4a4851ae4bc8a41d356d0da3b12a8727e59dcd7f46776f7016caa670b616d9'
const ID = 'b7f31920-33c5-4e54-bfa5-c05a2479dc66'

describe('the origin of a copy', () => {
  it('names this computer for a system a copy was brought onto it from, with the engine and the state', () => {
    const copiedFrom: CopiedFrom = { place: 'engine', source: ID, id: ID, hash: HASH }
    expect(copyOrigin(copiedFrom)).toBe(`Copied from this computer · engine b7f31920 · ${shortHash(HASH)}`)
  })

  it('names EcoSemantic Cloud for one a copy was brought down from, with the organisation and the state', () => {
    const copiedFrom: CopiedFrom = { place: 'cloud', source: 'kimel-tech', id: ID, hash: HASH }
    expect(copyOrigin(copiedFrom)).toBe(`Copied from EcoSemantic Cloud · organisation kimel-tech · ${shortHash(HASH)}`)
  })

  it('says nothing for a system that records no origin', () => {
    expect(copyOrigin(null)).toBeNull()
  })
})
