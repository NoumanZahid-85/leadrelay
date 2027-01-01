import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

const token = 'test-capability-in-memory'
const receipt = {
  receipt_id: 'test-receipt',
  session_token: token,
  expires_at: Math.floor(Date.now() / 1000) + 900,
  duplicate: false,
}
const snapshot = {
  receipt_id: 'test-receipt',
  alias: 'Demo homeowner',
  synthetic: true,
  status: 'accepted',
  crm_reference: null,
  counts: { receipts: 1, pending: 1, failed: 0, booked: 0, suppressed: 0 },
  jobs: [{ job_id: 'test-job', action: 'initial', status: 'pending', due_at: 0, attempts: 0 }],
  timeline: [{ kind: 'accepted', at: 100, details: {} }],
}
const run = async (page: import('@playwright/test').Page) =>
  page.getByRole('button', { name: /^Simulate (call|enquiry)$/, exact: false }).click()

test('opening view is concise and makes no API calls', async ({ page }) => {
  const requests: string[] = []
  page.on('request', (request) => {
    if (request.url().includes('/demo/')) requests.push(request.url())
  })
  await page.goto('/?lab')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Follow up on missed calls.')
  await expect(page.getByRole('button', { name: 'Example', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  expect((await page.locator('body').innerText()).split(/\s+/).filter(Boolean).length).toBeLessThan(
    150,
  )
  await expect(page.getByRole('button', { name: 'Reply', exact: true })).toBeDisabled()
  await run(page)
  await expect(page.locator('.session-state')).toContainText('Follow-up sent')
  expect(requests).toEqual([])
  expect(
    await page.evaluate(() => [Object.keys(localStorage), Object.keys(sessionStorage)]),
  ).toEqual([[], []])
})

test('example source selection, run and reply visibly stop the reminder', async ({ page }) => {
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Website enquiry', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Website enquiry', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await run(page)
  await expect(page.locator('.lead-card')).toContainText('Web enquiry')
  await expect(page.locator('.message-bubble')).toBeVisible()
  await expect(page.locator('.reminder-card')).toContainText('Reminder queued')
  await page.getByRole('button', { name: 'Reply', exact: true }).click()
  await expect(page.locator('.customer-bubble')).toBeVisible()
  await expect(page.locator('.session-state')).toContainText('Customer replied')
  await expect(page.locator('.reminder-card')).toContainText('Follow-up stopped')
  await expect(page.getByRole('button', { name: 'Reply', exact: true })).toBeDisabled()
})

for (const [action, expected] of [
  ['Book', 'Booking confirmed'],
  ['Opt out', 'Follow-up stopped'],
] as const) {
  test(`example ${action} produces the correct outcome`, async ({ page }) => {
    await page.goto('/?lab')
    await run(page)
    await page.getByRole('button', { name: action, exact: true }).click()
    await expect(page.locator('.session-state')).toContainText(expected)
    await expect(page.locator('.outcome-card')).toBeVisible()
    await expect(page.locator('.reminder-card')).toContainText('Follow-up stopped')
  })
}

test('optional CRM recovery and replay create only one example message', async ({ page }) => {
  await page.goto('/?lab')
  await page.locator('.options summary').click()
  await page.locator('#scenario').selectOption('crm-transient')
  await run(page)
  await expect(page.locator('.message-bubble')).toHaveCount(0)
  await page.getByRole('button', { name: 'Retry sync' }).click()
  await expect(page.locator('.session-state')).toContainText('Follow-up sent')
  await page.getByRole('button', { name: 'Replay event', exact: true }).click()
  await expect(page.locator('.message-bubble')).toHaveCount(1)
  await page.getByRole('button', { name: 'View activity' }).click()
  const activity = page.getByRole('dialog', { name: 'Activity' })
  await expect(activity.getByText('Follow-up sent', { exact: true })).toHaveCount(1)
  await expect(activity.getByText('Same lead, just once', { exact: true })).toBeVisible()
})

test('unknown example delivery needs a check before confirmation', async ({ page }) => {
  await page.goto('/?lab')
  await page.locator('.options summary').click()
  await page.locator('#scenario').selectOption('send-unknown')
  await run(page)
  await expect(page.locator('.session-state')).toContainText('Delivery unconfirmed')
  await expect(page.locator('.message-bubble')).toHaveCount(0)
  await page.getByRole('button', { name: 'Check delivery' }).click()
  await expect(page.locator('.message-bubble')).toHaveCount(1)
  await expect(page.locator('.session-state')).toContainText('Follow-up sent')
})

test('no consent routes the example to a person without a send', async ({ page }) => {
  await page.goto('/?lab')
  await page.locator('.options summary').click()
  await page.getByRole('switch', { name: 'Allow follow-up' }).click()
  await run(page)
  await expect(page.locator('.session-state')).toContainText('Needs a person')
  await expect(page.locator('.message-bubble')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Reply', exact: true })).toBeDisabled()
})

test('workflow rail controls reveal and dismiss details', async ({ page }) => {
  await page.goto('/?lab')
  const workflow = page.getByRole('group', { name: 'Explore the workflow' })
  await workflow.getByRole('button', { name: /Follow up/ }).click()
  await expect(page.locator('.step-inspector')).toContainText('Check permission')
  await expect(workflow.getByRole('button', { name: /Follow up/ })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await page.getByRole('button', { name: 'Close step detail' }).click()
  await expect(page.locator('.step-inspector')).toHaveCount(0)
})

test('help uses a native modal and restores keyboard focus', async ({ page }) => {
  await page.goto('/?lab')
  const opener = page.getByRole('button', { name: 'How it works', exact: true })
  await opener.click()
  const dialog = page.getByRole('dialog', { name: 'How it works' })
  await expect(dialog).toBeVisible()
  expect(await dialog.evaluate((node) => node.matches(':modal'))).toBe(true)
  await expect(page.getByRole('button', { name: 'Close how it works' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).not.toBeVisible()
  await expect(opener).toBeFocused()
})

test('reset returns the example to a clean state', async ({ page }) => {
  await page.goto('/?lab')
  await run(page)
  await page.getByRole('button', { name: 'Reply', exact: true }).click()
  await page.getByRole('button', { name: 'Reset demo' }).click()
  await expect(page.locator('.session-state')).toContainText('Choose a source')
  await expect(page.locator('.message-bubble')).toHaveCount(0)
  await expect(
    page.getByRole('button', { name: /^Simulate (call|enquiry)$/, exact: false }),
  ).toBeEnabled()
})

test('live mode uses the real contract and never substitutes example progress', async ({
  page,
}) => {
  let input: Record<string, unknown> = {}
  await page.route('**/demo/events', (route) => {
    input = route.request().postDataJSON()
    return route.fulfill({ json: receipt })
  })
  await page.route('**/demo/status', (route) => {
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
    return route.fulfill({ json: snapshot })
  })
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Backend demo', exact: true }).click()
  await page.locator('.options summary').click()
  await page.getByRole('switch', { name: 'Allow follow-up' }).click()
  await run(page)
  await expect(page.locator('.session-state')).toContainText('Saved. Waiting for automation.')
  expect(input.fixture_id).toBe('missed-call')
  expect(input.scenario).toBe('no-consent')
  await expect(page.locator('.message-bubble')).toHaveCount(0)
  expect(
    await page.evaluate(() => [Object.keys(localStorage), Object.keys(sessionStorage)]),
  ).toEqual([[], []])
})

test('live reply suppresses work and stops automatic polling', async ({ page }) => {
  let replied = false
  let reads = 0
  await page.clock.install()
  await page.route('**/demo/events', (route) => route.fulfill({ json: receipt }))
  await page.route('**/demo/actions', (route) => {
    expect(route.request().postDataJSON()).toEqual({ action: 'reply' })
    replied = true
    return route.fulfill({ json: { status: 'replied' } })
  })
  await page.route('**/demo/status', (route) => {
    reads++
    return route.fulfill({
      json: replied
        ? {
            ...snapshot,
            status: 'replied',
            counts: { ...snapshot.counts, pending: 0, suppressed: 1 },
            timeline: [...snapshot.timeline, { kind: 'reply', at: 102, details: {} }],
          }
        : snapshot,
    })
  })
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Backend demo', exact: true }).click()
  await run(page)
  await expect(page.locator('.session-state')).toContainText('Saved.')
  await page.getByRole('button', { name: 'Reply', exact: true }).click()
  await expect(page.locator('.session-state')).toContainText('Customer replied')
  await page.clock.fastForward(31000)
  expect(reads).toBe(2)
})

test('offline live requests stay visible and do not turn into a successful example', async ({
  page,
}) => {
  await page.route('**/demo/events', (route) => route.abort('failed'))
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Backend demo', exact: true }).click()
  await run(page)
  await expect(page.getByRole('alert')).toContainText('couldn’t reach the demo')
  await expect(page.locator('.message-bubble')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Backend demo', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
})

test('failed first status read preserves the session for manual refresh', async ({ page }) => {
  let reads = 0
  await page.route('**/demo/events', (route) => route.fulfill({ json: receipt }))
  await page.route('**/demo/status', (route) => {
    reads++
    return reads === 1
      ? route.fulfill({ status: 503, json: {} })
      : route.fulfill({ json: snapshot })
  })
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Backend demo', exact: true }).click()
  await run(page)
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByRole('button', { name: 'Refresh live status' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.locator('.session-state')).toContainText('Saved.')
  expect(reads).toBe(2)
})

test('live unknown delivery has no public example recovery action', async ({ page }) => {
  await page.route('**/demo/events', (route) => route.fulfill({ json: receipt }))
  await page.route('**/demo/status', (route) =>
    route.fulfill({ json: { ...snapshot, status: 'unknown' } }),
  )
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Backend demo', exact: true }).click()
  await run(page)
  await expect(page.locator('.session-state')).toContainText('Delivery unconfirmed')
  await expect(page.getByRole('button', { name: 'Check delivery' })).toHaveCount(0)
  await expect(page.locator('.message-bubble')).toHaveCount(0)
})

test('missing backend data stays unknown until a successful status read', async ({ page }) => {
  let reads = 0
  await page.route('**/demo/events', (route) => route.fulfill({ json: receipt }))
  await page.route('**/demo/status', (route) => {
    reads++
    return reads === 1
      ? route.fulfill({ status: 503, json: {} })
      : route.fulfill({ json: snapshot })
  })
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Backend demo', exact: true }).click()
  await expect(page.locator('.mode-caption')).toHaveText('Backend not checked')
  await run(page)
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.locator('.mode-caption')).toContainText('Backend unavailable')
  await expect(page.locator('.session-state .status-dot.active')).toHaveCount(0)
  await page.getByRole('button', { name: 'View activity' }).click()
  await expect(page.getByText('No backend result yet.', { exact: true })).toBeVisible()
  await expect(page.locator('.activity-metrics')).toHaveCount(0)
  await page.getByRole('button', { name: 'Close activity' }).click()
  await page.getByRole('button', { name: 'Refresh live status' }).click()
  await expect(page.locator('.mode-caption')).toHaveText(/Last checked \d{2}:\d{2}/)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a throttled backend request keeps its action button in place', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  let release: () => void = () => {}
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route('**/demo/events', async (route) => {
    await gate
    await route.fulfill({ json: receipt })
  })
  await page.route('**/demo/status', (route) => route.fulfill({ json: snapshot }))
  await page.goto('/?lab')
  await page.getByRole('button', { name: 'Backend demo', exact: true }).click()
  const position = () =>
    page.locator('.run-button').evaluate((element) => {
      const bounds = element.getBoundingClientRect()
      return { height: bounds.height, top: bounds.top + window.scrollY }
    })
  const before = await position()
  await run(page)
  await expect(page.getByRole('button', { name: 'Saving...' })).toBeDisabled()
  const during = await position()
  expect(Math.abs(before.height - during.height)).toBeLessThanOrEqual(1)
  expect(Math.abs(before.top - during.top)).toBeLessThanOrEqual(1)
  release()
  await expect(page.locator('.session-state')).toContainText('Saved.')
})

for (const width of [320, 360, 390, 430, 600, 768, 820, 1024, 1440, 1920]) {
  test(`fits ${width}px and saves the rendered preview`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 })
    await page.goto('/?lab')
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true)
    await expect(
      page.getByRole('button', { name: /^Simulate (call|enquiry)$/, exact: false }),
    ).toBeVisible()
    if (width === 390 || width === 1440) {
      const engine = testInfo.project.name === 'webkit' ? '-webkit' : ''
      const target = width === 390 ? 'mobile' : 'desktop'
      await page.screenshot({
        path: `../docs/previews/dashboard-${target}${engine}.png`,
        fullPage: width === 1440,
        animations: 'disabled',
      })
      if (width === 390)
        await page.screenshot({
          path: `../docs/previews/dashboard-mobile-full${engine}.png`,
          fullPage: true,
          animations: 'disabled',
        })
      await run(page)
      await page.screenshot({
        path: `../docs/previews/dashboard-${target}-interactive${engine}.png`,
        fullPage: true,
        animations: 'disabled',
      })
    }
  })
}

for (const width of [390, 820, 1440]) {
  test(`accessibility at ${width}px before and after interaction`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 })
    await page.goto('/?lab')
    expect(
      (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
        .violations,
    ).toEqual([])
    await run(page)
    expect(
      (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
        .violations,
    ).toEqual([])
  })
}

test('phone controls retain usable targets and text-spacing tolerance', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/?lab')
  for (const selector of [
    '.run-button',
    '.source-card',
    '.response-button',
    '.stage-rail button',
    '.switch',
  ]) {
    for (const control of await page.locator(selector).all()) {
      if (!(await control.isVisible())) continue
      const box = await control.boundingBox()
      expect(box!.width).toBeGreaterThanOrEqual(44)
      expect(box!.height).toBeGreaterThanOrEqual(44)
    }
  }
  await page.addStyleTag({
    content:
      '* { letter-spacing: .12em !important; word-spacing: .16em !important; line-height: 1.5 !important; }',
  })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  )
  await run(page)
  await expect(page.locator('.session-state')).toContainText('Follow-up sent')
})

test('reduced motion keeps the perspective scene still under pointer movement', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/?lab')
  const stack = page.locator('.object-stack')
  const before = await stack.evaluate((node) => getComputedStyle(node).transform)
  await page.locator('.scene').hover({ position: { x: 60, y: 70 } })
  expect(await stack.evaluate((node) => getComputedStyle(node).transform)).toBe(before)
})
