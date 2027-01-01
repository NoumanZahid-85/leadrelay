export const niches = [
  {
    industry: 'Plumbing',
    name: 'Oak & Field Plumbing',
    city: 'Austin, TX',
    zip: '78701, 78702, 78703',
    zone: 'America/Chicago',
    color: '#064932',
    services: 'Faucet repair, drain cleaning, water heater service',
    jobs: ['Kitchen faucet leak', 'Clogged sink', 'Water heater', 'Shower drain'],
    issue: 'My kitchen faucet is leaking.',
    terms: /plumb|leak|pipe|tap|faucet|sink|drain|toilet|water heater/i,
    question: 'Which fixture needs service?',
  },
  {
    industry: 'HVAC',
    name: 'Summit Air & Heat',
    city: 'Phoenix, AZ',
    zip: '85001, 85003, 85004',
    zone: 'America/Phoenix',
    color: '#164f77',
    services: 'AC repair, heating tune-ups, filter replacement',
    jobs: ['AC not cooling', 'Furnace tune-up', 'Thermostat', 'Filter replacement'],
    issue: 'My AC is running but not cooling.',
    terms: /\bac\b|a\/c|air condition|hvac|cool|heat|thermostat|filter|furnace/i,
    question: 'Is this for heating or cooling?',
  },
  {
    industry: 'Cleaning',
    name: 'BrightNest Cleaning',
    city: 'Raleigh, NC',
    zip: '27601, 27603, 27604',
    zone: 'America/New_York',
    color: '#5f4384',
    services: 'Standard house cleaning, deep cleaning, move-out cleaning',
    jobs: ['Deep cleaning', 'Move-out clean', 'Weekly cleaning', 'Kitchen cleaning'],
    issue: 'I need a deep clean for a two-bedroom apartment.',
    terms: /clean|bedroom|bathroom|housekeeping|move.out|apartment/i,
    question: 'How many bedrooms and bathrooms should we include?',
  },
]
export const defaults = niches.map((n, i) => ({
  name: n.name,
  assistant: ['Ava', 'Alex', 'Mia'][i],
  city: n.city,
  zip: n.zip,
  zone: n.zone,
  color: n.color,
  services: n.services,
  hours: 'Mon–Fri, 8 AM–6 PM',
  duration: [60, 90, 120][i],
  staff: ['Jordan', 'Sam', 'Casey'][i],
  tone: 'Friendly',
  greeting: 'Sorry we missed your call. How can we help?',
  price: 'Our team confirms pricing after reviewing your request.',
  question: n.question,
  after: 'The team will follow up during business hours.',
  offline: false,
  callback: 'Please share the best time for a callback.',
  alert: 'Dashboard + email preview',
  flag: 'refund, warranty, insurance, billing',
  reminder: true,
  faq: 'Do you offer estimates?',
  answer: 'Our dispatcher can arrange an estimate after reviewing the job.',
}))
export type Profile = (typeof defaults)[number]
export const profileKey = 'leadrelay.settings.3'
export function loadProfiles(): Profile[] {
  try {
    const saved = JSON.parse(localStorage.getItem(profileKey) || 'null')
    return defaults.map((d, i) => {
      const v = saved?.[i]
      return v &&
        Object.entries(d).every(([key, val]) => typeof v[key] === typeof val) &&
        [30, 60, 90, 120].includes(v.duration) &&
        zones.includes(v.zone)
        ? { ...d, ...v }
        : d
    })
  } catch {
    return defaults
  }
}
export const zones = [
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Phoenix',
  'America/Los_Angeles',
  'America/Anchorage',
  'Pacific/Honolulu',
]
export function intro(p: Profile) {
  return (
    (p.tone === 'Friendly' ? 'Hi! ' : p.tone === 'Professional' ? 'Hello. ' : '') +
    'I’m ' +
    p.assistant +
    ', the AI assistant for ' +
    p.name +
    '. Ask for a person anytime. ' +
    p.greeting +
    (p.offline ? ' ' + p.after : '')
  )
}
export type Entry = { by: 'customer' | 'assistant' | 'staff' | 'system'; text: string }
export type State =
  'waiting' | 'reply' | 'review' | 'handoff' | 'staff' | 'closed' | 'stopped' | 'booked' | 'confirm'
