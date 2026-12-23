import { expect, test } from './localLab'

test('opens Experiments from an old Learn URL and keeps navigation usable at 320px', async ({ page, localLab }) => {
  await page.setViewportSize({ width: 320, height: 840 })
  await page.goto(localLab + '/?view=learn&lesson=travel')

  const main = page.getByRole('main')
  const navigation = page.getByRole('navigation', { name: 'Main navigation' })
  await expect(main.getByRole('heading', { name: 'New experiment' })).toBeVisible()
  await expect(navigation.getByRole('link')).toHaveText(['Experiments', 'Laboratory', 'Compare runs', 'Settings'])
  await expect(navigation.getByRole('link', { name: 'Experiments' })).toHaveAttribute('aria-current', 'page')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to workspace' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#workspace')).toBeFocused()
  await expect(main.getByRole('complementary', { name: 'World dimensions' })).toContainText('20 × 20')
  await main.getByLabel('Grid width').fill('9')
  await expect(main.getByText('Enter valid grid dimensions')).toBeVisible()
  await main.getByLabel('Grid width').fill('40')
  await expect(main.getByRole('complementary', { name: 'World dimensions' })).toContainText('40 × 20')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)

  for (const destination of ['Laboratory', 'Compare runs', 'Settings']) {
    const link = navigation.getByRole('link', { name: destination, exact: true })
    await link.press('Enter')
    await expect(link).toHaveAttribute('aria-current', 'page')
    await expect(main.getByRole('heading', { name: destination, exact: true })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  }
})

test('opens a versioned travel run through experiment history and shows committed results', async ({ page, request, localLab }) => {
  const experiment = await request.post(localLab + '/api/experiments', {
    data: {
      name: 'Seasonal travel study',
      config: {
        worldRulesetVersion: 3, seasonalRegrowth: true, movementEnergyCost: 4,
        seed: '42', policy: 'heuristic', width: 12, height: 12, population: 10, duration: 100,
      },
    },
  })
  expect(experiment.status()).toBe(201)
  const { id } = await experiment.json()
  await page.goto(localLab + '/?experiment=' + id)
  await expect(page.getByText('4 energy per move')).toBeVisible()
  await page.getByRole('button', { name: 'Queue run' }).click()
  const history = page.getByRole('region', { name: 'Run history' })
  await history.getByRole('link', { name: /^Laboratory for/ }).click()
  await expect(page.getByRole('region', { name: 'Run progress' })).toContainText('Completed')
  await expect(page.getByRole('img', { name: /12 by 12 village view/ })).toBeVisible()
  await page.getByRole('link', { name: 'View results' }).click()
  await expect(page.getByRole('region', { name: 'Run coverage' })).toContainText('Completed')
  const runId = new URL(page.url()).searchParams.get('run')
  const exported = await request.get(localLab + '/api/runs/' + runId + '/export?format=json')
  expect(exported.ok()).toBe(true)
  const { metrics } = await exported.json()
  expect(metrics[0].regrowth).toHaveProperty('westStock')
})
