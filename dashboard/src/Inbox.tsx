import { useState, useEffect, useRef, type FormEvent } from 'react'
import {
  Zap,
  Inbox as Mail,
  CalendarCheck,
  Activity,
  Play,
  PhoneMissed,
  MessageCircle,
  Check,
  ShieldCheck,
  ArrowRight,
  Droplets,
  Smartphone,
  RotateCcw,
  FlaskConical,
  Clock3,
  UserRound,
  Settings2,
  Headphones,
  Send,
  AlertCircle,
  ExternalLink,
  Bell,
} from 'lucide-react'
import { Preferences } from './Preferences'
import {
  intro,
  slotFor,
  loadProfiles,
  profileKey,
  seed,
  book,
  entry,
  ended,
  receive,
  labels,
  brief,
  niches,
  calendar,
  slotLabel,
  needs,
  fresh,
  type Lead,
  type Profile,
} from './reception'
import './inbox.css'
import './studio.css'
const tours = [
  ['Book a visit', 'A missed call turns into a confirmed visit.'],
  ['Customer replies', 'Cancel the reminder and hand off.'],
  ['No permission', 'Send nothing. Flag the call for review.'],
  ['Human requested', 'Pass a summary to the dispatcher.'],
  ['Upset customer', 'Prioritize a complaint.'],
  ['Opt out', 'Block further messages.'],
]
const pages = ['Inbox', 'Needs attention', 'Bookings', 'Activity', 'Demo studio', 'Settings']
const icons = [Mail, Bell, CalendarCheck, Activity, FlaskConical, Settings2]
function tour(p: Profile, i: number, path: number): Lead[] {
  const a = fresh(p, path !== 2)
  if (path === 2) return [{ ...a, state: 'waiting' }, a]
  const first = seed(p, i)[0]
  const request = {
    ...first,
    messages: [
      ...first.messages,
      entry('assistant', 'Would ' + slotLabel(first) + ' work for you?'),
    ],
  }
  const agreed = {
    ...request,
    messages: [...request.messages, entry('customer', 'Yes, please book it.')],
  }
  if (path === 0) return [a, first, request, agreed, book(agreed)]
  if (path === 1) return [a, first]
  return [
    a,
    first,
    receive(
      first,
      ['', '', '', 'I want a person', 'I’m upset. I’ve called three times!', 'STOP'][path],
      p,
      i,
    ),
  ]
}
function info(l: Lead, p: Profile) {
  if (l.state === 'review') return 'Review permission before contact'
  if (l.state === 'booked') return slotLabel(l)
  if (l.state === 'handoff') return p.staff + ' to review and reply'
  if (l.state === 'staff') return 'Handled by ' + p.staff
  if (l.state === 'confirm') return 'Waiting for YES'
  if (l.state === 'reply') return 'Confirm ' + slotLabel(l)
  if (l.state === 'waiting') return 'Wait for the customer'
  return l.reason
}
function History({ l, p, compact }: { l: Lead; p: Profile; compact: boolean }) {
  const customer = l.messages.some((m) => m.by === 'customer')
  const show = (
    Icon: typeof Check,
    title: string,
    detail = '',
    css = '',
    key: string | number = title,
  ) => (
    <div className="event" key={key}>
      <i>
        <Icon />
      </i>
      <div>
        <b>{title}</b>
        {detail && !compact && <p className={css}>{detail}</p>}
      </div>
    </div>
  )
  return (
    <div className="events" aria-live="polite">
      {show(PhoneMissed, 'Missed call', l.name + ' · ' + l.time)}
      {l.messages.length > 0 &&
        show(
          ShieldCheck,
          'SMS permission checked',
          'Permission recorded before the first message.',
        )}
      {l.messages.map((m, j) =>
        show(
          MessageCircle,
          m.by === 'customer'
            ? l.name + ' replied'
            : m.by === 'staff'
              ? 'Staff message'
              : m.by === 'system'
                ? 'Activity'
                : 'Assistant message',
          m.text,
          m.by === 'customer' ? 'reply' : 'sent',
          j,
        ),
      )}
      {l.state === 'review' &&
        show(ShieldCheck, 'Permission missing', 'No message sent. Review the request with staff.')}
      {l.state === 'booked' && show(CalendarCheck, 'Visit booked', slotLabel(l))}
      {l.state === 'stopped' && show(ShieldCheck, 'Opted out', 'Further outreach blocked.')}
      {l.state === 'closed' && show(Check, 'Conversation closed')}
      {l.state === 'handoff' && show(Headphones, 'Staff review · ' + l.reason)}
      {l.state === 'staff' && show(Headphones, 'Staff took over')}
      {p.reminder && customer && !l.reminded && show(Check, 'Reminder cancelled')}
      {p.reminder &&
        !customer &&
        l.permission &&
        !l.reminded &&
        l.state === 'waiting' &&
        show(Clock3, 'One reminder queued')}
    </div>
  )
}
export default function Inbox() {
  const [profiles, setProfiles] = useState(loadProfiles)
  const [shops, setShops] = useState(() => profiles.map(seed))
  const [shop, setShop] = useState(0)
  const [tab, setTab] = useState(0)
  const [id, setId] = useState(0)
  const [phone, setPhone] = useState(false)
  const [path, setPath] = useState(0)
  const [step, setStep] = useState(-1)
  const [draft, setDraft] = useState('')
  const [answer, setAnswer] = useState('')
  const [notice, setNotice] = useState('')
  const [consent, setConsent] = useState(true)
  const end = useRef<HTMLDivElement>(null)
  const p = profiles[shop]
  const playing = step >= 0
  const frames = playing ? tour(p, shop, path) : []
  const list = shops[shop].map((v, i) => (playing && i === 0 ? frames[step] || v : v))
  const matches = (l: Lead) => (tab === 1 ? needs(l) : tab === 2 ? l.state === 'booked' : true)
  const selected = matches(list[id] || list[0]) ? id : list.findIndex(matches)
  const l = list[selected] || list[0]
  const studio = tab === 4
  const shown = phone || studio
  const count = list.filter(needs).length
  const replace = (lead: Lead, index = selected) =>
    setShops((all) =>
      all.map((rows, s) => (s === shop ? Object.assign([...rows], { [index]: lead }) : rows)),
    )
  const clear = () => {
    setDraft('')
    setAnswer('')
    setNotice('')
    setStep(-1)
  }
  const navigate = (t: number) => {
    clear()
    setTab(t)
    setPhone(false)
    if (t === 4) {
      if (!shops[shop][4]) replace(fresh(p, consent), 4)
      setId(4)
    } else setId(0)
  }
  const resetChat = () => {
    clear()
    replace(fresh(p, consent), 4)
    setId(4)
  }
  const save = (profile: Profile) => {
    const next = profiles.map((v, i) => (i === shop ? profile : v))
    setProfiles(next)
    setShops((all) =>
      all.map((rows, i) =>
        i !== shop
          ? rows
          : rows.map((l) => ({
              ...l,
              messages: l.messages.map((m, j) =>
                j === 0 && m.by === 'assistant' ? entry('assistant', intro(profile)) : m,
              ),
            })),
      ),
    )
    try {
      localStorage.setItem(profileKey, JSON.stringify(next))
      setNotice('Settings saved in this browser.')
    } catch {
      setNotice('Changes apply until you refresh.')
    }
  }
  const send = (text: string) => {
    if (!text.trim()) return
    replace(receive(l, text, p, shop))
    setDraft('')
  }
  const reply = (e: FormEvent) => {
    e.preventDefault()
    if (!answer.trim() || !l.permission || l.state !== 'staff') return
    replace({ ...l, messages: [...l.messages, entry('staff', answer.trim())] })
    setAnswer('')
  }
  useEffect(() => {
    if (step < 0) return
    const frames = tour(profiles[shop], shop, path)
    const timers = frames.map((frame, i) =>
      setTimeout(
        () => {
          if (i === frames.length - 1) {
            setShops((all) => all.map((rows, s) => (s === shop ? [frame, ...rows.slice(1)] : rows)))
            setStep(-1)
          } else setStep(i)
        },
        (4500 * i) / (frames.length - 1),
      ),
    )
    return () => timers.forEach(clearTimeout)
  }, [playing, shop, path, profiles])
  useEffect(() => {
    if (end.current) end.current.scrollTop = end.current.scrollHeight
  }, [l.messages.length, shown, id])
  const available = l.permission && !ended(l)
  const staff = l.state === 'staff'
  const incoming = l.state === 'handoff'
  const take = () => {
    replace({ ...l, state: 'staff', reason: l.reason || 'Manual takeover' })
    if (tab === 1) {
      setTab(0)
      setId(selected)
    }
  }
  const details = brief(l)
  const summary = (
    <section className="handoff">
      <b>
        {l.priority ? 'Priority · ' : ''}
        {l.reason || 'Staff review'} · Assistant paused
      </b>
      <p>{details}</p>
      <small>
        Assigned to {p.staff} · {p.offline ? p.after : 'Review the conversation before replying.'}
      </small>
      {p.alert.includes('email') && (
        <details>
          <summary>Email preview</summary>
          <p>
            To {p.staff} · {p.name} — {l.name} needs help. {details}. Open the inbox to take over.
          </p>
          <small>Preview only. No email sent.</small>
        </details>
      )}
    </section>
  )
  const controls = (
    <>
      {available && !staff && <button onClick={take}>Take over</button>}
      {staff && l.permission && (
        <button
          onClick={() => {
            replace({ ...l, state: 'waiting', priority: false, reason: '' })
            setAnswer('')
          }}
        >
          Resume assistant
        </button>
      )}
      {staff && l.permission && (
        <button
          onClick={() =>
            replace(
              book({ ...l, slot: l.slot || slotFor(p, 11), zone: p.zone, duration: p.duration }),
            )
          }
        >
          Record agreed visit ?{' '}
          {slotLabel({ ...l, slot: l.slot || slotFor(p, 11), duration: p.duration, zone: p.zone })}
        </button>
      )}
      {l.state === 'reply' && (
        <button className="primary" onClick={() => replace(book(l))}>
          Book visit <ArrowRight />
        </button>
      )}
      {l.state === 'review' && <button onClick={take}>Review with staff</button>}
      {l.state === 'booked' && (
        <a className="calendar" href={calendar(l, p)} target="_blank" rel="noopener noreferrer">
          Google Calendar draft <ExternalLink />
        </a>
      )}
    </>
  )
  const device = (
    <div className="phone">
      <strong>{p.name}</strong>
      <small>Customer preview · {l.time}</small>
      <p>Missed call</p>
      <section ref={end}>
        {l.messages.map((m, i) => (
          <div key={i} className={m.by === 'customer' ? 'out' : ''}>
            {m.text}
          </div>
        ))}
      </section>
      {studio && available && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            send(draft)
          }}
        >
          <input
            aria-label="Customer message"
            maxLength={350}
            placeholder="Type a customer message"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button aria-label="Send customer message" disabled={!draft.trim()}>
            <Send />
          </button>
        </form>
      )}
    </div>
  )
  const profile = (
    <div className="profile">
      <div className="avatar">
        {l.name
          .split(' ')
          .map((v) => v[0])
          .join('')}
      </div>
      <div>
        <h2>{l.name}</h2>
        <small>
          {l.job} · {l.time}
        </small>
      </div>
      {!studio && (
        <button className="toggle" onClick={() => setPhone(!phone)}>
          {phone ? <UserRound /> : <Smartphone />}
          {phone ? 'Owner view' : 'Customer view'}
        </button>
      )}
    </div>
  )
  const actions = (
    <>
      {(incoming || staff) && summary}
      {staff && l.permission && (
        <form className="compose" onSubmit={reply}>
          <input
            aria-label="Staff reply"
            value={answer}
            maxLength={350}
            onChange={(e) => setAnswer(e.target.value)}
            placeholder={'Reply as ' + p.staff}
          />
          <button disabled={!answer.trim()} className="primary">
            Send reply
          </button>
        </form>
      )}
      <footer>
        <div>
          <small>{playing ? 'Playing walkthrough' : 'Next action'}</small>
          <b>{playing ? tours[path][0] : info(l, p)}</b>
        </div>
        <div className="buttons">{!playing && controls}</div>
      </footer>
    </>
  )
  return (
    <div className="desk" style={{ '--green': p.color } as React.CSSProperties}>
      <aside>
        <div className="brand">
          <Zap fill="currentColor" />
          LeadRelay
        </div>
        <nav>
          {pages.map((name, i) => {
            const Icon = icons[i]
            return (
              <button key={name} aria-pressed={tab === i} onClick={() => navigate(i)}>
                <Icon />
                {name}
                {i === 1 && <span>{count}</span>}
              </button>
            )
          })}
        </nav>
        <small className="local">
          US service demo
          <br />
          Sample data · No live sends
        </small>
      </aside>
      <main>
        <header>
          <div className="company">
            <Droplets />
            <select
              aria-label="Demo business"
              value={shop}
              onChange={(e) => {
                clear()
                setId(0)
                setTab(0)
                setPhone(false)
                setConsent(true)
                setShop(+e.target.value)
              }}
            >
              {profiles.map((v, i) => (
                <option key={i} value={i}>
                  {v.name} · {v.city}
                </option>
              ))}
            </select>
          </div>
          <button onClick={() => navigate(4)} className="pill">
            <FlaskConical />
            Try demo
          </button>
        </header>
        {notice && <p role="status">{notice}</p>}
        {tab === 5 ? (
          <Preferences key={shop} profile={p} index={shop} save={save} />
        ) : studio ? (
          <>
            <div className="studioHead">
              <div>
                <h1>Demo studio</h1>
                <p>Play the customer. Switch to staff when needed. Use fictional details only.</p>
              </div>
              <div className="buttons">
                <label>
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => setConsent(e.target.checked)}
                  />{' '}
                  SMS permission for next chat
                </label>
                <button onClick={resetChat}>
                  <RotateCcw />
                  New chat
                </button>
              </div>
            </div>
            <div className="studio">
              <section className="panel sandbox">
                <h2>Customer phone</h2>
                {device}
                {available && !staff && !incoming && (
                  <>
                    <small>Try a message</small>
                    <div className="chips">
                      {[
                        niches[shop].issue,
                        'What are your hours?',
                        'How much?',
                        'Book a visit',
                        'I want a person',
                        'I’m upset',
                        'No thanks',
                        'STOP',
                      ].map((t) => (
                        <button key={t} onClick={() => send(t)}>
                          {t}
                        </button>
                      ))}
                    </div>
                  </>
                )}
                {!available && <p>{info(l, p)}. Start a new chat to try another case.</p>}
              </section>
              <article className="panel">
                {profile}
                <div className="statusLine">
                  <span className="pill">{labels[l.state]}</span>{' '}
                  {l.permission ? 'SMS permitted' : 'Messaging blocked'} ·{' '}
                  {p.offline ? 'After hours' : 'Business hours'}
                </div>
                {actions}
                {l.state === 'waiting' &&
                  p.reminder &&
                  !l.reminded &&
                  !l.messages.some((m) => m.by === 'customer') && (
                    <button
                      className="remind"
                      onClick={() =>
                        replace({
                          ...l,
                          reminded: true,
                          messages: [
                            ...l.messages,
                            entry(
                              'assistant',
                              'Still need a hand? Reply here, or ask for a person.',
                            ),
                          ],
                        })
                      }
                    >
                      Simulate one reminder
                    </button>
                  )}
                <details className="audit">
                  <summary>Conversation activity</summary>
                  <History l={l} p={p} compact={false} />
                </details>
              </article>
            </div>
          </>
        ) : (
          <>
            <section className="summary">
              <div>
                <h1>{tab === 0 ? 'Today' : pages[tab]}</h1>
                <p>
                  {count} {count === 1 ? 'inquiry needs' : 'inquiries need'} attention
                </p>
              </div>
              {(
                [
                  [PhoneMissed, list.length, 'Missed calls'],
                  [
                    MessageCircle,
                    list.filter((r) => r.messages.some((m) => m.by === 'customer')).length,
                    'Replies',
                  ],
                  [CalendarCheck, list.filter((r) => r.state === 'booked').length, 'Bookings'],
                ] as const
              ).map(([Icon, n, label]) => (
                <div className="stat" key={label}>
                  <Icon />
                  <b>{n}</b>
                  <span>{label}</span>
                </div>
              ))}
            </section>
            <div className="grid">
              <div className="left">
                <div className="queue panel">
                  <h2>
                    {['Missed calls', 'Staff queue', 'Booked visits', 'Latest activity'][tab]}
                  </h2>
                  {selected < 0 && <p>All caught up.</p>}
                  {list.map(
                    (c, i) =>
                      matches(c) && (
                        <button
                          className="lead"
                          key={i}
                          aria-pressed={i === selected}
                          onClick={() => {
                            clear()
                            setId(i)
                          }}
                        >
                          {c.priority ? <AlertCircle /> : <PhoneMissed />}
                          <span>
                            <b>
                              {c.name}
                              {i === 4 ? ' · Studio' : ''}
                            </b>
                            <small>
                              {tab === 2
                                ? slotLabel(c)
                                : tab === 3
                                  ? c.messages.at(-1)?.text.slice(0, 42) || c.reason
                                  : c.time + ' · ' + c.job}
                            </small>
                          </span>
                          <em>{c.priority ? 'Priority' : labels[c.state]}</em>
                        </button>
                      ),
                  )}
                </div>
                <section className="tour panel">
                  <div>
                    <b>Client walkthrough</b>
                    <small>{tours[path][1]} Replays Maya’s sample.</small>
                  </div>
                  <select
                    aria-label="Walkthrough"
                    value={path}
                    disabled={playing}
                    onChange={(e) => setPath(+e.target.value)}
                  >
                    {tours.map(([name], i) => (
                      <option key={i} value={i}>
                        {name}
                      </option>
                    ))}
                  </select>
                  <button
                    className="primary"
                    onClick={() => {
                      if (playing) {
                        clear()
                        return
                      }
                      navigate(0)
                      setPhone(true)
                      setStep(0)
                    }}
                  >
                    {playing ? <RotateCcw /> : <Play />}
                    {playing ? 'Stop' : 'Play · 4.5 sec'}
                  </button>
                </section>
                <button className="try" onClick={() => navigate(4)}>
                  <MessageCircle />
                  Try a conversation <ArrowRight />
                </button>
              </div>
              {selected >= 0 && (
                <article className="panel">
                  {profile}
                  <div className={shown ? 'journey' : 'history'}>
                    {shown && device}
                    <History l={l} p={p} compact={shown} />
                  </div>
                  {actions}
                </article>
              )}
            </div>
          </>
        )}
      </main>
    </div>
  )
}
