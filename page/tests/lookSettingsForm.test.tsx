import { fireEvent, screen, within } from '@testing-library/react'
import { useState } from 'react'
import type { LookSettings } from '@/api/types'
import { LookSettingsForm } from '@/components/LookSettingsForm'
import { expectNoAxeViolations } from './axe'
import { renderAt } from './render'

const EMPTY: LookSettings = {
  text_size: null,
  margins: null,
  spacing: null,
  paper: null,
  primary: null,
  accent: null,
  contents: null,
  section_page: null,
  appendix: null,
}

const FULL: LookSettings = {
  text_size: 'small',
  margins: 'narrow',
  spacing: 'narrow',
  paper: 'letter',
  primary: '#112233',
  accent: '#445566',
  contents: true,
  section_page: true,
  appendix: 'findings',
}

const LOOKS = [
  { name: 'plain', held: true },
  { name: 'sepia', held: false },
]

const SECTIONS = [
  { id: 'findings', name: '1 Findings' },
  { id: 'data', name: '2 Data' },
]

const UNSTATED = { look: 'As the look has it', settings: 'As the look has it' }
const BRAND = { primary: '#123456', accent: '#abcdef' }

function Harness({
  initial = EMPTY,
  initialLook = '',
  onChange,
}: {
  initial?: LookSettings
  initialLook?: string
  onChange: (look: string, settings: LookSettings) => void
}) {
  const [look, setLook] = useState(initialLook)
  const [settings, setSettings] = useState(initial)
  return (
    <LookSettingsForm
      look={look}
      looks={LOOKS}
      settings={settings}
      sections={SECTIONS}
      unstated={UNSTATED}
      brand={BRAND}
      onChange={(nextLook, nextSettings) => {
        setLook(nextLook)
        setSettings(nextSettings)
        onChange(nextLook, nextSettings)
      }}
    />
  )
}

it('reads the unstated look first and each look with whether the server holds it', () => {
  renderAt('/', <Harness onChange={vi.fn()} />)
  const look = screen.getByLabelText('Look')
  expect(within(look).getAllByRole('option').map((option) => option.textContent)).toEqual([
    'As the look has it',
    'plain',
    'sepia (not held)',
  ])
  expect(look).toHaveValue('')
})

it('sends a chosen look and an empty string when set back, leaving settings unchanged', () => {
  const onChange = vi.fn()
  renderAt('/', <Harness initial={FULL} initialLook="plain" onChange={onChange} />)
  const look = screen.getByLabelText('Look')
  fireEvent.change(look, { target: { value: 'sepia' } })
  expect(onChange).toHaveBeenLastCalledWith('sepia', FULL)
  fireEvent.change(look, { target: { value: '' } })
  expect(onChange).toHaveBeenLastCalledWith('', FULL)
})

const SETTINGS: {
  label: string
  value: string
  key: keyof LookSettings
  expected: unknown
}[] = [
  { label: 'Text size', value: 'large', key: 'text_size', expected: 'large' },
  { label: 'Margins', value: 'wide', key: 'margins', expected: 'wide' },
  { label: 'Space between parts', value: 'wide', key: 'spacing', expected: 'wide' },
  { label: 'Paper', value: 'a4', key: 'paper', expected: 'a4' },
  { label: 'Contents', value: 'false', key: 'contents', expected: false },
  { label: 'Each section starts a page', value: 'false', key: 'section_page', expected: false },
  { label: 'Appendix starts at', value: 'data', key: 'appendix', expected: 'data' },
]

it.each(SETTINGS)('sends the value of $label and null set back, the others unchanged', ({ label, value, key, expected }) => {
  const onChange = vi.fn()
  renderAt('/', <Harness initial={FULL} onChange={onChange} />)
  const select = screen.getByLabelText(label)
  fireEvent.change(select, { target: { value } })
  expect(onChange).toHaveBeenLastCalledWith('', { ...FULL, [key]: expected })
  fireEvent.change(select, { target: { value: '' } })
  expect(onChange).toHaveBeenLastCalledWith('', { ...FULL, [key]: null })
})

it('offers the settings values under their plain names', () => {
  renderAt('/', <Harness onChange={vi.fn()} />)
  const options = (label: string) =>
    within(screen.getByLabelText(label))
      .getAllByRole('option')
      .map((option) => option.textContent)
  expect(options('Text size')).toEqual(['As the look has it', 'Small', 'Normal', 'Large'])
  expect(options('Margins')).toEqual(['As the look has it', 'Narrow', 'Normal', 'Wide'])
  expect(options('Space between parts')).toEqual(['As the look has it', 'Narrow', 'Normal', 'Wide'])
  expect(options('Paper')).toEqual(['As the look has it', 'A4', 'Letter'])
  expect(options('Contents')).toEqual(['As the look has it', 'After page 1', 'None'])
  expect(options('Each section starts a page')).toEqual(['As the look has it', 'Yes', 'No'])
})

it('lists the report sections and no opening under Appendix starts at', () => {
  renderAt('/', <Harness onChange={vi.fn()} />)
  const options = within(screen.getByLabelText('Appendix starts at'))
    .getAllByRole('option')
    .map((option) => option.textContent)
  expect(options).toEqual(['As the look has it', '1 Findings', '2 Data'])
})

it('shows a colour input beside Another colour starting at the brand’s colour', () => {
  const onChange = vi.fn()
  renderAt('/', <Harness initial={EMPTY} onChange={onChange} />)
  const select = screen.getByLabelText('Primary colour')
  expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual([
    'As the look has it',
    'Another colour',
  ])
  expect(screen.queryByLabelText('Primary colour value')).toBeNull()
  fireEvent.change(select, { target: { value: 'custom' } })
  expect(onChange).toHaveBeenLastCalledWith('', { ...EMPTY, primary: '#123456' })
  expect(screen.getByLabelText('Primary colour value')).toHaveValue('#123456')
})

it('sends a typed colour and null when the colour is set back', () => {
  const onChange = vi.fn()
  renderAt('/', <Harness initial={FULL} onChange={onChange} />)
  const input = screen.getByLabelText('Primary colour value')
  expect(input).toHaveValue('#112233')
  fireEvent.change(input, { target: { value: '#ff0000' } })
  expect(onChange).toHaveBeenLastCalledWith('', { ...FULL, primary: '#ff0000' })
  const select = screen.getByLabelText('Primary colour')
  fireEvent.change(select, { target: { value: '' } })
  expect(onChange).toHaveBeenLastCalledWith('', { ...FULL, primary: null })
  expect(screen.queryByLabelText('Primary colour value')).toBeNull()
})

it('draws the settings form with no axe violation', async () => {
  const view = renderAt('/', <Harness initial={FULL} onChange={vi.fn()} />)
  await expectNoAxeViolations(view.container)
})
