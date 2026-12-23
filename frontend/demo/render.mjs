// Run from frontend after npm run build:replay. Requires a local FFmpeg with libx264.
import { chromium } from '@playwright/test'
import { strict as assert } from 'node:assert'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { gunzipSync } from 'node:zlib'
import { compose } from './scenes.mjs'

const folder = '../artifacts/launch'
await mkdir(folder, { recursive: true })
const replay = JSON.parse(await readFile('src/decisionReplay.json', 'utf8'))
const raw = gunzipSync(await readFile('../research/evaluation-v1/raw.jsonl.gz'))
const cases = raw.toString().trim().split('\n').slice(1).map(line => JSON.parse(line))
assert.equal(cases.length, 240)
const curves = {}
const survivors = {}
for (const policy of ['heuristic', 'frozen', 'untrained']) {
  const runs = cases.filter(r => r.condition === policy && r.scenario === 'scarcity')
  assert.equal(new Set(runs.map(r => r.seed)).size, 30)
  const counts = Array(101).fill(0)
  for (const r of runs) {
    const control = cases.find(c => c.scenario === 'control' && c.seed === r.seed && c.condition === policy)
    const alive = run => run.metrics.map(m => m.survival.numerator)
    assert.deepEqual(alive(r), alive(control))
    assert.equal(r.status, 'completed')
    assert.equal(r.configuration.population, 10)
    assert.ok(r.metrics.length === 100 || r.coverage.terminal_reason === 'extinction')
    if (policy === 'frozen') assert.equal(r.table_sha256, replay.table)
    counts[0] += 10
    for (const m of r.metrics) counts[m.tick + 1] += m.survival.numerator
  }
  curves[policy] = counts
  survivors[policy] = runs.map(r => r.coverage.horizon_survival.numerator)
}
assert.deepEqual(Object.values(curves).map(series => series[100]), [292, 0, 0])
const encoder = await readFile('../backend/src/swarmlab/simulation/q_learning.py', 'utf8')
assert.ok(encoder.includes('energy = bisect_left((25, 50, 75), agent.energy)'))

const captions = [
  [0, 'Agent 6 died with food in its inventory.', 'Why didn’t it eat?'],
  [4, 'Rewind to tick 33.', 'It harvested one unit of food.'],
  [8, 'Eating was legal. The trained policy', 'ranked resting higher.'],
  [13, 'Energy fell from 19 to 1. All 19 choices', 'used the same Q-table row.'],
  [18, 'Rest gave it one energy. Each tick cost two.', 'At tick 52, it ran out.'],
  [22, 'Training helped agents last longer.', 'After 100 ticks, both Q-learning groups were extinct.'],
  [28, 'Fixed rules kept 292 of 300 agents alive.', 'Survival was identical without the food shock.'],
  [33, 'Would you change the energy buckets?', 'Open Decision Replay and inspect row 35.'],
]
const duration = 39
const fps = 24
const stamp = n => '00:00:' + String(n).padStart(2, '0') + ',000'
const srt = captions.map(([start, ...lines], i) =>
  [i + 1, stamp(start) + ' --> ' + stamp(captions[i + 1]?.[0] ?? duration), ...lines, ''].join('\n')).join('\n')
await writeFile(folder + '/agent-6.srt', srt)
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH })
try {
  const page = await browser.newPage({ offline: true, reducedMotion: 'reduce', viewport: { width: 1260, height: 1200 } })
  await page.goto(pathToFileURL(resolve('../artifacts/SwarmLab-Decision-Replay.html')).href)
  await page.locator('canvas').waitFor()
  await page.locator('.world-art-status').waitFor({ state: 'detached' })
  const screenshot = await page.locator('.replay-layout').screenshot()
  // Use actual Village frames. Set an integer cell size for sharp pixel art.
  await page.addStyleTag({ content: '.live-canvas { width:768px !important; height:832px !important }' })
  const maps = await page.evaluate(async () => {
    const slider = document.querySelector('input[type=range]')
    const canvas = document.querySelector('canvas')
    const images = {}
    for (let tick = 30; tick <= 52; tick++) {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(slider, tick)
      slider.dispatchEvent(new Event('input', { bubbles: true }))
      for (let n = 0; n < 3; n++) await new Promise(requestAnimationFrame)
      if (canvas.width !== 768 || !document.querySelector('.replay-inspector .hint').textContent.includes('Tick ' + tick + ' ·')) {
        throw Error('Unexpected frame at ' + tick)
      }
      images[tick] = canvas.toDataURL()
    }
    return images
  })
  const stage = await browser.newPage({ offline: true })
  await stage.evaluate(compose, {
    maps, frames: replay.frames, curves, survivors, captions, duration,
    screen: 'data:image/png;base64,' + screenshot.toString('base64'),
    atlas: 'data:image/png;base64,' + (await readFile('art/village.png')).toString('base64'),
  })
  const draw = async t => Buffer.from(await stage.evaluate(t => window.draw(t), t), 'base64')
  await writeFile(folder + '/cover.png', await draw(-1))
  for (const [start] of captions) await writeFile(folder + '/' + start + '.png', await draw(start + 2.6))
  if (!process.argv.includes('--preview')) {
    const encoder = spawn(process.env.FFMPEG || 'ffmpeg', [
      '-v', 'error', '-y', '-f', 'image2pipe', '-framerate', String(fps), '-i', 'pipe:0',
      '-an', '-vcodec', 'libx264', '-threads', '4', '-crf', '16', '-preset', 'fast',
      '-pix_fmt', 'yuv420p', '-movflags', '+faststart', folder + '/agent-6.mp4',
    ], { stdio: ['pipe', 'inherit', 'inherit'] })
    const exit = once(encoder, 'close')
    for (let i = 0; i < duration * fps; i++) {
      if (!encoder.stdin.write(await draw(i / fps))) await once(encoder.stdin, 'drain')
    }
    encoder.stdin.end()
    assert.equal((await exit)[0], 0)
  }
} finally {
  await browser.close()
}
