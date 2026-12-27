import { expect, test } from './localLab'

test('launches a matched pair and synchronizes decisions, playback and maps', async ({ page, localLab }) => {
  await page.goto(localLab)
  await page.getByRole('button', { name: 'Save Village example' }).click()
  await page.getByText('Run head-to-head', { exact: true }).click()
  await page.getByRole('button', { name: 'Run comparison' }).click()
  const comparison = page.getByRole('region', { name: 'Decision comparison' })
  await expect(comparison).toBeVisible({ timeout: 30000 })
  await expect(comparison.getByRole('img')).toHaveCount(2)
  const first = comparison.getByRole('button', { name: /First divergence/ })
  await expect(first).toContainText('Tick 0')
  await expect(comparison).toContainText('The recorded inputs match.')
  await comparison.getByRole('button', { name: 'Next difference' }).click()
  await comparison.getByRole('button', { name: 'Previous difference' }).click()
  const range = comparison.getByRole('slider')
  await range.press('ArrowRight')
  await expect(comparison.getByText('Map at tick 1', { exact: true })).toHaveCount(2)
  await comparison.getByRole('combobox', { name: 'Agent', exact: true }).selectOption('8')
  await comparison.getByRole('button', { name: 'Play', exact: true }).click()
  await expect(range).not.toHaveValue('1')
  await comparison.getByRole('button', { name: 'Pause' }).click()
  await first.click()
  await expect(range).toHaveValue('0')
  await page.setViewportSize({ width: 320, height: 800 })
  await expect(comparison.getByText('Map at tick 0', { exact: true })).toHaveCount(2)
  expect(await comparison.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
  await page.getByRole('button', { name: 'Outcomes' }).click()
  await expect(page.getByRole('button', { name: 'Compare', exact: true })).toBeEnabled()
})

test('describes sparse recordings across different seeds without a divergence claim', async ({ page, request, localLab }) => {
  async function record(seed: string, policy: string) {
    const exp = await (await request.post(localLab + '/api/experiments', { data: {
      name: 'Sparse ' + seed, config: { seed, policy, duration: 100, population: 10, snapshotEvery: 10 },
    } })).json()
    return (await (await request.post(localLab + '/api/experiments/' + exp.id + '/runs', {
      data: { trace: { agents: [0], start: 12, end: 30, stride: 2 } },
    })).json()).id
  }
  const a = await record('42', 'heuristic')
  const b = await record('43', 'random')
  await page.goto(localLab + '/?view=compare&mode=decisions&reference=' + a + '&candidate=' + b)
  const panel = page.getByRole('region', { name: 'Decision comparison' })
  await expect(panel).toContainText('Descriptive inspection only', { timeout: 30000 })
  await expect(panel.getByText(/First divergence/)).toHaveCount(0)
  await panel.getByRole('slider').press('Home')
  await expect(panel.getByText('Tick not recorded.')).toHaveCount(2)
  await panel.getByRole('slider').fill('12')
  await expect(panel.getByText('Held map from tick 9')).toHaveCount(2)
})
