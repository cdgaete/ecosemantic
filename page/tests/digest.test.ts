import { digestOf, digestPhrases, holds } from '@/activity/digest'
import type { LogEntry } from '@/api/types'
import agentLog from './fixtures/agent_log.json'

const entries = agentLog.value as LogEntry[]

describe('digest', () => {
  it('counts the changes of an interval by operation and entity', () => {
    // #2 adds a process and its production exchange, #3 sets the reference, #4 adds an exchange, #5 edits an amount
    expect(digestOf(entries.filter((entry) => entry.seq > 1))).toEqual({
      processes: 1,
      exchanges: 2,
      parameters: 0,
      cases: 0,
      scenarios: 0,
      edits: 2,
      deletions: 0,
    })
  })

  it('counts added parameters, cases and scenarios alongside processes and exchanges', () => {
    const sample: LogEntry = {
      ...entries[0],
      seq: 99,
      changes: [
        { op: 'add', entity: 'parameter', id: 'grade', field: null, before: null, after: null },
        { op: 'add', entity: 'case', id: 'low_grade', field: null, before: null, after: null },
        { op: 'add', entity: 'scenario', id: 'solar', field: null, before: null, after: null },
        { op: 'update', entity: 'parameter', id: 'grade', field: 'description', before: '', after: 'Cu %' },
        { op: 'delete', entity: 'case', id: 'low_grade', field: null, before: { name: 'low_grade' }, after: null },
      ],
    }
    expect(digestOf([sample])).toEqual({
      processes: 0,
      exchanges: 0,
      parameters: 1,
      cases: 1,
      scenarios: 1,
      edits: 1,
      deletions: 1,
    })
    expect(holds(sample, 'cases')).toBe(true)
    expect(holds(sample, 'parameters')).toBe(true)
    expect(holds(sample, 'scenarios')).toBe(true)
  })

  it('names the entries a count counted', () => {
    expect(entries.filter((entry) => holds(entry, 'exchanges')).map((entry) => entry.seq)).toEqual([2, 4])
    expect(entries.filter((entry) => holds(entry, 'edits')).map((entry) => entry.seq)).toEqual([3, 5])
  })

  it('phrases every count of a digest in the order of its kinds, a zero and a one included', () => {
    expect(digestPhrases({ processes: 2, exchanges: 0, parameters: 1, cases: 2, scenarios: 0, edits: 1, deletions: 3 })).toEqual([
      { key: 'processes', text: '2 processes added' },
      { key: 'exchanges', text: '0 exchanges added' },
      { key: 'parameters', text: '1 parameter added' },
      { key: 'cases', text: '2 cases added' },
      { key: 'scenarios', text: '0 scenarios added' },
      { key: 'edits', text: '1 edit' },
      { key: 'deletions', text: '3 deletions' },
    ])
  })
})
