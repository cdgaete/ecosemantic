import type { NamedGroup, ReportBlock, ReportDocument } from '@/api/types'
import { blockMove, sectionMove, stepped } from '@/editors/reports/moves'

function block(id: string): ReportBlock {
  return { kind: 'source_table', id, title: id, width: 'full' }
}

function group(id: string, blocks: string[]): NamedGroup {
  return { id, title: id, description: '', blocks: blocks.map(block) }
}

const document: ReportDocument = {
  id: 'r',
  title: 'A report',
  description: '',
  look: 'plain',
  cover: { client: '', author: '', version: '', date: '' },
  sources: [],
  groups: [group('g', ['a', 'b', 'c']), group('h', ['d', 'e']), group('i', ['f']), group('z', [])],
}

describe('the place a block takes among the blocks its group holds without it', () => {
  it('answers no move for a block dropped where it stands', () => {
    expect(blockMove(document, 'a', 'g', 0)).toBeNull()
    expect(blockMove(document, 'a', 'g', 1)).toBeNull()
  })

  it('counts the slots over the blocks the group holds with the block in it', () => {
    expect(blockMove(document, 'a', 'g', 3)).toEqual({ groupId: 'g', position: 2 })
    expect(blockMove(document, 'c', 'g', 0)).toEqual({ groupId: 'g', position: 0 })
    expect(blockMove(document, 'b', 'g', 3)).toEqual({ groupId: 'g', position: 2 })
  })

  it('answers the slot itself in a group that does not hold the block', () => {
    expect(blockMove(document, 'a', 'h', 1)).toEqual({ groupId: 'h', position: 1 })
    expect(blockMove(document, 'a', 'z', 0)).toEqual({ groupId: 'z', position: 0 })
  })
})

describe('the place a section takes among the sections the document holds without it', () => {
  it('answers no move for a section dropped where it stands', () => {
    expect(sectionMove(document, 'g', 0)).toBeNull()
    expect(sectionMove(document, 'g', 1)).toBeNull()
  })

  it('counts the slots over the sections the document holds with the section in it', () => {
    expect(sectionMove(document, 'g', 3)).toBe(2)
    expect(sectionMove(document, 'i', 0)).toBe(0)
    expect(sectionMove(document, 'h', 4)).toBe(3)
  })
})

describe('the move a step of one place makes', () => {
  it('steps a block within its own section', () => {
    expect(stepped(document, 'b', -1)).toEqual({ kind: 'block', groupId: 'g', position: 0 })
    expect(stepped(document, 'b', 1)).toEqual({ kind: 'block', groupId: 'g', position: 2 })
  })

  it('steps a block at the edge of its section into the section before or after it', () => {
    expect(stepped(document, 'd', -1)).toEqual({ kind: 'block', groupId: 'g', position: 3 })
    expect(stepped(document, 'e', 1)).toEqual({ kind: 'block', groupId: 'i', position: 0 })
    expect(stepped(document, 'f', 1)).toEqual({ kind: 'block', groupId: 'z', position: 0 })
  })

  it('answers no move at the edge of the document', () => {
    const last = { ...document, groups: document.groups.slice(0, 3) }
    expect(stepped(last, 'a', -1)).toBeNull()
    expect(stepped(last, 'f', 1)).toBeNull()
  })

  it('steps a section among the sections', () => {
    expect(stepped(document, 'g', 1)).toEqual({ kind: 'section', position: 1 })
    expect(stepped(document, 'i', -1)).toEqual({ kind: 'section', position: 1 })
  })

  it('answers no move at the edge of the sections', () => {
    expect(stepped(document, 'g', -1)).toBeNull()
    expect(stepped(document, 'z', 1)).toBeNull()
  })
})
