// Edit this file for portfolio copy and demo options. Colors live in styles.css.
export const content = {
  brand: 'LeadRelay',
  headline: 'Follow up on',
  headlineAccent: 'missed calls.',
  description:
    'Home-service teams miss calls while on jobs. LeadRelay saves the enquiry and follows up automatically when the customer has given permission.',
  business: 'Oak & Field',
  businessInitials: 'OF',
}

export const scenarios = [
  {
    value: 'happy',
    label: 'Normal follow-up',
    description: 'Save the lead and send a demo follow-up message.',
  },
  {
    value: 'crm-transient',
    label: 'Contact list error',
    description:
      'The customer contact list is temporarily unavailable. The system waits, then retries.',
  },
  {
    value: 'send-unknown',
    label: 'Unconfirmed message',
    description: 'Check whether the first message arrived before trying to send another.',
  },
] as const

export const eventLabels: Record<string, { title: string; detail: string }> = {
  accepted: { title: 'Lead saved', detail: 'The enquiry is saved before any follow-up starts.' },
  eligible: {
    title: 'Ready to contact',
    detail: 'The customer gave permission and the request is supported.',
  },
  'crm-upsert': {
    title: 'Contact saved',
    detail: 'The customer contact list has one record for this lead.',
  },
  sent: {
    title: 'Follow-up sent',
    detail: 'The demo message was confirmed. No real message was sent.',
  },
  'retry-scheduled': {
    title: 'Waiting to try again',
    detail: 'A temporary error occurred. The next attempt is scheduled.',
  },
  'staff-review': {
    title: 'A person will review this',
    detail: 'Automatic messages are paused for a staff member to check.',
  },
  unknown: {
    title: 'Checking the message status',
    detail: 'The system checks the original message before sending another.',
  },
  reconciled: {
    title: 'Delivery checked',
    detail: 'The provider record was checked for the original send.',
  },
  reply: {
    title: 'Customer replied',
    detail: 'The reply was received. Any pending follow-up is now cancelled.',
  },
  book: {
    title: 'You’re on the calendar',
    detail: 'Mock booking confirmed. Further follow-ups stopped.',
  },
  'opt-out': {
    title: 'Customer opted out',
    detail: 'Consent withdrawn and pending outreach cancelled.',
  },
  takeover: {
    title: 'Staff took over',
    detail: 'A staff member has taken over the conversation.',
  },
  duplicate: {
    title: 'Same lead, just once',
    detail: 'Duplicate recorded without creating another send.',
  },
  'send-confirmed-after-suppression': {
    title: 'Original delivery confirmed',
    detail: 'Earlier send confirmed. The conversation stays paused.',
  },
}
