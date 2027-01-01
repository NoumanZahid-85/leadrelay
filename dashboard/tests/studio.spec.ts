import { test, expect } from '@playwright/test'
import { fresh, defaults, receive, slotFor, calendar } from '../src/reception'

test('staff and opt-out rules take priority over booking and FAQs', () => {
  const p = defaults[0],
    initial = fresh(p)
  for (const ask of [
    'Please get me a human',
    'I am angry about the price',
    'There is a gas leak',
    'I have a billing question',
    'Can you explain my warranty?',
  ]) {
    const conversation = receive(initial, ask, p, 0)
    expect(conversation.state).toBe('handoff')
    expect(receive(conversation, 'book a visit', p, 0).messages.length).toBe(
      conversation.messages.length + 1,
    )
  }
  for (const ask of ['STOP', 'unsubscribe', 'Please do not text me']) {
    const stopped = receive(initial, ask, p, 0)
    expect(stopped.state).toBe('stopped')
    expect(receive(stopped, 'book a visit', p, 0)).toBe(stopped)
  }
  expect(receive(initial, 'I don’t want to talk', p, 0).state).toBe('closed')
  expect(receive(initial, 'Book a visit', { ...p, offline: true }, 0).state).toBe('handoff')
  expect(receive(fresh(p, false), 'Hello', p, 0).messages).toHaveLength(0)
  expect(receive(initial, '99999', p, 0).state).toBe('handoff')
  expect(receive(initial, '78701', p, 0).zip).toBe('78701')
  const proposed = receive(initial, 'Book a visit', p, 0)
  expect(proposed.state).toBe('confirm')
  expect(proposed.slot).toBe(slotFor(p))
  expect(receive(proposed, 'Yes but later', p, 0).state).not.toBe('booked')
  const confirmed = receive(proposed, 'Yes', p, 0)
  expect(confirmed.state).toBe('booked')
  expect(new URL(calendar(confirmed, p)).searchParams.get('ctz')).toBe('America/Chicago')
})
test('custom brand, conversation, staff takeover and consent', async ({ page }) => {
  const remote: string[] = []
  page.on('request', (req) => {
    if (req.url().startsWith('http') && !req.url().startsWith('http://127.0.0.1:5173/'))
      remote.push(req.url())
  })
  await page.goto('/')
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await button('Settings').click()
  await page.getByLabel('Business name').fill('Austin Pipe Works')
  await page.getByLabel('Assistant name').fill('Luna')
  await page.getByLabel('Approved pricing answer').fill('Estimates start at $45.')
  await button('Save settings').click()
  await expect(page.getByText('Settings saved in this browser.')).toBeVisible()
  await page.reload()
  await button('Demo studio').click()
  const phone = page.locator('.phone')
  await expect(phone).toContainText('Luna, the AI assistant for Austin Pipe Works')
  await button('How much?').click()
  await expect(phone).toContainText('Estimates start at $45.')
  await button('I want a person').click()
  await expect(page.locator('.handoff')).toContainText('Person requested')
  await button('Take over').click()
  await page.getByLabel('Staff reply').fill('Hi, this is Jordan.')
  await button('Send reply').click()
  await expect(phone).toContainText('Hi, this is Jordan.')
  await page.getByLabel('Customer message', { exact: true }).fill('STOP')
  await button('Send customer message').click()
  await expect(page.getByLabel('Staff reply')).toHaveCount(0)
  await page.getByLabel('SMS permission for next chat').uncheck()
  await button('New chat').click()
  await expect(phone.locator('section div')).toHaveCount(0)
  await page.setViewportSize({ width: 390, height: 844 })
  for (const shop of ['1', '2']) {
    await page.getByLabel('Demo business').selectOption(shop)
    await button('Demo studio').click()
    await button('Book a visit').click()
    await page.getByLabel('Customer message', { exact: true }).fill('YES')
    await button('Send customer message').click()
    await expect(page.getByRole('link', { name: 'Google Calendar draft' })).toHaveAttribute(
      'href',
      /^https:\/\/calendar.google.com/,
    )
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  }
  expect(remote).toEqual([])
})