export type Lead = {
  name: string
  job: string
  time: string
  state: State
  messages: Entry[]
  reason: string
  permission: boolean
  slot: string
  zone: string
  duration: number
  priority: boolean
  reminded: boolean
  zip: string
}
export const labels: Record<State, string> = {
  waiting: 'Waiting',
  reply: 'Needs reply',
  review: 'Review',
  handoff: 'Handoff',
  staff: 'With staff',
  closed: 'Closed',
  stopped: 'Opted out',
  booked: 'Booked',
  confirm: 'Confirm time',
}
export const entry = (by: Entry['by'], text: string): Entry => ({ by, text })
export const needs = (l: Lead) => ['reply', 'review', 'handoff'].includes(l.state)
export const ended = (l: Lead) => ['closed', 'stopped', 'booked'].includes(l.state)
export function slotFor(p: Profile, hour = 9) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: p.zone,
    month: 'numeric',
    day: 'numeric',
    year: 'numeric',
  }).formatToParts(new Date())
  const get = (key: string) => Number(parts.find((part) => part.type === key)?.value)
  const day = new Date(Date.UTC(get('year'), get('month') - 1, get('day') + 1, hour))
  while ([0, 6].includes(day.getUTCDay())) day.setUTCDate(day.getUTCDate() + 1)
  return day.toISOString().slice(0, 16)
}
export function slotLabel(l: Lead) {
  if (!l.slot) return ''
  return (
    new Intl.DateTimeFormat('en-US', {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      timeZone: 'UTC',
    }).format(new Date(l.slot + 'Z')) +
    ' · ' +
    l.duration +
    ' min · ' +
    l.zone.split('/')[1].replaceAll('_', ' ')
  )
}
export function calendar(l: Lead, p: Profile) {
  const start = new Date(l.slot + 'Z')
  const stamp = (date: Date) => date.toISOString().replace(/[-:]/g, '').slice(0, 15)
  const dates = stamp(start) + '/' + stamp(new Date(start.getTime() + l.duration * 60000))
  return (
    'https://calendar.google.com/calendar/render?' +
    new URLSearchParams({
      action: 'TEMPLATE',
      text: '[Demo] ' + p.name + ' — ' + l.job,
      dates,
      ctz: l.zone,
      details: 'Sample visit. No customer invited.',
    })
  )
}
export function fresh(p: Profile, permission = true): Lead {
  return {
    name: 'Maya Chen',
    job: 'New request',
    time: '10:02 AM',
    state: permission ? 'waiting' : 'review',
    messages: permission ? [entry('assistant', intro(p))] : [],
    reason: permission ? '' : 'Permission missing',
    permission,
    slot: '',
    zone: p.zone,
    duration: p.duration,
    priority: false,
    reminded: false,
    zip: '',
  }
}
export function book(l: Lead): Lead {
  if (!l.slot || !l.permission || ended(l)) return l
  return {
    ...l,
    state: 'booked',
    reason: '',
    messages: [...l.messages, entry('staff', 'Visit confirmed for ' + slotLabel(l) + '.')],
  }
}
export function seed(p: Profile, i: number): Lead[] {
  const n = niches[i]
  const first = { ...fresh(p), job: n.jobs[0], slot: slotFor(p) }
  const maya: Lead = {
    ...first,
    state: 'reply',
    messages: [
      ...first.messages,
      entry('customer', n.issue + ' Could someone come on the next business day?'),
    ],
  }
  const ethan = {
    ...first,
    name: 'Ethan Miller',
    time: '8:56 AM',
    job: n.jobs[3],
    slot: slotFor(p, 14),
  }
  return [
    maya,
    { ...fresh(p), name: 'Daniel Brooks', job: n.jobs[1], time: '9:47 AM' },
    { ...fresh(p, false), name: 'Priya Shah', job: n.jobs[2], time: '9:19 AM' },
    book({
      ...ethan,
      messages: [...ethan.messages, entry('customer', 'Yes, that time works for me.')],
    }),
  ]
}
export function handoff(l: Lead, p: Profile, reason: string, priority = false): Lead {
  const acknowledgment =
    reason === 'Customer upset'
      ? 'I?m sorry this has been frustrating. I?ve flagged your conversation for ' +
        p.staff +
        ' to review first.'
      : reason === 'Question outside approved answers'
        ? 'I don?t have a verified answer for that. I?ll share your question with ' + p.staff + '.'
        : priority
          ? 'I’m flagging this for urgent staff review. This chat cannot dispatch emergency help.'
          : 'I’ll pass the conversation to ' + p.staff + ' so you won’t need to repeat it.'
  return {
    ...l,
    state: 'handoff',
    reason,
    priority,
    messages: [
      ...l.messages,
      entry('assistant', acknowledgment + (p.offline ? ' ' + p.after : '')),
    ],
  }
}
export function receive(l: Lead, raw: string, p: Profile, i: number): Lead {
  const text = raw.trim()
  if (!text || !l.permission || l.state === 'stopped' || l.state === 'closed') return l
  const q = text.toLowerCase().replaceAll('’', "'")
  const zip = q.match(/\b\d{5}\b/)?.[0]
  const next: Lead = { ...l, zip: zip || l.zip, messages: [...l.messages, entry('customer', text)] }
  const say = (msg: string, patch: Partial<Lead> = {}): Lead => ({
    ...next,
    ...patch,
    messages: [...next.messages, entry('assistant', msg)],
  })
  if (
    /^end[.!]?$/.test(q) ||
    /\b(stop(?! (leaking|working|running|cooling|heating|dripping))|unsubscribe|opt[ -]?out|end messages|quit|remove me|do not (text|contact|message|call)|don't (text|contact|message|call)|leave me alone)\b/.test(
      q,
    )
  )
    return { ...next, state: 'stopped', permission: false, reason: 'Customer opted out' }
  if (
    !/human|agent|person|manager|real people/.test(q) &&
    /not interested|no thanks|no thank you|never mind|nevermind|don'?t (want|wanna|wish) to (talk|continue)|all set|no longer need/.test(
      q,
    )
  )
    return { ...next, state: 'closed', reason: 'Customer declined' }
  const urgent =
    /emergency|urgent|gas (leak|smell)|smell (of )?gas|sparks?|flood|fire\b|burning|carbon monoxide|electric|injur|danger|smoke|ceiling|shock\b/.test(
      q,
    )
  const human =
    /\b(human|person|agent|representative|manager|supervisor|operator|someone real|real people|real person|dispatcher|technician on the phone|speak with a team member|someone from your team|staff|call me|callback|call back|talk to someone|speak (to|with) someone)\b/.test(
      q,
    )
  const upset =
    /angry|upset|unhappy|frustrat|ridiculous|complain|annoy|terrible|awful|disappoint|furious|hate|useless|stupid|pissed|sick of|still waiting|called .*times|bad service|unacceptable|fuck|shit/.test(
      q,
    )
  const tricky =
    /lawsuit|legal|refund|damage|cancel|reschedule|payment|dispute|overcharg|mold|asbestos|chemical|refrigerant|diagnos|how (do|can|should) i (fix|repair)/.test(
      q,
    ) ||
    p.flag
      .toLowerCase()
      .split(',')
      .some((w) => w.trim() && q.includes(w.trim()))
  const reason = urgent
    ? 'Urgent issue'
    : upset
      ? 'Customer upset'
      : human
        ? 'Person requested'
        : tricky
          ? 'Specialist review'
          : ''
  if (l.state === 'staff' || l.state === 'handoff')
    return {
      ...next,
      priority: l.priority || urgent || upset,
      reason: urgent || upset ? reason : l.reason,
    }
  if (reason) return handoff(next, p, reason, urgent || upset)
  if (l.state === 'booked') return handoff(next, p, 'Follow-up about booked visit')
  if (
    zip &&
    !p.zip
      .split(',')
      .map((v) => v.trim())
      .includes(zip)
  )
    return handoff(next, p, 'Outside listed ZIP codes')
  if (
    l.state === 'confirm' &&
    /^(yes|yep|ok|okay|sure|confirm|book it|that works)(,? (please|please book it|that works))?[.!]*$/.test(
      q,
    )
  )
    return book(next)
  if (l.state === 'confirm' && /^(no|another|different|later|earlier|yes|ok|okay)\b/.test(q))
    return handoff(next, p, 'Different time requested')
  if (
    q.replace(/[?!.,]/g, '') ===
    p.faq
      .toLowerCase()
      .trim()
      .replace(/[?!.,]/g, '')
  )
    return say(p.answer)
  if (/price|pricing|cost|how much|\brates?\b|quote|estimate|charg/.test(q)) return say(p.price)
  if (/hours|open|close|weekend/.test(q))
    return say(
      p.hours +
        ' · ' +
        p.zone.split('/')[1].replaceAll('_', ' ') +
        ' time.' +
        (p.offline ? ' ' + p.after : ''),
    )
  if (/service area|where|cover|zip|location|serve/.test(q) || zip)
    return say(
      zip
        ? 'Yes, ' + zip + ' is in our service area. Would you like to book a visit?'
        : 'We serve ' + p.city + ' in ZIP codes ' + p.zip + '.',
    )
  if (/what (do you (do|offer)|services)|services|specialize/.test(q)) return say(p.services)
  if (/book|appointment|schedul|availability|available|visit|come (out|by|over)|tomorrow/.test(q)) {
    if (p.offline) return handoff(next, p, 'After-hours appointment request')
    const option = { ...next, slot: slotFor(p), duration: p.duration, zone: p.zone }
    return say(
      'I can offer ' +
        slotLabel(option) +
        '. Reply YES to confirm this demo visit or ask for a person.',
      { ...option, state: 'confirm' },
    )
  }
  if (niches[i].terms.test(q))
    return say(p.question + ' Please include your ZIP code.', {
      job: niches[i].industry + ' service',
    })
  if (/^(hi|hey|hello|thanks|thank you)\b/.test(q))
    return say('I can help with hours, services, pricing or scheduling. ' + p.callback)
  return handoff(next, p, 'Question outside approved answers')
}
export function brief(l: Lead) {
  const notes = l.messages.filter((m) => m.by === 'customer').map((m) => m.text)
  return [
    l.job,
    l.zip && 'ZIP ' + l.zip,
    l.slot && slotLabel(l),
    notes.find((note) => note.length > 8)?.slice(0, 100) || notes[0]?.slice(0, 100),
    notes.length > 1 &&
      notes.at(-1) !== notes.find((note) => note.length > 8) &&
      notes.at(-1)?.slice(0, 100),
  ]
    .filter(Boolean)
    .join(' · ')
}
