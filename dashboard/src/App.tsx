import './styles.css'
import { useRef, useState, type CSSProperties, type MouseEvent } from 'react'
import {
  Activity,
  CalendarCheck,
  Check,
  CheckCheck,
  ChevronDown,
  Copy,
  GitBranch,
  Inbox,
  LoaderCircle,
  MessageCircle,
  PhoneMissed,
  RotateCcw,
  Settings2,
  ShieldCheck,
  Workflow,
  X,
} from 'lucide-react'
import { type Action, type Fixture, type Scenario } from './api'
import { content, eventLabels, scenarios } from './content'
import { useDemo } from './useDemo'
import { useExample } from './useExample'
import { SurfaceDialog } from './components/SurfaceDialog'
import { DeviceShell } from './components/DeviceShell'
import { useMotion } from './useMotion'

export type Demo = ReturnType<typeof useDemo>
type Mode = 'example' | 'live'
type Step = 'capture' | 'follow-up' | 'stop'

const statusLabels: Record<string, string> = {
  idle: 'Ready when you are',
  accepted: 'Saved. Waiting for automation.',
  eligible: 'Ready for delivery',
  contacted: 'Follow-up sent',
  retry: 'Contact sync paused',
  unknown: 'Delivery unconfirmed. Check before resending.',
  replied: 'Customer replied. Arrange a time.',
  booked: 'Booking confirmed',
  'opted-out': 'Follow-up stopped',
  'staff-review': 'Needs a person. Review before contacting.',
}
const stepInfo: Record<Step, { title: string; detail: string }> = {
  capture: {
    title: 'Save the enquiry.',
    detail: 'Save each enquiry once, even if the event arrives twice.',
  },
  'follow-up': {
    title: 'Send the follow-up.',
    detail: 'Check permission, save the contact, then send the follow-up.',
  },
  stop: {
    title: 'Cancel pending reminders.',
    detail: 'A reply, booking, or opt-out cancels pending follow-ups.',
  },
}

