import { render, screen } from '@testing-library/react'
import { DataTable } from '@/window/DataTable'
import { pins, scrollRoom } from '@/window/pinned'
import { PinnedPage } from '@/window/PinnedPage'
import { Section } from '@/window/Section'

const ROOM = window.innerHeight

afterEach(() => {
  vi.restoreAllMocks()
  window.innerHeight = ROOM
})

function stubHeights() {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ height: 40 } as DOMRect)
}

it('pins a part while it and what is above it take a third of the room or less', () => {
  expect(pins(0, 30, 90)).toBe(true)
  expect(pins(10, 20, 90)).toBe(true)
  expect(pins(10, 21, 90)).toBe(false)
})

it('measures the room of the nearest scrolling ancestor', () => {
  const { container } = render(
    <div style={{ overflowY: 'auto' }}>
      <div>
        <div data-testid="nested" />
      </div>
    </div>,
  )
  const scroller = container.firstElementChild as HTMLElement
  Object.defineProperty(scroller, 'clientHeight', { value: 600 })
  expect(scrollRoom(screen.getByTestId('nested'))).toBe(600)
})

it('pins every heading cell of a DataTable, in a box that clips', () => {
  render(<DataTable columns={[{ key: 'a', header: 'A', render: (r: string) => r }]} rows={['x']} rowKey={(r) => r} />)
  for (const header of screen.getAllByRole('columnheader')) expect(header).toHaveClass('sticky')
  const table = screen.getByRole('table')
  expect(table).toHaveClass('border-separate')
  expect(table.parentElement).toHaveClass('overflow-x-clip')
  expect(table.parentElement).not.toHaveClass('overflow-x-auto')
})

it('pins a section header with its controls', () => {
  render(
    <Section title="Inputs" sectionKey="pinned-controls" controls={<label>Cut-off</label>}>
      <div />
    </Section>,
  )
  const header = screen.getByRole('button', { name: 'Inputs' }).closest('.sticky')
  expect(header).not.toBeNull()
  expect(header).toContainElement(screen.getByText('Cut-off'))
})

it('draws a section note after its title', () => {
  render(
    <Section title="Inputs" sectionKey="pinned-note" note="rows 1–100">
      <div />
    </Section>,
  )
  const header = screen.getByRole('button', { name: 'Inputs' }).closest('.sticky')
  expect(header).not.toBeNull()
  expect(header).toHaveTextContent('rows 1–100')
  expect(header!.textContent!.indexOf('rows 1–100')).toBeGreaterThan(header!.textContent!.indexOf('Inputs'))
})

it('pins the bar of a PinnedPage', () => {
  render(
    <PinnedPage bar={<span>Bar</span>}>
      <span>Body</span>
    </PinnedPage>,
  )
  expect(screen.getByText('Bar').parentElement).toHaveClass('sticky')
})

it('stacks a section header under the bar above it', () => {
  window.innerHeight = 768
  stubHeights()
  render(
    <PinnedPage bar={<span>Bar</span>}>
      <Section title="Inputs" sectionKey="stacked-under-bar">
        <div data-testid="body" />
      </Section>
    </PinnedPage>,
  )
  const header = screen.getByRole('button', { name: 'Inputs' }).closest('.sticky') as HTMLElement | null
  expect(header).not.toBeNull()
  expect(header!.style.top).toBe('40px')
  expect(screen.getByTestId('body').parentElement!.style.getPropertyValue('--pin-head')).toBe('80px')
})

it('lets a section header scroll when it and the bar would take more than a third of the room', () => {
  window.innerHeight = 200
  stubHeights()
  render(
    <PinnedPage bar={<span>Bar</span>}>
      <Section title="Inputs" sectionKey="scrolling-under-bar">
        <div data-testid="body" />
      </Section>
    </PinnedPage>,
  )
  expect(screen.getByText('Bar').parentElement).toHaveClass('sticky')
  expect(screen.getByRole('button', { name: 'Inputs' }).closest('.sticky')).toBeNull()
  expect(screen.getByTestId('body').parentElement!.style.getPropertyValue('--pin-head')).toBe('')
})
