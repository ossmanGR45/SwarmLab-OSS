import { readFile } from 'node:fs/promises'
import type { APIRequestContext, Page, WebSocketRoute } from '@playwright/test'
import { expect, test } from './localLab'

async function openRun(page: Page) {
  await page.getByRole('button', { name: 'Queue run', exact: true }).click()
  await page.getByRole('link', { name: 'Open laboratory' }).click()
  await expect(page.getByRole('heading', { name: 'Live laboratory' })).toBeVisible()
  const id = new URL(page.url()).searchParams.get('run')
  expect(id).toMatch(/^[0-9a-f]{32}$/)
  return '/api/runs/' + id
}

async function stored(request: APIRequestContext, url: string) {
  const response = await request.get(url)
  expect(response.ok(), url).toBe(true)
  return response.json()
}

test('inspects a live run, reconnects to its stream and cancels it durably', async ({ page, request, localLab }) => {
  let firstSocket: WebSocketRoute | undefined
  let connections = 0
  let resumedTick = -1
  await page.routeWebSocket(/\/ws\/runs\/[0-9a-f]{32}$/, socket => {
    connections += 1
    const connection = connections
    const server = socket.connectToServer()
    if (connection === 1) firstSocket = socket
    else server.onMessage(message => {
      const frame = JSON.parse(String(message))
      if (resumedTick < 0 && frame.snapshot && frame.run.status === 'running') {
        resumedTick = frame.run.lastCommittedTick ?? -1
      }
      socket.send(message)
    })
  })

  await page.goto(localLab)
  await page.getByLabel('Experiment name').fill('Live cancellation check')
  await page.getByLabel('Seed', { exact: true }).fill('201')
  await page.getByLabel('Policy', { exact: true }).selectOption('heuristic')
  await page.getByLabel('Grid width').fill('100')
  await page.getByLabel('Grid height').fill('100')
  await page.getByLabel('Population').fill('500')
  await page.getByLabel('Maximum ticks').fill('10000')
  await page.getByLabel('Snapshot interval (ticks)').fill('100')
  await page.getByRole('button', { name: 'Save experiment', exact: true }).click()
  const runPath = await openRun(page)
  const progress = page.getByRole('region', { name: 'Run progress' })
  await expect(progress).toContainText('Running')
  const inspector = page.getByRole('region', { name: 'Agent inspector' })
  await inspector.getByLabel('Agent', { exact: true }).selectOption('0')
  await expect(inspector.getByText('Cell (x, y)', { exact: true })).toBeVisible()
  await expect(page.getByLabel(/100 by 100 village view/)).toBeVisible()
  await page.getByRole('button', { name: 'Grid', exact: true }).click()
  await expect(page.getByLabel(/100 by 100 grid view/)).toBeVisible()
  const ticks = page.getByLabel('Committed ticks')
  await expect.poll(async () => Number(await ticks.getAttribute('value'))).toBeGreaterThan(0)

  if (!firstSocket) throw new Error('The lab did not open its live WebSocket.')
  await firstSocket.close({ code: 1011, reason: 'Verification disconnect' })
  await expect.poll(() => resumedTick).toBeGreaterThanOrEqual(0)
  await expect.poll(() => connections).toBeGreaterThanOrEqual(2)
  await expect.poll(async () => Number(await ticks.getAttribute('value'))).toBeGreaterThan(resumedTick)
  await expect(page.getByText('Reconnecting to the run stream.', { exact: false })).toHaveCount(0)

  await page.getByRole('button', { name: 'Cancel run' }).click()
  await expect(progress).toContainText('Cancelled')
  const terminal = await stored(request, localLab + runPath)
  expect(terminal).toMatchObject({ status: 'cancelled', terminalReason: 'user_cancelled' })
  expect(terminal.lastCommittedTick).toBeGreaterThanOrEqual(resumedTick)
  expect(terminal.lastCommittedTick).toBeLessThan(9999)
  await page.reload()
  await expect(progress).toContainText('Cancelled')
  expect(await stored(request, localLab + runPath)).toEqual(terminal)
  await page.getByRole('link', { name: 'View results' }).click()
  await expect(page.getByText('Partial coverage.', { exact: false })).toBeVisible()
})