export default function App() {
  const live = useDemo()
  const example = useExample()
  const [mode, setMode] = useState<Mode>('example')
  const [fixture, setFixture] = useState<Fixture>('missed-call')
  const [scenario, setScenario] = useState<Scenario>('happy')
  const [consent, setConsent] = useState(true)
  const [dialog, setDialog] = useState<'activity' | 'guide' | null>(null)
  const [inspectedStep, setInspectedStep] = useState<Step | null>(null)
  const [copied, setCopied] = useState(false)
  const scene = useRef<HTMLDivElement>(null)
  const experience = useRef<HTMLDivElement>(null)
  const isExample = mode === 'example'
  const status = isExample
    ? example.status
    : (live.snapshot?.status ?? (live.session ? 'accepted' : 'idle'))
  const started = isExample ? example.started : Boolean(live.session)
  const busy = !isExample && live.busy
  const timeline = isExample ? example.timeline : (live.snapshot?.timeline ?? [])
  const sent = timeline.some((entry) => entry.kind === 'sent')
  const stopped = ['replied', 'booked', 'opted-out', 'staff-review'].includes(status)
  const actualFixture = isExample
    ? example.started
      ? example.fixture
      : fixture
    : (live.submittedFixture ?? fixture)
  const reminder = isExample
    ? example.reminder
    : Boolean(
        live.snapshot?.jobs.some((job) => job.action === 'reminder' && job.status === 'pending'),
      )
  const counts = isExample
    ? {
        receipts: Number(started),
        pending: Number(example.reminder || example.status === 'retry'),
        failed: Number(['retry', 'unknown'].includes(status)),
        booked: Number(status === 'booked'),
        suppressed: Number(stopped),
      }
    : (live.snapshot?.counts ?? null)
  const lastChecked =
    live.updatedAt === null
      ? null
      : new Date(live.updatedAt).toLocaleTimeString([], {
          hour: '2-digit',
          minute: '2-digit',
          hour12: false,
        })
  const backendState = live.error
    ? `Backend unavailable${lastChecked ? `. Last checked ${lastChecked}` : ''}`
    : lastChecked
      ? `Last checked ${lastChecked}`
      : 'Backend not checked'

  const open = (value: 'activity' | 'guide', event: MouseEvent<HTMLButtonElement>) => {
    event.currentTarget.focus()
    setDialog(value)
  }
  const switchMode = (value: Mode) => {
    if (mode === value || busy) return
    live.reset()
    example.reset()
    setInspectedStep(null)
    setMode(value)
  }
  const run = () => {
    setInspectedStep(null)
    if (isExample) example.run(fixture, consent ? scenario : 'no-consent')
    else void live.start(fixture, consent ? scenario : 'no-consent')
    if (window.matchMedia('(max-width: 640px)').matches)
      scene.current?.scrollIntoView({
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
          ? 'instant'
          : 'smooth',
        block: 'start',
      })
  }
  const reset = () => {
    example.reset()
    live.reset()
    setInspectedStep(null)
  }
  const act = (action: Action) => {
    if (isExample) example.act(action)
    else void live.act(action)
  }
  const tilt = (event: React.PointerEvent<HTMLDivElement>) => {
    if (
      event.pointerType !== 'mouse' ||
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    )
      return
    const bounds = event.currentTarget.getBoundingClientRect()
    event.currentTarget.style.setProperty(
      '--tilt-x',
      `${((event.clientY - bounds.top - bounds.height / 2) / bounds.height) * -5}deg`,
    )
    event.currentTarget.style.setProperty(
      '--tilt-y',
      `${((event.clientX - bounds.left - bounds.width / 2) / bounds.width) * 7}deg`,
    )
  }
  const pendingReminder = isExample
    ? undefined
    : live.snapshot?.jobs.find((job) => job.action === 'reminder' && job.status === 'pending')
  const ownerStatus =
    status === 'contacted' && pendingReminder
      ? 'Follow-up sent. Reminder due ' +
        new Date(pendingReminder.due_at * 1000).toLocaleTimeString()
      : (statusLabels[status] ?? status)
  const announce =
    !isExample && live.expired
      ? 'Session expired. Simulate a new enquiry.'
      : busy
        ? 'Connecting to the live demo…'
        : !isExample && live.error
          ? backendState
          : status === 'idle'
            ? 'Choose a source, then simulate an enquiry.'
            : ownerStatus
  useMotion(experience, status, dialog !== null)
  const actions = [
    { label: 'Reply', action: 'reply', icon: MessageCircle },
    { label: 'Book', action: 'book', icon: CalendarCheck },
    { label: 'Opt out', action: 'opt-out', icon: ShieldCheck },
  ] as const

  return (
    <div className="experience-shell" id="overview" ref={experience}>
      <a href="#playground" className="skip-link">
        Skip to demo
      </a>
      <header className="site-header">
        <a className="wordmark" href="#overview" aria-label="LeadRelay home">
          <span className="brand-symbol">
            <Workflow size={23} />
          </span>
          LeadRelay<span className="wordmark-dot">.</span>
        </a>
        <nav aria-label="Main navigation">
          <a href="#playground" className="header-active">
            Try a missed call
          </a>
          <button onClick={(event) => open('guide', event)}>How it works</button>
        </nav>
        <button
          className="activity-button"
          onClick={(event) => open('activity', event)}
          aria-label="View activity"
        >
          <Activity size={18} />
          <span>Activity</span>
        </button>
      </header>

      <main id="playground">
        <section className="intro" aria-labelledby="experience-title">
          <div>
            <h1 id="experience-title">
              {content.headline}
              <br className="mobile-break" />
              <span> {content.headlineAccent}</span>
            </h1>
            <p>{content.description}</p>
          </div>
          <div className="mode-control">
            <div className="mode-switch" role="group" aria-label="Demo mode">
              <button
                aria-pressed={isExample}
                disabled={busy}
                onClick={() => switchMode('example')}
              >
                Example
              </button>
              <button aria-pressed={!isExample} disabled={busy} onClick={() => switchMode('live')}>
                Backend demo
              </button>
            </div>
            <span className="mode-caption">
              {isExample ? 'Example. No real messages are sent.' : backendState}
            </span>
          </div>
        </section>

        <section className="playground" aria-label="Interactive lead demo">
          <div className="controls">
            <div className="control-heading">
              <h2>Start with</h2>
            </div>
            <div className="source-options" role="group" aria-label="Lead source">
              {(
                [
                  { value: 'missed-call', label: 'Missed call', icon: PhoneMissed },
                  { value: 'web-lead', label: 'Website enquiry', icon: Inbox },
                ] as const
              ).map(({ value, label, icon: Icon }) => (
                <button
                  className={`source-card ${fixture === value ? 'selected' : ''}`}
                  key={value}
                  aria-pressed={fixture === value}
                  onClick={() => setFixture(value)}
                  disabled={busy}
                >
                  <span className="source-icon">
                    <Icon size={21} />
                  </span>
                  <strong>{label}</strong>
                  <span className="source-selection">
                    {fixture === value ? <Check size={13} /> : null}
                  </span>
                </button>
              ))}
            </div>
            <details className="options">
              <summary>
                <Settings2 size={17} />
                <span>Options</span>
                <ChevronDown size={15} />
              </summary>
              <div className="options-body">
                <label htmlFor="scenario">Scenario</label>
                <select
                  id="scenario"
                  value={scenario}
                  onChange={(event) => setScenario(event.target.value as Scenario)}
                >
                  {scenarios.map((item) => (
                    <option value={item.value} key={item.value}>
                      {item.label}
                    </option>
                  ))}
                </select>
                <div className="permission-row">
                  <label htmlFor="permission">Allow follow-up</label>
                  <button
                    id="permission"
                    role="switch"
                    aria-label="Allow follow-up"
                    aria-checked={consent}
                    onClick={() => setConsent(!consent)}
                    className={`switch ${consent ? 'on' : ''}`}
                  >
                    <span />
                  </button>
                </div>
                {started && (
                  <button
                    className="secondary-button"
                    disabled={busy || live.expired}
                    onClick={() => act('duplicate')}
                  >
                    <Copy size={15} />
                    Replay event
                  </button>
                )}
              </div>
            </details>
            <div className="run-row">
              <button className="run-button" onClick={run} disabled={busy}>
                {busy && <LoaderCircle className="spin" size={18} />}
                <span>
                  {busy
                    ? 'Saving...'
                    : fixture === 'missed-call'
                      ? 'Simulate call'
                      : 'Simulate enquiry'}
                </span>
              </button>
              <button
                className="icon-button reset-button"
                onClick={reset}
                disabled={busy || !started}
                aria-label="Reset demo"
              >
                <RotateCcw size={19} />
              </button>
            </div>
            <div className="control-footer">
              <ShieldCheck size={14} />
              Fictional enquiries only
            </div>
          </div>

          <div
            className={`scene ${started ? 'scene-started' : ''} ${stopped ? 'scene-stopped' : ''}`}
            ref={scene}
            onPointerMove={tilt}
            onPointerLeave={() => {
              scene.current?.style.setProperty('--tilt-x', '0deg')
              scene.current?.style.setProperty('--tilt-y', '0deg')
            }}
            style={{ '--tilt-x': '0deg', '--tilt-y': '0deg' } as CSSProperties}
          >
            <div className="scene-grid" aria-hidden="true" />
            <div className="scene-topline">
              <span className="scene-label">{isExample ? 'Example enquiry' : backendState}</span>
            </div>
            <div className="object-stack">
              <div className="device-shadow" />
              <div className="floating-card lead-card">
                <span className="floating-icon">
                  {actualFixture === 'missed-call' ? (
                    <PhoneMissed size={18} />
                  ) : (
                    <Inbox size={18} />
                  )}
                </span>
                <div>
                  <strong>{actualFixture === 'missed-call' ? 'Missed call' : 'Web enquiry'}</strong>
                  <span>{started ? 'Enquiry saved' : 'Example enquiry'}</span>
                </div>
                <span className={`mini-status ${started ? 'complete' : ''}`}>
                  {started ? <Check size={13} /> : '01'}
                </span>
              </div>
              <DeviceShell active={started} stopped={stopped}>
                <div className="phone-face">
                  <div className="phone-status">
                    <span>9:41</span>
                    <span className="camera-island" />
                    <span className="device-bars" aria-hidden="true">
                      <i />
                      <i />
                      <i />
                      <i />
                    </span>
                  </div>
                  <div className="phone-app-header">
                    <span className="business-avatar">OF</span>
                    <div>
                      <strong>{content.business}</strong>
                      <span>Home services</span>
                    </div>
                    <ShieldCheck size={16} />
                  </div>
                  <div className="phone-body" data-status={status}>
                    {!started || (!sent && !stopped) ? (
                      <div className="call-state">
                        <span className={`call-orb ${busy ? 'working' : ''}`}>
                          {busy ? (
                            <LoaderCircle size={34} className="spin" />
                          ) : status === 'unknown' || status === 'retry' ? (
                            <GitBranch size={34} />
                          ) : actualFixture === 'missed-call' ? (
                            <PhoneMissed size={34} />
                          ) : (
                            <Inbox size={34} />
                          )}
                        </span>
                        <strong>
                          {!started
                            ? 'Demo homeowner'
                            : status === 'retry'
                              ? 'Sync paused'
                              : status === 'unknown'
                                ? 'Delivery unknown'
                                : 'Lead saved'}
                        </strong>
                        <p>
                          {!started
                            ? actualFixture === 'missed-call'
                              ? 'Missed call'
                              : 'Website enquiry'
                            : status === 'accepted'
                              ? 'Waiting for automation'
                              : status === 'retry'
                                ? 'Ready for a safe retry'
                                : status === 'unknown'
                                  ? 'Check before resending'
                                  : 'Waiting for the next step'}
                        </p>
                      </div>
                    ) : (
                      <div className="conversation">
                        <span className="conversation-date">
                          {isExample ? 'EXAMPLE CONVERSATION' : 'DEMO SESSION'}
                        </span>
                        {sent && (
                          <div className="message-bubble">
                            <span>
                              {isExample
                                ? actualFixture === 'missed-call'
                                  ? 'Sorry we missed your call. What service do you need, and which postcode?'
                                  : 'Thanks for your enquiry. What service do you need, and which postcode?'
                                : 'Follow-up send confirmed.'}
                            </span>
                            <span className="bubble-meta">
                              {isExample ? 'Example message' : 'Mock provider'}
                              <CheckCheck size={13} />
                            </span>
                          </div>
                        )}
                        {status === 'replied' && (
                          <div className="customer-bubble">
                            {isExample
                              ? 'The kitchen tap is leaking. Call this afternoon?'
                              : 'Customer replied.'}
                          </div>
                        )}
                        {status === 'booked' && (
                          <div className="outcome-card">
                            <CalendarCheck size={29} />
                            <strong>You’re booked.</strong>
                            <span>Demo booking confirmed</span>
                          </div>
                        )}
                        {status === 'opted-out' && (
                          <div className="outcome-card">
                            <ShieldCheck size={29} />
                            <strong>Preference saved.</strong>
                            <span>No further follow-ups</span>
                          </div>
                        )}
                        {status === 'staff-review' && (
                          <div className="outcome-card">
                            <ShieldCheck size={29} />
                            <strong>A person takes over.</strong>
                            <span>Automatic outreach paused</span>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                  <div className="phone-bottom-note">
                    <span className="status-dot" />
                    {stopped
                      ? 'Follow-up stopped'
                      : sent
                        ? 'Demo follow-up confirmed'
                        : 'Awaiting test enquiry'}
                  </div>
                  <div className="phone-home" />
                </div>
              </DeviceShell>
              <div className={`floating-card reminder-card ${stopped ? 'cancelled' : ''}`}>
                <span className="reminder-symbol">
                  {stopped ? <ShieldCheck size={19} /> : <MessageCircle size={19} />}
                </span>
                <div>
                  <strong>
                    {stopped
                      ? 'Follow-up stopped'
                      : reminder
                        ? 'Reminder queued'
                        : 'Follow-up reminder'}
                  </strong>
                  <span>
                    {stopped
                      ? 'Pending messages cancelled'
                      : reminder
                        ? 'Waiting for a reply'
                        : 'Stops after a reply or booking'}
                  </span>
                </div>
                {stopped && <Check size={15} />}
              </div>
            </div>
            {isExample && ['retry', 'unknown'].includes(status) && (
              <div className="recovery-control">
                <span>{status === 'retry' ? 'Contact sync paused' : 'Delivery needs a check'}</span>
                <button onClick={example.recover}>
                  {status === 'retry' ? 'Retry sync' : 'Check delivery'}
                </button>
              </div>
            )}
            {inspectedStep && (
              <div className="step-inspector" role="status">
                <div>
                  <strong>{stepInfo[inspectedStep].title}</strong>
                  <p>{stepInfo[inspectedStep].detail}</p>
                </div>
                <button
                  className="icon-button"
                  aria-label="Close step detail"
                  onClick={() => setInspectedStep(null)}
                >
                  <X size={17} />
                </button>
              </div>
            )}
            <div className="stage-rail" role="group" aria-label="Explore the workflow">
              {(
                [
                  { key: 'capture', label: 'Capture', complete: started },
                  { key: 'follow-up', label: 'Follow up', complete: sent },
                  { key: 'stop', label: 'Stop', complete: stopped },
                ] as const
              ).map(({ key, label, complete }, index) => (
                <button
                  key={key}
                  aria-pressed={inspectedStep === key}
                  className={complete ? 'complete' : ''}
                  onClick={() => setInspectedStep(inspectedStep === key ? null : key)}
                >
                  <span>{complete ? <Check size={12} /> : `0${index + 1}`}</span>
                  {label}
                </button>
              ))}
            </div>
          </div>
          <div className="interaction-bar">
            <div className="session-state" role="status" aria-live="polite">
              <span
                className={`status-dot ${started && (isExample || (!live.error && Boolean(live.snapshot))) ? 'active' : ''}`}
              />
              {announce}
            </div>
            <div className="response-actions" role="group" aria-label="Customer response">
              {actions.map(({ label, action, icon: Icon }) => (
                <button
                  key={action}
                  className="response-button"
                  disabled={!started || busy || stopped || (!isExample && live.expired)}
                  onClick={() => act(action)}
                >
                  <Icon size={17} />
                  {label}
                </button>
              ))}
            </div>
            {!isExample && started && (
              <button
                className="icon-button"
                aria-label="Refresh live status"
                disabled={busy || live.expired}
                onClick={() => void live.act()}
              >
                <RotateCcw size={17} />
              </button>
            )}
          </div>
          {!isExample && live.error && (
            <div className="request-error" role="alert">
              {live.error}
            </div>
          )}
        </section>
        <footer className="experience-footer">
          <span>{isExample ? 'Fictional enquiries. No real messages.' : backendState}</span>
          <span>Built by Nouman Zahid</span>
        </footer>
      </main>

      <SurfaceDialog open={dialog === 'guide'} title="How it works" onClose={() => setDialog(null)}>
        <div className="guide-steps">
          {[
            { title: 'Choose a source.', detail: 'Missed call or website enquiry.' },
            {
              title: 'Simulate a missed call.',
              detail: 'See the enquiry saved and the follow-up sent.',
            },
            { title: 'Click Reply.', detail: 'The pending reminder is cancelled.' },
          ].map((step, index) => (
            <div key={step.title}>
              <span>0{index + 1}</span>
              <div>
                <strong>{step.title}</strong>
                <p>{step.detail}</p>
              </div>
            </div>
          ))}
        </div>
        <p className="dialog-note">
          This example uses fictional customers. The backend demo needs the API and n8n workflows.
          No real messages are sent.
        </p>
      </SurfaceDialog>
      <SurfaceDialog open={dialog === 'activity'} title="Activity" onClose={() => setDialog(null)}>
        <div className="activity-mode">{isExample ? 'Example simulation' : backendState}</div>
        {counts ? (
          <div className="activity-metrics">
            {Object.entries(counts).map(([label, value]) => (
              <div key={label}>
                <strong>{value}</strong>
                <span>
                  {label === 'receipts' ? 'Leads' : label === 'suppressed' ? 'Stopped' : label}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="unavailable-data">No backend result yet.</p>
        )}
        <div className="activity-events">
          {timeline.length ? (
            timeline.map((entry, index) => (
              <details key={`${index}-${entry.kind}`}>
                <summary>
                  <span>{String(index + 1).padStart(2, '0')}</span>
                  <strong className="activity-event-title">
                    {eventLabels[entry.kind]?.title ?? entry.kind}
                  </strong>
                  <ChevronDown size={15} />
                </summary>
                <p>{eventLabels[entry.kind]?.detail ?? 'An event was recorded.'}</p>
              </details>
            ))
          ) : (
            <p>
              {isExample
                ? 'Simulate a call to see its record.'
                : 'No events received from the backend.'}
            </p>
          )}
        </div>
        {!isExample && live.session && (
          <button
            className="receipt-copy secondary-button"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(live.session!.receipt_id)
                setCopied(true)
              } catch {
                setCopied(false)
              }
            }}
          >
            <Copy size={15} />
            {copied ? 'Receipt copied' : 'Copy receipt ID'}
          </button>
        )}
      </SurfaceDialog>
    </div>
  )
}
