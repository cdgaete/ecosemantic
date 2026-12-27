import { fireEvent, render, screen, within } from '@testing-library/react'
import { DataTable, type Column } from '@/window/DataTable'

interface Row {
  name: string
  uncertainty: string
  description: string
  formula?: string
}

const ROWS: Row[] = [
  { name: 'heat', uncertainty: 'lognormal', description: 'Combustibles de refinería' },
  { name: 'electricity', uncertainty: 'uniform', description: 'Electricidad de red' },
]

function columns(): Column<Row>[] {
  return [
    { key: 'name', header: 'Name', render: (r) => r.name },
    { key: 'uncertainty', header: 'Uncertainty', folds: 'line', render: (r) => r.uncertainty },
    {
      key: 'description',
      header: 'Description',
      folds: 'line',
      clamp: true,
      toggles: true,
      render: (r) => r.description,
    },
  ]
}

function lineRows(container: HTMLElement): HTMLTableRowElement[] {
  return [...container.querySelectorAll('tbody tr')].filter((row) => row.classList.contains('@lg:hidden')) as HTMLTableRowElement[]
}

it('folds line columns into one line under the row', () => {
  const { container } = render(<DataTable columns={columns()} rows={ROWS} rowKey={(r) => r.name} />)
  const rows = lineRows(container)
  expect(rows).toHaveLength(2)
  const line = rows[0]
  expect(line).toHaveClass('@lg:hidden')
  const cells = line.querySelectorAll('td')
  expect(cells).toHaveLength(1)
  expect(cells[0].colSpan).toBe(3)
  expect(cells[0].textContent).toBe('lognormal · Combustibles de refinería')
})

it('skips an empty value and its dot', () => {
  const rows: Row[] = [{ name: 'heat', uncertainty: 'lognormal', description: '' }]
  const { container } = render(<DataTable columns={columns()} rows={rows} rowKey={(r) => r.name} />)
  const line = lineRows(container)[0]
  expect(line).toBeDefined()
  const cell = line.querySelector('td')!
  expect(cell.textContent).toBe('lognormal')
  expect(cell.textContent).not.toContain('·')
})

it('draws a block column on a line of its own before the joined line', () => {
  const rows: Row[] = [{ ...ROWS[0], formula: 'heat * 2' }, ROWS[1]]
  const cols: Column<Row>[] = [
    ...columns(),
    { key: 'formula', header: 'Formula', folds: 'block', render: (r) => r.formula ?? '' },
  ]
  const { container } = render(<DataTable columns={cols} rows={rows} rowKey={(r) => r.name} />)
  const line = lineRows(container)[0]
  expect(line).toBeDefined()
  const cell = line.querySelector('td')!
  expect(cell.colSpan).toBe(4)
  const divs = [...cell.children[0].children]
  const block = divs.find((div) => div.textContent === 'heat * 2')
  const joined = divs.find((div) => div.className.includes('flex'))
  expect(block).toBeDefined()
  expect(joined).toBeDefined()
  expect(divs.indexOf(block!)).toBeLessThan(divs.indexOf(joined!))
})

it('lets the line row add no width to the table', () => {
  const { container } = render(<DataTable columns={columns()} rows={ROWS} rowKey={(r) => r.name} />)
  const cell = lineRows(container)[0].querySelector('td')!
  expect(cell.children).toHaveLength(1)
  expect(cell.children[0]).toHaveClass('w-0', 'min-w-full')
})

it('wraps an opened line as one paragraph', () => {
  const onToggle = vi.fn()
  const { container, rerender } = render(
    <DataTable columns={columns()} rows={ROWS} rowKey={(r) => r.name} open={new Set()} onToggle={onToggle} />,
  )
  const closed = lineRows(container)[0].querySelector('td')!.firstElementChild!.children[0]
  expect(closed).toHaveClass('flex')

  rerender(<DataTable columns={columns()} rows={ROWS} rowKey={(r) => r.name} open={new Set(['heat'])} onToggle={onToggle} />)
  const joined = lineRows(container)[0].querySelector('td')!.firstElementChild!.children[0] as HTMLElement
  expect(joined).not.toHaveClass('flex')
  const values = [...joined.children].filter((el) => el.tagName === 'SPAN')
  expect(values.length).toBeGreaterThan(0)
  for (const value of values) expect(value).not.toHaveClass('whitespace-nowrap')
})

it('opens a row from its toggle and passes open to render', () => {
  const onToggle = vi.fn()
  const cols: Column<Row>[] = [
    { key: 'name', header: 'Name', render: (r, open) => `${r.name} ${open ? 'open' : 'closed'}` },
    ...columns().slice(1),
  ]
  const { container, rerender } = render(
    <DataTable columns={cols} rows={ROWS} rowKey={(r) => r.name} open={new Set()} onToggle={onToggle} />,
  )
  const heat = container.querySelectorAll('tbody tr')[0] as HTMLElement
  fireEvent.click(within(heat).getByRole('button', { name: 'Open the row' }))
  expect(onToggle).toHaveBeenCalledWith('heat')

  rerender(<DataTable columns={cols} rows={ROWS} rowKey={(r) => r.name} open={new Set(['heat'])} onToggle={onToggle} />)
  const openHeat = container.querySelectorAll('tbody tr')[0] as HTMLElement
  const close = within(openHeat).getByRole('button', { name: 'Close the row' })
  expect(close).toHaveAttribute('aria-expanded', 'true')
  expect(close).toHaveTextContent('▾')
  expect(close).toHaveClass('text-accent')
  const description = within(openHeat).getByText('Combustibles de refinería')
  expect(description).not.toHaveClass('truncate')
  expect(within(openHeat).getByText('heat open')).toBeInTheDocument()
  const other = container.querySelectorAll('tbody tr')[2] as HTMLElement
  expect(within(other).getByText('electricity closed')).toBeInTheDocument()
})

it('draws no toggle without open and onToggle', () => {
  const { container } = render(<DataTable columns={columns()} rows={ROWS} rowKey={(r) => r.name} />)
  expect(lineRows(container)).toHaveLength(2)
  expect(screen.queryByRole('button', { name: 'Open the row' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Close the row' })).toBeNull()
})

it('keeps the row\'s bottom border where the line row is hidden', () => {
  const { container } = render(<DataTable columns={columns()} rows={ROWS} rowKey={(r) => r.name} />)
  const heat = container.querySelectorAll('tbody tr')[0]
  for (const cell of heat.querySelectorAll('td')) {
    expect(cell).toHaveClass('border-b', '@max-lg:border-b-0')
  }
  const plain = render(
    <DataTable
      columns={[{ key: 'name', header: 'Name', render: (r: Row) => r.name }]}
      rows={[ROWS[0]]}
      rowKey={(r) => r.name}
    />,
  )
  const cell = plain.container.querySelector('tbody tr td')
  expect(cell).toHaveClass('border-b')
  expect(cell).not.toHaveClass('@max-lg:border-b-0')
})
