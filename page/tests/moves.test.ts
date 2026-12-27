import type { NamedGroup, Outline, ReportBlock, ReportDocument } from '@/api/types'
import { blockMove, placesOf, placesOfOutline, sectionMove, stepped } from '@/editors/reports/moves'

function block(id: string): ReportBlock {
  return { kind: 'source_table', id, title: id, width: 'full' }
}

function group(id: string, blocks: string[]): NamedGroup {
  return { id, title: id, description: '', place: 'section', blocks: blocks.map(block) }
}

const document: ReportDocument = {
  id: 'r',
  title: 'A report',
  description: '',
  language: 'en',
  look: 'plain',
  settings: {
    text_size: null,
    margins: null,
    spacing: null,
    paper: null,
    primary: null,
    accent: null,
    contents: null,
    section_page: null,
    appendix: null,
  },
  template: null,
  cover: { client: '', author: '', version: '', date: '' },
  sources: [],
  images: {},
  title_pins: {},
  groups: [group('g', ['a', 'b', 'c']), group('h', ['d', 'e']), group('i', ['f']), group('z', [])],
}

const places = placesOf(document)

describe('the place a block takes among the blocks its group holds without it', () => {
  it('answers no move for a block dropped where it stands', () => {
    expect(blockMove(places, 'a', 'g', 0)).toBeNull()
    expect(blockMove(places, 'a', 'g', 1)).toBeNull()
  })

  it('counts the slots over the blocks the group holds with the block in it', () => {
    expect(blockMove(places, 'a', 'g', 3)).toEqual({ groupId: 'g', position: 2 })
    expect(blockMove(places, 'c', 'g', 0)).toEqual({ groupId: 'g', position: 0 })
    expect(blockMove(places, 'b', 'g', 3)).toEqual({ groupId: 'g', position: 2 })
  })

  it('answers the slot itself in a group that does not hold the block', () => {
    expect(blockMove(places, 'a', 'h', 1)).toEqual({ groupId: 'h', position: 1 })
    expect(blockMove(places, 'a', 'z', 0)).toEqual({ groupId: 'z', position: 0 })
  })
})

describe('the place a section takes among the sections the document holds without it', () => {
  it('answers no move for a section dropped where it stands', () => {
    expect(sectionMove(places, 'g', 0)).toBeNull()
    expect(sectionMove(places, 'g', 1)).toBeNull()
  })

  it('counts the slots over the sections the document holds with the section in it', () => {
    expect(sectionMove(places, 'g', 3)).toBe(2)
    expect(sectionMove(places, 'i', 0)).toBe(0)
    expect(sectionMove(places, 'h', 4)).toBe(3)
  })
})

describe('the move a step of one place makes', () => {
  it('steps a block within its own section', () => {
    expect(stepped(places, 'b', -1)).toEqual({ kind: 'block', groupId: 'g', position: 0 })
    expect(stepped(places, 'b', 1)).toEqual({ kind: 'block', groupId: 'g', position: 2 })
  })

  it('steps a block at the edge of its section into the section before or after it', () => {
    expect(stepped(places, 'd', -1)).toEqual({ kind: 'block', groupId: 'g', position: 3 })
    expect(stepped(places, 'e', 1)).toEqual({ kind: 'block', groupId: 'i', position: 0 })
    expect(stepped(places, 'f', 1)).toEqual({ kind: 'block', groupId: 'z', position: 0 })
  })

  it('answers no move at the edge of the document', () => {
    const last = { ...document, groups: document.groups.slice(0, 3) }
    expect(stepped(placesOf(last), 'a', -1)).toBeNull()
    expect(stepped(placesOf(last), 'f', 1)).toBeNull()
  })

  it('steps a section among the sections', () => {
    expect(stepped(places, 'g', 1)).toEqual({ kind: 'section', position: 1 })
    expect(stepped(places, 'i', -1)).toEqual({ kind: 'section', position: 1 })
  })

  it('answers no move at the edge of the sections', () => {
    expect(stepped(places, 'g', -1)).toBeNull()
    expect(stepped(places, 'z', 1)).toBeNull()
  })
})

describe('the places an outline makes', () => {
  it('carries each group id, place and entry ids', () => {
    const outline: Outline = {
      methods: [],
      groups: [
        { id: 'opening', title: 'Overview', description: '', place: 'opening', entries: [] },
        {
          id: 'findings',
          title: 'Findings',
          description: '',
          place: 'section',
          entries: [
            { kind: 'source_table', id: 'sources', title: '', width: 'full' },
            { kind: 'model_graph', id: 'graph', title: '', width: 'full', alias: '@base', method_id: '@method1' },
          ],
        },
      ],
    }
    expect(placesOfOutline(outline)).toEqual({
      groups: [
        { id: 'opening', place: 'opening', ids: [] },
        { id: 'findings', place: 'section', ids: ['sources', 'graph'] },
      ],
    })
  })
})
