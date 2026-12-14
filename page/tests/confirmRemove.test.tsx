import { fireEvent, render, screen } from '@testing-library/react'
import { ConfirmRemove } from '@/window/ConfirmRemove'

function open(title: string, remove: () => void) {
  render(<ConfirmRemove label="Remove the block Sources" title={title} remove={remove} />)
  fireEvent.click(screen.getByRole('button', { name: 'Remove the block Sources' }))
}

it('removes nothing on Cancel and removes once on Remove', () => {
  const remove = vi.fn()
  open('Remove the block Sources?', remove)
  expect(screen.getByRole('alertdialog')).toHaveTextContent('Remove the block Sources?')
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(remove).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Remove the block Sources' }))
  fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
  expect(remove).toHaveBeenCalledTimes(1)
})

it('opens nothing while its trigger is disabled', () => {
  const remove = vi.fn()
  render(<ConfirmRemove label="Remove the block Sources" title="Remove the block Sources?" disabled remove={remove} />)
  fireEvent.click(screen.getByRole('button', { name: 'Remove the block Sources' }))
  expect(screen.queryByRole('alertdialog')).toBeNull()
})
