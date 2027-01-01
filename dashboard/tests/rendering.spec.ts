import { test, expect } from '@playwright/test'

test('Three.js draws geometry when WebGL is available and keeps its screen in HTML', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  const supported = await page.evaluate(() =>
    Boolean(document.createElement('canvas').getContext('webgl2')),
  )
  if (supported) {
    await expect(page.locator('.three-device')).toHaveAttribute('data-ready', 'true', {
      timeout: 20000,
    })
    await expect(page.locator('.webgl-device-canvas')).toHaveAttribute('data-rendered', 'true')
    await expect(page.locator('.three-screen .phone-face')).toBeVisible()
  } else await expect(page.locator('.three-device .phone')).toBeVisible()
  await page.getByRole('button', { name: /^Simulate (call|enquiry)$/, exact: false }).click()
  await expect(page.locator('.session-state')).toContainText('Follow-up sent')
  expect(errors).toEqual([])
})

test('WebGL failure retains a working HTML and CSS demo', async ({ page }) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext
    Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', {
      value: function (this: HTMLCanvasElement, kind: string, ...args: unknown[]) {
        if (kind === 'webgl' || kind === 'webgl2' || kind === 'experimental-webgl') return null
        return Reflect.apply(original, this, [kind, ...args])
      },
    })
  })
  await page.goto('/')
  await expect(page.locator('.three-device[data-ready="false"] .phone')).toBeVisible()
  await page.getByRole('button', { name: /^Simulate (call|enquiry)$/, exact: false }).click()
  await page.getByRole('button', { name: 'Reply', exact: true }).click()
  await expect(page.locator('.session-state')).toContainText('Customer replied')
  await expect(page.locator('.customer-bubble')).toBeVisible()
})

test('reduced motion uses native scrolling and pauses the WebGL loop', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await expect(page.locator('.experience-shell')).toHaveAttribute('data-scroll-engine', 'native')
  await expect(page.locator('.three-device')).toBeAttached()
  if ((await page.locator('.three-device').getAttribute('data-ready')) === 'true') {
    await expect(page.locator('.three-device')).toHaveAttribute('data-motion', 'static')
  }
})
