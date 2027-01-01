import { test, expect } from '@playwright/test'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'
test('standalone download works without internet', async ({ page, context }) => {
  test.skip(!process.env.TEST_OFFLINE, 'Run after npm run offline')
  await context.setOffline(true)
  const external: string[] = []
  page.on('request', (req) => {
    if (/^https?:/.test(req.url())) external.push(req.url())
  })
  page.on('pageerror', (error) => console.error(error.message))
  await page.setViewportSize({ width: 1366, height: 880 })
  await page.goto(pathToFileURL(resolve('../output/LeadRelay.html')).href)
  await page.getByRole('button', { name: 'Demo studio' }).click()
  await page.getByRole('button', { name: 'My kitchen faucet is leaking.' }).click()
  await page.getByRole('button', { name: 'I’m upset' }).click()
  await expect(page.locator('.handoff')).toContainText('Priority')
  if (process.env.CAPTURE_PREVIEWS)
    await page.screenshot({ path: '../docs/assets/handoff.png', fullPage: true })
  await page.getByRole('button', { name: 'Settings' }).click()
  await expect(page.getByLabel('Business name')).toHaveValue('Oak & Field Plumbing')
  if (process.env.CAPTURE_PREVIEWS)
    await page.screenshot({ path: '../docs/assets/settings.png', fullPage: true })
  expect(external).toEqual([])
})
