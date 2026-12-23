import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { expect, test } from './localLab'

test('inspects the verified decisions without starting a run', async ({ localLab, page }) => {
  await page.goto(localLab)
  await page.getByRole('link', { name: /Decision Replay/ }).click()
  await expect(page).toHaveURL(/view=decision-replay/)
  const inspector = page.getByRole('region', { name: 'Decision inspector' })
  const slider = page.getByRole('slider')
  await expect(slider).toHaveValue('34')
  await expect(inspector).toContainText('Q-table row 35')
  await expect(inspector.getByRole('row', { name: /Rest/ })).toContainText('0.1196')
  await expect(inspector.getByRole('row', { name: /Eat/ })).toContainText('0.0000')
  await slider.press('ArrowLeft')
  await expect(inspector).toContainText('Food 0 → 1')
  await expect(inspector.getByRole('row', { name: /Harvest/ })).toContainText('Chosen')
  await page.getByText('Observation and outcome').click()
  await expect(inspector).toContainText('Harvest → Harvest')
  await page.getByRole('button', { name: /Last decision/ }).click()
  await expect(inspector).toContainText('Energy 1 → 0')
  await expect(inspector).toContainText('Rest · Died')
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(inspector).toContainText('No decision was made')
  await expect(inspector.getByRole('table')).toHaveCount(0)
  await inspector.getByRole('button', { name: 'Show last decision' }).click()
  await expect(slider).toHaveValue('52')
  await inspector.getByRole('combobox').selectOption('1')
  await page.getByRole('button', { name: 'Grid' }).click()
  await expect(page.getByRole('img', { name: /grid view/ })).toBeVisible()
  await expect(inspector.getByRole('combobox')).toHaveValue('1')
  await page.getByRole('button', { name: /33 · Harvest/ }).click()
  await expect(inspector.getByRole('combobox')).toHaveValue('6')
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect(slider).not.toHaveValue('33')
  await page.getByRole('button', { name: 'Pause' }).click()
  await slider.press('End')
  await expect(page.getByText(/0 of 10 alive after tick 72/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Next' })).toBeDisabled()
  await slider.press('Home')
  await expect(page.getByRole('button', { name: 'Previous' })).toBeDisabled()
  await expect(page.getByText(/11557885522336586308/)).toBeVisible()
})

test('opens the standalone example offline at phone and desktop widths', async ({ page, context }) => {
  await context.setOffline(true)
  const requests: string[] = []
  page.on('request', r => requests.push(r.url()))
  const url = pathToFileURL(resolve('../artifacts/SwarmLab-Decision-Replay.html')).href
  await page.goto(url)
  await expect(page.getByRole('heading', { name: 'Decision Replay' })).toBeVisible()
  await expect(page.locator('.world-art-status')).toHaveCount(0)
  await expect.poll(() => page.locator('canvas').evaluate(canvas => {
    if (!(canvas instanceof HTMLCanvasElement)) throw new Error('Expected the Village canvas')
    const context = canvas.getContext('2d')
    return context?.getImageData(canvas.width / 2, canvas.height / 2, 1, 1).data[3]
  })).toBe(255)
  await page.getByText(/Study and verification/).click()
  await page.getByText('Observation and outcome').click()
  for (const width of [320, 810, 1440]) {
    await page.setViewportSize({ width, height: 850 })
    await page.getByRole('button', { name: /33 · Harvest/ }).click()
    await page.getByRole('button', { name: 'Next' }).click()
    await expect(page.getByText('Energy 19 → 18')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
  expect(requests).toEqual([url])
})
