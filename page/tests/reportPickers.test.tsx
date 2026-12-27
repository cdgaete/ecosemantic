import { useState } from 'react'
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { api } from '@/api/client'
import type { Answer, Holding, ParameterSpace, ReportAnswer } from '@/api/types'
import { ParametersPicker, StagePicker, StagesPicker } from '@/editors/reports/pickers'
import parametersFixture from './fixtures/parameters.json'
import reportFixture from './fixtures/report.json'
import { renderAt } from './render'

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return {
    ...original,
    api: { ...original.api, version: vi.fn(), holding: vi.fn(), parameters: vi.fn() },
  }
})

const held = reportFixture as unknown as ReportAnswer
const report = held.value
const parametersAnswer = parametersFixture as unknown as Answer<ParameterSpace>

function holdsWith(stages: string[]): void {
  vi.mocked(api.holding).mockResolvedValue({ avoided: [], stages, only_avoided: [], avoided_in: [], unstaged: false })
}

function withParameters(space: ParameterSpace): void {
  vi.mocked(api.parameters).mockResolvedValue({ ...parametersAnswer, value: space })
}

function byLabel(name: string): HTMLElement {
  return screen.getByRole('button', { name: new RegExp('^' + name + '(: |$)') })
}

function opens(name: string): void {
  fireEvent.pointerDown(byLabel(name), { button: 0, ctrlKey: false })
}

async function loaded(name: string): Promise<HTMLElement> {
  await waitFor(() => expect(byLabel(name)).toBeEnabled())
  return byLabel(name)
}

function optionTexts(role: 'menuitemcheckbox' | 'menuitem'): string[] {
  return screen.getAllByRole(role).map((item) => (item.textContent ?? '').replace(/\s+/g, ' ').trim())
}

function ManyStages({ initial, ordered }: { initial: string[]; ordered: boolean }) {
  const [value, setValue] = useState(initial)
  return <StagesPicker report={report} alias="widget" label="Stages" value={value} ordered={ordered} onChange={setValue} />
}

function OneStage({ initial }: { initial: string | null }) {
  const [value, setValue] = useState(initial)
  return <StagePicker report={report} alias="widget" label="Stage" none="Any stage" value={value} onChange={setValue} />
}

function ManyParameters({ initial, alias = 'widget' }: { initial: string[]; alias?: string }) {
  const [value, setValue] = useState(initial)
  return <ParametersPicker report={report} alias={alias} value={value} onChange={setValue} />
}

function OneParameter({ initial }: { initial: string[] }) {
  const [value, setValue] = useState(initial)
  return (
    <ParametersPicker
      report={report}
      alias="widget"
      label="Stated per"
      none="The product's unit (cubic meter)"
      one
      value={value}
      onChange={setValue}
    />
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  holdsWith(['A1-A3', 'C4'])
  withParameters(parametersAnswer.value)
})

