import { useState } from 'react'
import type { Action, Fixture, Scenario, Snapshot } from './api'

type ExampleEvent = Snapshot['timeline'][number]
type ExampleState = {
  status: string
  fixture: Fixture
  timeline: ExampleEvent[]
  reminder: boolean
  duplicates: number
}

const initial: ExampleState = {
  status: 'idle',
  fixture: 'missed-call',
  timeline: [],
  reminder: false,
  duplicates: 0,
}
const event = (kind: string, at: number): ExampleEvent => ({ kind, at, details: {} })
const terminal = new Set(['replied', 'booked', 'opted-out', 'staff-review'])

// Local, explicitly labeled simulation. No fetch, provider, timer or persistence.
export function useExample() {
  const [state, setState] = useState<ExampleState>(initial)
  const run = (fixture: Fixture, scenario: Scenario) => {
    const base = [event('accepted', 0)]
    if (scenario === 'no-consent') {
      setState({
        ...initial,
        fixture,
        status: 'staff-review',
        timeline: [...base, event('staff-review', 1)],
      })
    } else if (scenario === 'crm-transient') {
      setState({
        ...initial,
        fixture,
        status: 'retry',
        timeline: [...base, event('eligible', 1), event('retry-scheduled', 2)],
      })
    } else {
      const unknown = scenario === 'send-unknown'
      setState({
        ...initial,
        fixture,
        status: unknown ? 'unknown' : 'contacted',
        reminder: !unknown,
        timeline: [
          ...base,
          event('eligible', 1),
          event('crm-upsert', 2),
          event(unknown ? 'unknown' : 'sent', 3),
        ],
      })
    }
  }
  const recover = () =>
    setState((current) => {
      if (current.status !== 'retry' && current.status !== 'unknown') return current
      const additions = current.status === 'retry' ? ['crm-upsert', 'sent'] : ['reconciled', 'sent']
      return {
        ...current,
        status: 'contacted',
        reminder: true,
        timeline: [
          ...current.timeline,
          ...additions.map((kind, index) => event(kind, current.timeline.length + index)),
        ],
      }
    })
  const act = (action: Action) =>
    setState((current) => {
      if (current.status === 'idle') return current
      if (action === 'duplicate')
        return {
          ...current,
          duplicates: current.duplicates + 1,
          timeline: [...current.timeline, event('duplicate', current.timeline.length)],
        }
      if (terminal.has(current.status)) return current
      return {
        ...current,
        status: {
          reply: 'replied',
          book: 'booked',
          'opt-out': 'opted-out',
          takeover: 'staff-review',
        }[action],
        reminder: false,
        timeline: [...current.timeline, event(action, current.timeline.length)],
      }
    })
  return {
    ...state,
    started: state.status !== 'idle',
    terminal: terminal.has(state.status),
    run,
    recover,
    act,
    reset: () => setState(initial),
  }
}
