import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  ApiError,
  isTerminal,
  type Action,
  type Fixture,
  type Scenario,
  type Session,
  type Snapshot,
} from './api'

export function useDemo() {
  const [session, setSession] = useState<Session | null>(null)
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [updatedAt, setUpdatedAt] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [expired, setExpired] = useState(false)
  const [submittedFixture, setSubmittedFixture] = useState<Fixture | null>(null)
  const controller = useRef<AbortController | null>(null)
  const latest = useRef(snapshot)
  const generation = useRef(0)
  const readSequence = useRef(0)
  const acting = useRef(false)
  latest.current = snapshot

  const report = (error: unknown) => {
    setError(error instanceof Error ? error.message : 'Something interrupted this request.')
    if (error instanceof ApiError && error.status === 401) setExpired(true)
  }

  const refresh = useCallback(async (current: Session, signal: AbortSignal) => {
    const sequence = ++readSequence.current
    const next = await api.status(current.session_token, signal)
    if (!signal.aborted && sequence === readSequence.current) {
      setSnapshot(next)
      setUpdatedAt(Date.now())
      setError('')
    }
  }, [])

  useEffect(() => {
    if (!session) return
    const polling = new AbortController()
    let stopped = false
    // Bounded checks including the 45-second reminder, measured from acceptance. Refreshing or
    // acting does not restart this budget, and hidden pages never fetch.
    let reading = false
    const timers = [1000, 3000, 6000, 12000, 30000, 48000, 65000].map((delay) =>
      setTimeout(async () => {
        if (
          stopped ||
          reading ||
          acting.current ||
          document.visibilityState !== 'visible' ||
          !latest.current ||
          isTerminal(latest.current)
        )
          return
        try {
          reading = true
          await refresh(session, polling.signal)
        } catch (error) {
          if (!polling.signal.aborted) report(error)
        } finally {
          reading = false
        }
      }, delay),
    )
    const stop = () => {
      stopped = true
      timers.forEach(clearTimeout)
      polling.abort()
    }
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') stop()
    }
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('pagehide', stop)
    const expiry = setTimeout(
      () => {
        stop()
        setExpired(true)
        setNotice('This session has expired. Start a new lead to try again.')
      },
      Math.max(0, session.expires_at * 1000 - Date.now()),
    )
    return () => {
      stop()
      clearTimeout(expiry)
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('pagehide', stop)
    }
  }, [session, refresh])

  useEffect(() => () => controller.current?.abort(), [])

  const start = async (fixture: Fixture, scenario: Scenario) => {
    controller.current?.abort()
    const active = new AbortController()
    controller.current = active
    readSequence.current++
    const version = ++generation.current
    setSession(null)
    setSnapshot(null)
    setUpdatedAt(null)
    setSubmittedFixture(fixture)
    setExpired(false)
    setError('')
    setBusy(true)
    setNotice('Waking up the live demo. The first request can take a little longer…')
    try {
      const next = await api.create(fixture, scenario, crypto.randomUUID(), active.signal)
      if (next.duplicate || !next.session_token)
        throw new ApiError('That event already exists. Start a new lead for a private session.')
      if (active.signal.aborted || generation.current !== version) return
      // Keep the capability even if the first status read fails; manual refresh
      // can recover an accepted event without creating another one.
      setSession(next)
      setSubmittedFixture(fixture)
      await refresh(next, active.signal)
      if (!active.signal.aborted)
        setNotice('Lead saved. This view shows the actual workflow progress.')
    } catch (error) {
      if (!active.signal.aborted) {
        report(error)
        setNotice('')
      }
    } finally {
      if (!active.signal.aborted) setBusy(false)
    }
  }

  const act = async (action?: Action) => {
    if (!session || busy || expired) return
    const active = new AbortController()
    controller.current?.abort()
    controller.current = active
    acting.current = true
    readSequence.current++
    setBusy(true)
    setError('')
    try {
      if (action) await api.action(session.session_token, action, active.signal)
      await refresh(session, active.signal)
      if (!active.signal.aborted)
        setNotice(
          action === 'duplicate'
            ? 'Same receipt. No extra lead or message created.'
            : 'Session updated.',
        )
    } catch (error) {
      if (!active.signal.aborted) report(error)
    } finally {
      acting.current = false
      if (!active.signal.aborted) setBusy(false)
    }
  }

  const reset = () => {
    controller.current?.abort()
    generation.current++
    readSequence.current++
    setSession(null)
    setSubmittedFixture(null)
    setSnapshot(null)
    setUpdatedAt(null)
    setBusy(false)
    setError('')
    setNotice('')
    setExpired(false)
  }
  return {
    session,
    snapshot,
    updatedAt,
    submittedFixture,
    busy,
    error,
    notice,
    expired,
    start,
    act,
    reset,
  }
}