describe('a picker of stages', () => {
  it('lists each stage its processes state once, in first order, and chooses and removes by check box', async () => {
    renderAt('/', <ManyStages initial={[]} ordered={false} />)
    const trigger = await loaded('Stages')
    expect(api.holding).toHaveBeenCalledWith(report.sources[0].product_system_id, report.sources[0].content_hash)
    expect(trigger).toHaveTextContent('Choose the stages')
    opens('Stages')
    expect(optionTexts('menuitemcheckbox')).toEqual(['A1-A3', 'C4'])
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'A1-A3' }))
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'C4' }))
    expect(trigger).toHaveTextContent('A1-A3… and 1 more')
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'A1-A3' }))
    expect(trigger).toHaveTextContent('C4')
  })

  it('keeps a chosen stage the model holds not first, marked, and takes it out', async () => {
    renderAt('/', <ManyStages initial={['Ghost', 'C4']} ordered={false} />)
    const trigger = await loaded('Stages')
    expect(trigger).toHaveTextContent('Ghost (not in the model)… and 1 more')
    opens('Stages')
    expect(optionTexts('menuitemcheckbox')).toEqual(['Ghost not in the model', 'A1-A3', 'C4'])
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: /Ghost/ }))
    expect(trigger).toHaveTextContent('C4')
  })

  it('names the first chosen stage and how many more while closed', async () => {
    holdsWith(['A1-A3', 'C4', 'Beneficios y cargas', 'Use'])
    renderAt(
      '/',
      <ManyStages initial={['Beneficios y cargas', 'A1-A3', 'C4', 'Use']} ordered={false} />,
    )
    const trigger = await loaded('Stages')
    expect(trigger).toHaveTextContent('Beneficios y cargas… and 3 more')
    expect(
      screen.getByRole('button', { name: 'Stages: Beneficios y cargas… and 3 more' }),
    ).toBeInTheDocument()
  })

  it('puts chosen stages in order under the trigger with arrows at the right end', async () => {
    holdsWith(['A1-A3', 'C4', 'Use'])
    renderAt('/', <ManyStages initial={['A1-A3', 'C4', 'Use']} ordered />)
    const trigger = await loaded('Stages')
    const names = () =>
      Array.from(screen.getByRole('list').children).map((item) => (item.textContent ?? '').replace(/[↑↓×]/g, '').replace(/\s+/g, ' ').trim())
    expect(trigger).toHaveTextContent('Choose the stages')
    expect(screen.getByRole('list').textContent).toContain('A1-A3')
    const first = screen.getByRole('button', { name: 'Move up A1-A3' })
    const last = screen.getByRole('button', { name: 'Move down Use' })
    expect(first).toHaveAttribute('aria-disabled', 'true')
    expect(last).toHaveAttribute('aria-disabled', 'true')
    expect(first).toBeEnabled()
    expect(last).toBeEnabled()
    first.focus()
    fireEvent.click(first)
    expect(first).toHaveFocus()
    last.focus()
    fireEvent.click(last)
    expect(last).toHaveFocus()
    expect(names()).toEqual(['A1-A3', 'C4', 'Use'])
    expect(screen.getByRole('button', { name: 'Move up C4' })).toHaveTextContent('↑')
    expect(screen.getByRole('button', { name: 'Move down C4' })).toHaveTextContent('↓')
    expect(screen.getByRole('button', { name: 'Remove C4' })).toHaveTextContent('×')
    fireEvent.click(screen.getByRole('button', { name: 'Move up C4' }))
    expect(names()).toEqual(['C4', 'A1-A3', 'Use'])
    fireEvent.click(screen.getByRole('button', { name: 'Move down C4' }))
    expect(names()).toEqual(['A1-A3', 'C4', 'Use'])
    fireEvent.click(screen.getByRole('button', { name: 'Remove C4' }))
    expect(names()).toEqual(['A1-A3', 'Use'])
  })

  it('picks one stage or none over the same list and marks', async () => {
    renderAt('/', <OneStage initial={null} />)
    const trigger = await loaded('Stage')
    expect(trigger).toHaveTextContent('Any stage')
    opens('Stage')
    expect(optionTexts('menuitem')).toEqual(['Any stage', 'A1-A3', 'C4'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'C4' }))
    expect(trigger).toHaveTextContent('C4')
    opens('Stage')
    fireEvent.click(screen.getByRole('menuitem', { name: 'Any stage' }))
    expect(trigger).toHaveTextContent('Any stage')
  })

  it('keeps a single chosen stage the model holds not marked and can clear it', async () => {
    renderAt('/', <OneStage initial="Ghost" />)
    const trigger = await loaded('Stage')
    expect(trigger).toHaveTextContent('Ghost')
    expect(trigger).toHaveTextContent('not in the model')
    opens('Stage')
    expect(optionTexts('menuitem')).toEqual(['Ghost not in the model', 'Any stage', 'A1-A3', 'C4'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'Any stage' }))
    expect(trigger).toHaveTextContent('Any stage')
  })

  it('says the version is loading on its trigger while it loads', () => {
    vi.mocked(api.holding).mockReturnValue(new Promise<Holding>(() => {}))
    renderAt('/', <ManyStages initial={[]} ordered={false} />)
    const trigger = byLabel('Stages')
    expect(trigger).toBeDisabled()
    expect(trigger).toHaveTextContent('Loading the stages…')
    expect(screen.queryByRole('menu')).toBeNull()
  })

  it('offers nothing and says why for a source that was not read', () => {
    const unread = {
      ...report,
      sources: report.sources.map((source) => (source.alias === 'widget' ? { ...source, state: 'version_missing' as const, reason: 'the pinned version was not found' } : source)),
    }
    renderAt('/', <StagesPicker report={unread} alias="widget" label="Stages" value={[]} ordered={false} onChange={vi.fn()} />)
    expect(screen.getByText('the pinned version was not found')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Stages(: |$)/ })).toBeNull()
    expect(api.holding).not.toHaveBeenCalled()
  })

  it('is reached and chosen by keyboard alone', async () => {
    renderAt('/', <ManyStages initial={[]} ordered={false} />)
    const trigger = await loaded('Stages')
    trigger.focus()
    expect(trigger).toHaveFocus()
    fireEvent.keyDown(trigger, { key: 'Enter' })
    const item = screen.getByRole('menuitemcheckbox', { name: 'A1-A3' })
    expect(screen.getByRole('menu')).toBeInTheDocument()
    item.focus()
    fireEvent.keyDown(item, { key: 'Enter' })
    expect(trigger).toHaveTextContent('A1-A3')
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('menu')).toBeNull())
  })

  it('reaches every ordered list control by keyboard', async () => {
    renderAt('/', <ManyStages initial={['A1-A3', 'C4']} ordered />)
    await loaded('Stages')
    for (const name of ['Move up C4', 'Move down A1-A3', 'Remove A1-A3']) {
      const control = screen.getByRole('button', { name })
      control.focus()
      expect(control).toHaveFocus()
      expect(control).toBeEnabled()
    }
  })

  it('keeps focus in the ordered list when a stage is removed', async () => {
    renderAt('/', <ManyStages initial={['A1-A3', 'C4', 'Use']} ordered />)
    const trigger = await loaded('Stages')
    const removeC4 = screen.getByRole('button', { name: 'Remove C4' })
    removeC4.focus()
    fireEvent.click(removeC4)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Remove Use' })).toHaveFocus())
    const removeUse = screen.getByRole('button', { name: 'Remove Use' })
    removeUse.focus()
    fireEvent.click(removeUse)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Remove A1-A3' })).toHaveFocus(),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Remove A1-A3' }))
    await waitFor(() => expect(trigger).toHaveFocus())
  })

  it('keeps the stage menu open across ticks until Escape or a click outside', async () => {
    renderAt(
      '/',
      <>
        <ManyStages initial={[]} ordered={false} />
        <button type="button">Outside</button>
      </>,
    )
    const trigger = await loaded('Stages')
    const outside = screen.getByRole('button', { name: 'Outside' })
    opens('Stages')
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'A1-A3' }))
    expect(screen.getByRole('menu')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'C4' }))
    expect(screen.getByRole('menu')).toBeInTheDocument()
    expect(trigger).toHaveTextContent('A1-A3… and 1 more')
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('menu')).toBeNull())
    opens('Stages')
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'A1-A3' }))
    expect(screen.getByRole('menu')).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 0))
    fireEvent.pointerDown(outside, {
      button: 0,
      ctrlKey: false,
    })
    fireEvent.click(outside)
    await waitFor(() => expect(screen.queryByRole('menu')).toBeNull())
  })

  it('names each picker trigger by its field and what it shows, marks included', async () => {
    renderAt('/', <ManyStages initial={['Ghost', 'C4']} ordered={false} />)
    const stages = await waitFor(() =>
      screen.getByRole('button', { name: 'Stages: Ghost (not in the model)… and 1 more' }),
    )
    expect(stages).toHaveTextContent('Ghost (not in the model)… and 1 more')
    cleanup()
    renderAt('/', <OneStage initial="Ghost" />)
    const stage = await waitFor(() =>
      screen.getByRole('button', { name: 'Stage: Ghost not in the model' }),
    )
    expect(stage).toHaveTextContent('Ghost')
    cleanup()
    renderAt('/', <ManyParameters initial={['ghost', 'ore_grade']} />)
    const parameters = await waitFor(() =>
      screen.getByRole('button', { name: 'Parameters: Choose a parameter' }),
    )
    expect(parameters).toHaveTextContent('Choose a parameter')
  })
})