test('reproduces a seeded run, downloads its results and compares the pair', async ({ page, request, localLab }) => {
  await page.goto(localLab)
  await page.getByRole('button', { name: 'Save Village example' }).click()
  const referencePath = await openRun(page)
  const progress = page.getByRole('region', { name: 'Run progress' })
  await expect(progress).toContainText('Completed')
  const reference = await stored(request, localLab + referencePath)
  expect(reference).toMatchObject({ status: 'completed', seed: '42', lastCommittedTick: 99 })
  const back = page.getByRole('link', { name: 'Back to experiment' })
  await expect(back).toHaveAttribute('href', '?experiment=' + reference.experimentId)
  await back.click()
  const candidatePath = await openRun(page)
  await expect(progress).toContainText('Completed')
  const candidate = await stored(request, localLab + candidatePath)
  expect(candidate.id).not.toBe(reference.id)
  expect(candidate).toMatchObject({
    status: 'completed', seed: reference.seed, lastCommittedTick: 99, configSha256: reference.configSha256,
  })

  const metricsPath = '/metrics?limit=200'
  const snapshotsPath = '/snapshots?limit=200'
  const [referenceMetrics, candidateMetrics, referenceSnapshots, candidateSnapshots] = await Promise.all([
    stored(request, localLab + referencePath + metricsPath),
    stored(request, localLab + candidatePath + metricsPath),
    stored(request, localLab + referencePath + snapshotsPath),
    stored(request, localLab + candidatePath + snapshotsPath),
  ])
  expect(referenceMetrics.items).toHaveLength(100)
  expect(referenceSnapshots.items).toHaveLength(101)
  expect(candidateMetrics.items).toEqual(referenceMetrics.items)
  expect(candidateSnapshots.items).toEqual(referenceSnapshots.items)
  const inspector = page.getByRole('region', { name: 'Agent inspector' })
  await inspector.getByLabel('Agent', { exact: true }).selectOption('8')
  await expect(inspector.getByText('Action at snapshot', { exact: true }).locator('..').locator('dd'))
    .not.toHaveText('Unavailable')

  await page.getByRole('link', { name: 'View results' }).click()
  await expect(page.getByRole('region', { name: 'Run coverage' })).toContainText('100 / 100')
  const [json] = await Promise.all([
    page.waitForEvent('download'), page.getByRole('button', { name: 'Download JSON' }).click(),
  ])
  expect(json.suggestedFilename()).toBe('swarmlab-' + candidate.id + '.json')
  const exported = JSON.parse(await readFile(await json.path(), 'utf8'))
  expect(exported.run.id).toBe(candidate.id)
  expect(exported.coverage).toMatchObject({ observedTicks: 100, snapshotCount: 101, partial: false })
  expect(exported.metrics).toEqual(candidateMetrics.items)
  expect(exported.experiment.config).not.toHaveProperty('seasonalRegrowth')
  expect(exported.metrics[0]).not.toHaveProperty('regrowth')

  const [csv] = await Promise.all([
    page.waitForEvent('download'), page.getByRole('button', { name: 'Download CSV' }).click(),
  ])
  expect(csv.suggestedFilename()).toBe('swarmlab-' + candidate.id + '.csv')
  const csvText = await readFile(await csv.path(), 'utf8')
  const rows = csvText.trimEnd().split(/\r?\n/)
  expect(rows[0]).toMatch(/^rowType,runId,/)
  expect(rows[0]).not.toContain('regrowth.')
  expect(rows[1]).toContain(exported.revision)
  expect(rows.slice(2)).toHaveLength(100)
  expect(rows.slice(2).every(row => row.startsWith('metric,' + candidate.id + ','))).toBe(true)

  await page.getByRole('link', { name: 'Add to comparison' }).click()
  await expect(page.getByRole('group', { name: 'Reference runs' }).getByRole('button', { name: /Remove Village example/ })).toBeVisible()
  await page.getByLabel('Add candidate run').selectOption(reference.id)
  await page.getByRole('button', { name: 'Add selected candidate run' }).click()
  await page.getByRole('button', { name: 'Compare', exact: true }).click()
  const pairs = page.getByRole('region', { name: 'Seed pairing details' })
  const pair = pairs.getByRole('row').filter({ hasText: '42' })
  await expect(pair.getByRole('cell').last()).toHaveText('0')
  await expect(page.getByText('1 of 1 selected seeds have comparable outcomes.')).toBeVisible()
})
