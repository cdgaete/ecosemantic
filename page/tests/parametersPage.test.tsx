import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from 'react-router-dom'
import { api } from '@/api/client'
import { ParametersPage } from '@/editors/system/ParametersPage'
import { matchesParameter } from '@/editors/system/parameterSearch'
import type { SystemView } from '@/editors/system/SystemEditor'
import type { Answer, ParameterSpace, ProductSystem, ValidationReport } from '@/api/types'
import { formatAmount } from '@/lib/format'
import { renderAt } from './render'
import parameters from './fixtures/parameters.json'
import system from './fixtures/system.json'
import validation from './fixtures/validation.json'

const served = vi.hoisted(() => ({ value: null as unknown, validation: null as unknown }))

vi.mock('@/api/client', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/client')>()
  return { ...original, api: { ...original.api, parameters: vi.fn(async () => served.value), validation: vi.fn(async () => served.validation) } }
})

const doc = system.value as ProductSystem
const view: SystemView = { id: doc.id, system: doc, openRequests: 0, version: null, state: null }

async function cases(columns: string[]): Promise<HTMLElement> {
  renderAt('/', <ParametersPage view={view} />)
  const section = (await screen.findByText('Cases')).closest('section')!
  const table = await within(section).findByRole('table')
  await waitFor(() =>
    expect(within(table).getAllByRole('columnheader').map((c) => c.textContent)).toEqual([
      'Parameter',
      ...columns,
    ]),
  )
  return table
}

const queryAnswer: Answer<ParameterSpace> = {
  value: {
    parameters: [
      {
        name: 'heat_refine_per_kg_cathode',
        value: 12,
        formula: null,
        unit: 'MJ',
        description: 'Combustibles de refinería por kg de cátodo',
        uncertainty: null,
      },
      {
        name: 'smelt_recovery',
        value: 0.98,
        formula: null,
        unit: '',
        description: 'Recuperación global de cobre en fundición',
        uncertainty: null,
      },
      {
        name: 'elec_smelt_per_kg_anode',
        value: 0.4,
        formula: null,
        unit: 'kWh',
        description: 'Electricidad de fundición por kg de ánodo',
        uncertainty: null,
      },
      {
        name: 'ore_per_kg_conc',
        value: 2,
        formula: 'conc_grade / (ore_grade * recovery)',
        unit: 'kg',
        description: 'Mineral por kg de concentrado',
        uncertainty: null,
      },
      {
        name: 'slime_per_kg_cathode',
        value: 0.05,
        formula: 'anode_per_kg_cathode - 1',
        unit: 'kg',
        description: 'Lodo por kg de cátodo',
        uncertainty: null,
      },
    ],
    values: {
      heat_refine_per_kg_cathode: 12,
      smelt_recovery: 0.98,
      elec_smelt_per_kg_anode: 0.4,
      ore_per_kg_conc: 2,
      slime_per_kg_cathode: 0.05,
    },
    cases: [{ name: 'high', description: '', values: { smelt_recovery: 0.99, ore_per_kg_conc: 2.1 } }],
    matrix: {
      cases: ['high'],
      rows: [
        { parameter: 'smelt_recovery', values: [0.99] },
        { parameter: 'ore_per_kg_conc', values: [2.1] },
      ],
    },
  },
  hint: null,
  view_url: null,
}

async function sectionTable(title: string): Promise<HTMLElement> {
  const section = (await screen.findByText(title)).closest('section')!
  return within(section).findByRole('table')
}

function LocationProbe() {
  const location = useLocation()
  return <output data-testid="address">{location.search}</output>
}