describe('a picker of parameter names', () => {
  function manyParameters(): ParameterSpace {
    const sample = parametersAnswer.value.parameters[0]
    const names = ['ore_grade', 'mass_wet', ...Array.from({ length: 130 }, (_, index) => `param_${index}`)]
    return {
      ...parametersAnswer.value,
      parameters: names.map((name) => ({ ...sample, name, description: '' })),
    }
  }

  it('reads the parameters at the pinned hash and variant, narrows them by typing, chooses in order and removes', async () => {
    withParameters(manyParameters())
    renderAt('/', <ManyParameters initial={[]} alias="lighter" />)
    const trigger = await loaded('Parameters')
    expect(api.parameters).toHaveBeenCalledWith(report.sources[1].product_system_id, report.sources[1].content_hash, 'lighter')
    fireEvent.click(trigger)
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getAllByRole('checkbox')).toHaveLength(132)
    const filter = within(dialog).getByLabelText('Filter the parameters')
    fireEvent.change(filter, { target: { value: 'ore' } })
    expect(within(dialog).getAllByRole('checkbox')).toHaveLength(1)
    fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ore_grade' }))
    fireEvent.change(filter, { target: { value: '' } })
    fireEvent.click(within(dialog).getByRole('checkbox', { name: 'mass_wet' }))
    fireEvent.keyDown(dialog, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const chips = screen.getAllByRole('button', { name: /^Remove / }).map((button) => button.getAttribute('aria-label'))
    expect(chips).toEqual(['Remove ore_grade', 'Remove mass_wet'])
    fireEvent.click(screen.getByRole('button', { name: 'Remove ore_grade' }))
    expect(screen.queryByRole('button', { name: 'Remove ore_grade' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Remove mass_wet' })).toBeInTheDocument()
  })

  it('keeps a chosen parameter the system holds not first, marked, and lets it be taken out', async () => {
    withParameters(manyParameters())
    renderAt('/', <ManyParameters initial={['ghost', 'ore_grade']} />)
    const trigger = await loaded('Parameters')
    const ghost = screen.getByRole('button', { name: 'Remove ghost' }).parentElement
    expect(ghost).toHaveTextContent('ghost')
    expect(ghost).toHaveTextContent('not in the model')
    fireEvent.click(trigger)
    const dialog = await screen.findByRole('dialog')
    const boxes = within(dialog).getAllByRole('checkbox')
    expect(boxes[0]).toHaveAccessibleName(/ghost/)
    expect(boxes[0]).toBeChecked()
    expect(within(dialog).getByRole('checkbox', { name: /ghost/ }).parentElement).toHaveTextContent('not in the model')
    fireEvent.click(boxes[0])
    fireEvent.keyDown(dialog, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.queryByRole('button', { name: 'Remove ghost' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Remove ore_grade' })).toBeInTheDocument()
  })

  it('offers nothing and says why for a source that was not read', () => {
    const unread = {
      ...report,
      sources: report.sources.map((source) => (source.alias === 'widget' ? { ...source, state: 'version_missing' as const, reason: 'the pinned version was not found' } : source)),
    }
    renderAt('/', <ParametersPicker report={unread} alias="widget" value={[]} onChange={vi.fn()} />)
    expect(screen.getByText('the pinned version was not found')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Parameters(: |$)/ })).toBeNull()
    expect(api.parameters).not.toHaveBeenCalled()
  })

  it('is reached, filtered and closed by keyboard', async () => {
    withParameters(manyParameters())
    renderAt('/', <ManyParameters initial={[]} />)
    const trigger = await loaded('Parameters')
    trigger.focus()
    expect(trigger).toHaveFocus()
    fireEvent.click(trigger)
    const dialog = await screen.findByRole('dialog')
    const filter = within(dialog).getByLabelText('Filter the parameters')
    filter.focus()
    expect(filter).toHaveFocus()
    fireEvent.keyDown(filter, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('names the one chosen parameter with its unit, and marks one the version holds not', async () => {
    const sample = parametersAnswer.value.parameters[0]
    withParameters({
      ...parametersAnswer.value,
      parameters: [{ ...sample, name: 'mass_wet_kg', unit: 'kg/m3' }, sample],
    })
    renderAt('/', <OneParameter initial={['mass_wet_kg']} />)
    const trigger = await screen.findByRole('button', { name: 'Stated per: mass_wet_kg (kg/m3)' })
    expect(trigger).toHaveTextContent('mass_wet_kg (kg/m3)')
    cleanup()
    renderAt('/', <OneParameter initial={['ghost']} />)
    const unknown = await screen.findByRole('button', { name: 'Stated per: ghost (not in the model)' })
    expect(unknown).toHaveTextContent('ghost (not in the model)')
    cleanup()
    renderAt('/', <OneParameter initial={[]} />)
    const none = await screen.findByRole('button', { name: "Stated per: The product's unit (cubic meter)" })
    expect(none).toHaveTextContent("The product's unit (cubic meter)")
  })
})
