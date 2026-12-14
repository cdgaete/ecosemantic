import type { BodyPart, CitedFigure } from '@/api/types'
import { bodyOf, chipOf, drawBody } from '@/editors/reports/prose'

function root(): HTMLElement {
  const element = document.createElement('div')
  document.body.append(element)
  return element
}

const mining: CitedFigure = {
  key: 'share:c:mining',
  placeholder: '{{share:c:mining}}',
  label: 'share of mining',
  printed: '34%',
  block_id: 'processes',
  alias: 'c',
  content_hash: 'a'.repeat(64),
  short_hash: 'aaaaaa…aaaa',
}

const BODY = 'Mining is {{share:c:mining|2}} of {{total:c}}.\nBoth {{sum(share:c:mining,share:c:power)}} {x}'

function parts(): BodyPart[] {
  return [
    { kind: 'text', text: 'Mining is ' },
    { kind: 'placeholder', source: '{{share:c:mining|2}}', term: 'share:c:mining', printed: '34%' },
    { kind: 'text', text: ' of ' },
    { kind: 'placeholder', source: '{{total:c}}', term: 'total:c', printed: '4.00 kg CO2-Eq' },
    { kind: 'text', text: '.\nBoth ' },
    { kind: 'placeholder', source: '{{sum(share:c:mining,share:c:power)}}', term: 'sum(share:c:mining,share:c:power)', printed: '70.0%' },
    { kind: 'text', text: ' {x}' },
  ]
}

describe('a narrative body drawn where it stands', () => {
  it('reads back the body it draws, byte for byte', () => {
    const element = root()
    drawBody(element, parts(), [mining])
    expect(bodyOf(element)).toBe(BODY)
    const chips = element.querySelectorAll('[data-placeholder]')
    expect(chips).toHaveLength(3)
    expect(chips[0]).toHaveTextContent('34%')
    expect(chips[0]).toHaveAttribute('contenteditable', 'false')
    expect(chips[1]).toHaveTextContent('4.00 kg CO2-Eq')
    expect(chips[2]).toHaveTextContent('70.0%')
  })

  it('names the figure of a placeholder that resolves by its title', () => {
    const element = root()
    drawBody(element, parts(), [mining])
    expect(element.querySelector('[data-placeholder="{{share:c:mining|2}}"]')).toHaveAttribute('title', 'share of mining')
    expect(element.querySelector('[data-placeholder="{{total:c}}"]')).not.toHaveAttribute('title')
  })

  it('draws a placeholder that does not resolve as a chip showing …', () => {
    const element = root()
    drawBody(element, [{ kind: 'placeholder', source: '{{score:c:gone}}', term: 'score:c:gone', printed: null }], [])
    expect(element.querySelector('[data-placeholder="{{score:c:gone}}"]')).toHaveTextContent('…')
    expect(bodyOf(element)).toBe('{{score:c:gone}}')
  })

  it('writes a chip inserted from a figure as its placeholder', () => {
    const element = root()
    element.append(document.createTextNode('The score is '), chipOf(mining), document.createTextNode('.'))
    expect(bodyOf(element)).toBe('The score is {{share:c:mining}}.')
    expect(chipOf(mining)).toHaveTextContent('34%')
    expect(chipOf(mining)).toHaveAttribute('data-placeholder', '{{share:c:mining}}')
  })

  it('draws a chip in the colour the accent fill reads its text in', () => {
    const element = root()
    drawBody(element, parts(), [mining])
    expect(element.querySelector('[data-placeholder="{{share:c:mining|2}}"]')).toHaveClass('text-accent-foreground')
    expect(chipOf(mining)).toHaveClass('text-accent-foreground')
  })

  it('reads a line a browser opened and a break as a newline', () => {
    const broken = root()
    broken.append(document.createTextNode('one'), document.createElement('br'), document.createTextNode('two'))
    expect(bodyOf(broken)).toBe('one\ntwo')
    const divided = root()
    const first = document.createElement('div')
    first.textContent = 'one'
    const second = document.createElement('div')
    second.append(document.createElement('br'))
    divided.append(first, second)
    expect(bodyOf(divided)).toBe('one\n\n')
  })
})