describe('parameters page', () => {
  it('renders the matrix the server derived, one column per case', async () => {
    served.value = parameters
    const table = await cases(['heavy'])
    const rows = within(table).getAllByRole('row')
    expect(within(rows[1]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['frame_mass', '0.5'])
  })

  it('leaves a cell blank where a case leaves the base value', async () => {
    const answer: Answer<ParameterSpace> = {
      value: {
        parameters: [
          { name: 'mass', value: 1, formula: null, unit: 'kg', description: '', uncertainty: null },
          { name: 'rate', value: 0.1, formula: null, unit: '', description: '', uncertainty: null },
        ],
        values: { mass: 1, rate: 0.1 },
        cases: [
          { name: 'small', description: '', values: { mass: 0.5 } },
          { name: 'large', description: '', values: { mass: 2, rate: 0.2 } },
        ],
        matrix: {
          cases: ['small', 'large'],
          rows: [
            { parameter: 'mass', values: [0.5, 2] },
            { parameter: 'rate', values: [null, 0.2] },
          ],
        },
      },
      hint: null,
      view_url: null,
    }
    served.value = answer
    const table = await cases(['small', 'large'])
    const rows = within(table).getAllByRole('row')
    expect(within(rows[1]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['mass', '0.5', '2'])
    expect(within(rows[2]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['rate', '', '0.2'])
  })

  it('names each override by the flow and process it changes and marks a scenario behind the base', async () => {
    served.value = parameters
    const report = validation as Answer<ValidationReport>
    served.validation = {
      ...report,
      value: {
        ...report.value,
        is_valid: false,
        cases: [...report.value.cases.filter((c) => c.id !== 'scenarios_current'), { id: 'scenarios_current', passed: false, detail: 'lighter' }],
      },
    }
    renderAt('/', <ParametersPage view={view} />)
    const section = (await screen.findByText('Scenarios')).closest('section')!
    expect(within(section).getByText('electricity on widget assembly: × 0.5')).toBeInTheDocument()
    expect(await within(section).findByText('behind the base: rebase_scenario')).toBeInTheDocument()
  })

  it('names the supplier a scenario swaps in as the scenario records it', async () => {
    served.value = parameters
    served.validation = validation
    const widget = doc.processes.find((p) => p.code === 'widget')!
    const frame = widget.exchanges.find((e) => e.name === 'frame')!
    const swapped: ProductSystem = {
      ...doc,
      scenarios: [
        {
          name: 'light',
          description: '',
          base_hash: null,
          overrides: [
            {
              kind: 'exchange',
              exchange_id: frame.id,
              amount: null,
              multiplier: null,
              input: { kind: 'foreground', code: 'frame_light' },
              name: 'light frame',
            },
          ],
        },
      ],
    }
    renderAt('/', <ParametersPage view={{ ...view, system: swapped }} />)
    const section = (await screen.findByText('Scenarios')).closest('section')!
    expect(within(section).getByText('frame on widget assembly: input light frame')).toBeInTheDocument()
    expect(within(section).queryByText(/frame_light/)).toBeNull()
  })

  it('marks nothing while every scenario is current', async () => {
    served.value = parameters
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    const section = (await screen.findByText('Scenarios')).closest('section')!
    await waitFor(() => expect(within(section).getByText('electricity on widget assembly: × 0.5')).toBeInTheDocument())
    expect(within(section).queryByText('behind the base: rebase_scenario')).toBeNull()
  })

  it('holds a right-aligned value on one line rather than break a number in two', async () => {
    served.value = parameters
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    const section = (await screen.findByText('Input parameters')).closest('section')!
    const row = (await within(section).findByText('frame_mass')).closest('tr')!
    const cell = row.querySelector('td[data-label="Value"]')!
    expect(cell).toHaveClass('whitespace-nowrap', 'tabular-nums')
    expect(cell.className).not.toContain('break-words')
  })

  it('folds the description the panel cannot hold under the parameter, and keeps the value in its column', async () => {
    served.value = parameters
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    for (const title of ['Input parameters', 'Dependent parameters']) {
      const section = (await screen.findByText(title)).closest('section')!
      const table = await within(section).findByRole('table')
      expect(within(table).getByRole('columnheader', { name: 'Description' })).toHaveClass('hidden', '@lg:table-cell')
      expect(within(table).getByRole('columnheader', { name: 'Name' })).not.toHaveClass('hidden')
      expect(within(table).getByRole('columnheader', { name: 'Value' })).not.toHaveClass('hidden')
    }
    const input = (await screen.findByText('Input parameters')).closest('section')!
    const row = (await within(input).findByText('frame_mass')).closest('tr')!
    const folded = row.nextElementSibling
    expect(folded).toHaveClass('@lg:hidden')
    expect(folded?.textContent).toBe('none · frame per widget▸')
  })

  it('keeps a name on one line where the table unfolds', async () => {
    served.value = queryAnswer
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    const inputs = await sectionTable('Input parameters')
    const heat = within(inputs).getByText('heat_refine_per_kg_cathode').closest('tr')!
    expect(heat.querySelector('td[data-label="Name"] span')).toHaveClass('@lg:[&_wbr]:hidden')
    expect(within(inputs).getByRole('columnheader', { name: 'Uncertainty' })).toHaveClass(
      'whitespace-nowrap',
    )
    const dependents = await sectionTable('Dependent parameters')
    const ore = within(dependents).getByText('ore_per_kg_conc').closest('tr')!
    expect(ore.querySelector('td[data-label="Name"] span')).toHaveClass('@lg:[&_wbr]:hidden')
  })

  it('reads a literal parameter’s distribution beside its value', async () => {
    const answer: Answer<ParameterSpace> = {
      value: {
        parameters: [
          {
            name: 'transport_km',
            value: 175,
            formula: null,
            unit: 'km',
            description: '',
            uncertainty: { type: 'uniform', params: { minimum: 50, maximum: 300 } },
          },
          { name: 'mass', value: 1, formula: null, unit: 'kg', description: '', uncertainty: null },
        ],
        values: { transport_km: 175, mass: 1 },
        cases: [],
        matrix: { cases: [], rows: [] },
      },
      hint: null,
      view_url: null,
    }
    served.value = answer
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    const section = (await screen.findByText('Input parameters')).closest('section')!
    const spread = (await within(section).findByText('transport_km')).closest('tr')!
    expect(within(spread).getByText('uniform, 50 to 300 km')).toBeInTheDocument()
    expect(within(spread).getByText('175')).toBeInTheDocument()
    const plain = (await within(section).findByText('mass')).closest('tr')!
    expect(within(plain).getByText('none')).toBeInTheDocument()
  })

  it('shows each derived parameter with the value it evaluates to', async () => {
    const answer = parameters as Answer<ParameterSpace>
    const derived = answer.value.parameters.find((p) => p.formula !== null)!
    served.value = answer
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    const section = (await screen.findByText('Dependent parameters')).closest('section')!
    const row = (await within(section).findByText(derived.name)).closest('tr')!
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toContain(formatAmount(answer.value.values[derived.name]))
  })

  it('names the state it reads the parameters under and asks them with it', async () => {
    served.value = parameters
    served.validation = validation
    renderAt('/', <ParametersPage view={{ ...view, state: { kind: 'case', name: 'heavy' } }} />)
    expect(await screen.findByText('Under case heavy')).toBeInTheDocument()
    expect(vi.mocked(api.parameters).mock.calls.at(-1)?.[2]).toBe('heavy')
  })

  it('shows a loading state instead of empty notices while the parameter space is pending', () => {
    vi.mocked(api.parameters).mockImplementationOnce(() => new Promise(() => undefined))
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    expect(screen.getAllByText('Loading…')).toHaveLength(3)
    expect(screen.queryByText('No literal parameter.')).toBeNull()
    expect(screen.queryByText('No formula parameter.')).toBeNull()
    expect(screen.queryByText('No case.')).toBeNull()
  })

  it('counts every table when nothing is searched', async () => {
    served.value = queryAnswer
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    expect(await screen.findByText('3 inputs · 2 dependent · 2 in cases')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open all' })).toBeInTheDocument()
  })

  it('narrows the three tables to what matches a name, a formula or a description', async () => {
    served.value = queryAnswer
    served.validation = validation
    expect(matchesParameter('recuperacion', queryAnswer.value.parameters[1])).toBe(true)
    expect(matchesParameter('recuperacion', queryAnswer.value.parameters[0])).toBe(false)
    const baseline = renderAt('/', <ParametersPage view={view} />)
    await screen.findByText('3 inputs · 2 dependent · 2 in cases')
    const scenariosBefore = (await screen.findByText('Scenarios')).closest('section')!.textContent
    baseline.unmount()

    const found = renderAt('/?q=recuperacion', <ParametersPage view={view} />)
    const inputs = await sectionTable('Input parameters')
    expect(within(inputs).getByText('smelt_recovery')).toBeInTheDocument()
    expect(within(inputs).queryByText('heat_refine_per_kg_cathode')).toBeNull()
    expect(within(inputs).queryByText('elec_smelt_per_kg_anode')).toBeNull()
    const dependents = (await screen.findByText('Dependent parameters')).closest('section')!
    expect(within(dependents).getByText('No dependent parameter matches.')).toBeInTheDocument()
    const casesTable = await sectionTable('Cases')
    expect(within(casesTable).getByText('smelt_recovery')).toBeInTheDocument()
    expect(within(casesTable).queryByText('ore_per_kg_conc')).toBeNull()
    expect(
      screen.getByText('1 of 3 inputs · 0 of 2 dependent · 1 of 2 in cases'),
    ).toBeInTheDocument()
    expect((await screen.findByText('Scenarios')).closest('section')!.textContent).toBe(
      scenariosBefore,
    )
    found.unmount()

    const foundOre = renderAt('/?q=ore', <ParametersPage view={view} />)
    const dependentTable = await sectionTable('Dependent parameters')
    const dependentRow = within(dependentTable).getByText('ore_per_kg_conc').closest('tr')!
    expect(dependentRow.textContent).toContain('ore_grade')
    expect(within(dependentTable).queryByText('slime_per_kg_cathode')).toBeNull()
    const oreCases = await sectionTable('Cases')
    expect(within(oreCases).getByText('ore_per_kg_conc')).toBeInTheDocument()
    expect(within(oreCases).queryByText('smelt_recovery')).toBeNull()
    expect(
      screen.getByText('0 of 3 inputs · 1 of 2 dependent · 1 of 2 in cases'),
    ).toBeInTheDocument()
    foundOre.unmount()

    renderAt('/?q=kg_anode', <ParametersPage view={view} />)
    const anodeInputs = await sectionTable('Input parameters')
    expect(within(anodeInputs).getByText('elec_smelt_per_kg_anode')).toBeInTheDocument()
    expect(within(anodeInputs).queryByText('heat_refine_per_kg_cathode')).toBeNull()
    expect(within(anodeInputs).queryByText('smelt_recovery')).toBeNull()
  })

  it('says so where a table has no match', async () => {
    served.value = queryAnswer
    served.validation = validation
    const found = renderAt('/?q=ore', <ParametersPage view={view} />)
    const inputs = await sectionTable('Input parameters')
    expect(within(inputs).getByText('No input parameter matches.')).toBeInTheDocument()
    found.unmount()

    renderAt('/?q=elec', <ParametersPage view={view} />)
    const dependents = (await screen.findByText('Dependent parameters')).closest('section')!
    expect(await within(dependents).findByText('No dependent parameter matches.')).toBeInTheDocument()
    const casesTable = await sectionTable('Cases')
    expect(within(casesTable).getByText('No case row matches.')).toBeInTheDocument()
  })

  it('opens every row the search shows, and keeps the state of the rows it hides', async () => {
    served.value = queryAnswer
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    await screen.findByText('3 inputs · 2 dependent · 2 in cases')
    const inputs = await sectionTable('Input parameters')
    const heat = within(inputs).getByText('heat_refine_per_kg_cathode').closest('tr')!
    fireEvent.click(within(heat).getByRole('button', { name: 'Open the row' }))
    expect(within(heat).getByRole('button', { name: 'Close the row' })).toHaveAttribute(
      'aria-expanded',
      'true',
    )

    fireEvent.change(screen.getByRole('textbox', { name: 'Search the parameters' }), {
      target: { value: 'smelt' },
    })
    await waitFor(() =>
      expect(
        screen.getByText('2 of 3 inputs · 0 of 2 dependent · 1 of 2 in cases'),
      ).toBeInTheDocument(),
    )
    const shown = await sectionTable('Input parameters')
    const smelt = within(shown).getByText('smelt_recovery').closest('tr')!
    const elec = within(shown).getByText('elec_smelt_per_kg_anode').closest('tr')!
    expect(within(smelt).getByRole('button', { name: 'Open the row' })).toBeInTheDocument()
    expect(within(elec).getByRole('button', { name: 'Open the row' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Open all' }))
    expect(await screen.findByRole('button', { name: 'Close all' })).toBeInTheDocument()
    expect(within(smelt).getByRole('button', { name: 'Close the row' })).toBeInTheDocument()
    expect(within(elec).getByRole('button', { name: 'Close the row' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Close all' }))
    expect(await screen.findByRole('button', { name: 'Open all' })).toBeInTheDocument()
    expect(within(smelt).getByRole('button', { name: 'Open the row' })).toBeInTheDocument()
    expect(within(elec).getByRole('button', { name: 'Open the row' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Open all' }))
    expect(await screen.findByRole('button', { name: 'Close all' })).toBeInTheDocument()

    fireEvent.change(screen.getByRole('textbox', { name: 'Search the parameters' }), {
      target: { value: '' },
    })
    await waitFor(() =>
      expect(screen.getByText('3 inputs · 2 dependent · 2 in cases')).toBeInTheDocument(),
    )
    const cleared = await sectionTable('Input parameters')
    const heatAgain = within(cleared).getByText('heat_refine_per_kg_cathode').closest('tr')!
    expect(within(heatAgain).getByRole('button', { name: 'Close the row' })).toHaveAttribute(
      'aria-expanded',
      'true',
    )
    expect(screen.getByRole('button', { name: 'Open all' })).toBeInTheDocument()
  })

  it('copies a formula whole', async () => {
    const writeText = vi.fn()
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    served.value = queryAnswer
    served.validation = validation
    renderAt('/', <ParametersPage view={view} />)
    const dependents = await sectionTable('Dependent parameters')
    const row = within(dependents).getByText('ore_per_kg_conc').closest('tr')!
    fireEvent.click(within(row).getByRole('button', { name: 'Copy the formula' }))
    expect(writeText).toHaveBeenCalledWith('conc_grade / (ore_grade * recovery)')
  })

  it('writes the query to the address', async () => {
    served.value = queryAnswer
    served.validation = validation
    renderAt(
      '/',
      <>
        <ParametersPage view={view} />
        <LocationProbe />
      </>,
    )
    await screen.findByText('3 inputs · 2 dependent · 2 in cases')
    fireEvent.change(screen.getByRole('textbox', { name: 'Search the parameters' }), {
      target: { value: 'recuperacion' },
    })
    await waitFor(() =>
      expect(screen.getByTestId('address').textContent).toBe('?q=recuperacion'),
    )
    expect(screen.getByRole('textbox', { name: 'Search the parameters' })).toHaveValue(
      'recuperacion',
    )
  })
})
