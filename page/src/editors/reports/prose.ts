import type { BodyPart, CitedFigure } from '@/api/types'

const PLACEHOLDER = 'data-placeholder'
const CHIP = 'rounded-sm border border-accent bg-accent px-1 text-xs text-accent-foreground'

function labelFor(figures: CitedFigure[], term: string): string | null {
  return figures.find((figure) => figure.key === term)?.label ?? null
}

function chip(source: string, shown: string, label: string | null): HTMLElement {
  const element = document.createElement('span')
  element.setAttribute('contenteditable', 'false')
  element.setAttribute(PLACEHOLDER, source)
  element.className = CHIP
  element.textContent = shown
  if (label !== null) element.title = label
  return element
}

/**
 * The chip of a figure a person inserts into a narrative: the placeholder the body carries it by,
 * and the value the report prints for it.
 */
export function chipOf(figure: CitedFigure): HTMLElement {
  return chip(figure.placeholder, figure.printed, figure.label)
}

/**
 * The body of a narrative written into an editable root: the text between its placeholders as text
 * nodes and each placeholder as a chip showing what prose prints it as, or an ellipsis while the
 * report answers it nothing, titled by the figure it cites where the report holds one.
 */
export function drawBody(root: HTMLElement, parts: BodyPart[], figures: CitedFigure[]): void {
  root.replaceChildren()
  for (const part of parts) {
    if (part.kind === 'text') {
      root.append(document.createTextNode(part.text))
      continue
    }
    root.append(chip(part.source, part.printed ?? '…', labelFor(figures, part.term)))
  }
}

/**
 * The body an editable root stands as: each text node's text, each chip's placeholder, and a line
 * a browser opened, or a break it drew, read back as a newline, in the order they stand.
 */
export function bodyOf(root: HTMLElement): string {
  let body = ''
  const walk = (node: Node): void => {
    if (node.nodeType === Node.TEXT_NODE) {
      body += node.nodeValue ?? ''
      return
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return
    const element = node as HTMLElement
    const source = element.getAttribute(PLACEHOLDER)
    if (source !== null) {
      body += source
      return
    }
    if (element.tagName === 'BR') {
      body += '\n'
      return
    }
    if (element.tagName === 'DIV' && body !== '') body += '\n'
    for (const child of Array.from(element.childNodes)) walk(child)
  }
  for (const child of Array.from(root.childNodes)) walk(child)
  return body
}
