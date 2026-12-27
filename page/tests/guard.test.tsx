import { fireEvent, render, screen } from '@testing-library/react'
import { Guard, PageGuard } from '@/window/Guard'

function Throwing({ error }: { error: unknown }): never {
  throw error
}

describe('the guards', () => {
  beforeEach(() => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('names the part and the error in place of a part that throws', () => {
    render(
      <Guard part="The graph" path="/a">
        <Throwing error={new Error('no stage named x')} />
      </Guard>,
    )
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('The graph could not be drawn')
    expect(alert).toHaveTextContent('no stage named x')
  })

  it('names a thrown value that is no error', () => {
    render(
      <Guard part="The graph" path="/a">
        <Throwing error="broken" />
      </Guard>,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('broken')
  })

  it('draws the part again on Try again, and the panel again if it throws again', () => {
    let broken = true
    function Sometimes() {
      if (broken) throw new Error('still broken')
      return <p>the part</p>
    }
    render(
      <Guard part="The graph" path="/a">
        <Sometimes />
      </Guard>,
    )
    expect(screen.getByRole('alert')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    broken = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('the part')).toBeInTheDocument()
  })

  it('clears on a change of path, not of query', () => {
    let broken = true
    function Sometimes() {
      if (broken) throw new Error('broke')
      return <p>the part</p>
    }
    const view = render(
      <Guard part="The graph" path="/a">
        <Sometimes />
      </Guard>,
    )
    expect(screen.getByRole('alert')).toBeInTheDocument()
    broken = false
    view.rerender(
      <Guard part="The graph" path="/a">
        <Sometimes />
      </Guard>,
    )
    expect(screen.getByRole('alert')).toBeInTheDocument()
    view.rerender(
      <Guard part="The graph" path="/b">
        <Sometimes />
      </Guard>,
    )
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('the part')).toBeInTheDocument()
  })

  it('draws the whole page’s panel with Reload', () => {
    render(
      <PageGuard>
        <Throwing error={new Error('everything broke')} />
      </PageGuard>,
    )
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('The page could not be drawn')
    expect(alert).toHaveTextContent('everything broke')
    expect(screen.getByRole('button', { name: 'Reload' })).toBeInTheDocument()
  })
})
