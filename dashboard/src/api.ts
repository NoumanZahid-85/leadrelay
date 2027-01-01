export type Fixture = 'web-lead' | 'missed-call'
export type Scenario = 'happy' | 'no-consent' | 'crm-transient' | 'send-unknown'
export type Action = 'duplicate' | 'reply' | 'book' | 'opt-out' | 'takeover'
export type Session = { receipt_id: string; session_token: string; expires_at: number }
export type Snapshot = {
  receipt_id: string
  alias: string
  synthetic: true
  status: string
  crm_reference: string | null
  counts: { receipts: number; pending: number; failed: number; booked: number; suppressed: number }
  jobs: { job_id: string; action: string; status: string; due_at: number; attempts: number }[]
  timeline: { kind: string; at: number; details: Record<string, unknown> }[]
}

const configured = import.meta.env.NEXT_PUBLIC_API_URL?.trim()
export const apiUrl = configured || (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')

export class ApiError extends Error {
  constructor(
    message: string,
    public status = 0,
  ) {
    super(message)
  }
}

async function request<T>(
  path: string,
  signal: AbortSignal,
  body?: unknown,
  token?: string,
): Promise<T> {
  if (!apiUrl)
    throw new ApiError(
      'The live demo isn’t connected yet. You can still explore the example below.',
    )
  const headers: Record<string, string> = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`
  let response: Response
  try {
    response = await fetch(`${apiUrl.replace(/\/$/, '')}${path}`, {
      method: body ? 'POST' : 'GET',
      headers,
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.any([signal, AbortSignal.timeout(25000)]),
      credentials: 'omit',
      cache: 'no-store',
    })
  } catch (error) {
    if (signal.aborted) throw error
    throw new ApiError(
      'We couldn’t reach the demo. Your request may have arrived; check the connection before starting another lead.',
    )
  }
  if (!response.ok) {
    const messages: Record<number, string> = {
      401: 'This private demo session has expired. Start a new lead to continue.',
      409: 'This action can’t be applied to the current lead.',
      429: 'The demo has reached its usage limit. Please try again later.',
      503: 'The demo is temporarily unavailable. Please try again in a moment.',
    }
    throw new ApiError(
      messages[response.status] || 'Something interrupted this request. Please try again.',
      response.status,
    )
  }
  return response.json() as Promise<T>
}

export const api = {
  create: (fixture: Fixture, scenario: Scenario, eventId: string, signal: AbortSignal) =>
    request<Session & { duplicate: boolean }>('/demo/events', signal, {
      fixture_id: fixture,
      scenario,
      event_id: eventId,
    }),
  status: (token: string, signal: AbortSignal) =>
    request<Snapshot>('/demo/status', signal, undefined, token),
  action: (token: string, action: Action, signal: AbortSignal) =>
    request<{ status?: string }>('/demo/actions', signal, { action }, token),
}

export const isTerminal = (snapshot: Snapshot) =>
  ['booked', 'replied', 'opted-out', 'staff-review'].includes(snapshot.status) ||
  snapshot.counts.pending === 0
