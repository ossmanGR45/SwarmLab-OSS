// Run against the built frontend and a disposable loopback API. Creates two real
// runs per scenario. Set CHROME_PATH to the Chrome/Chromium executable.
// node benchmarks/village-renderer.mjs http://127.0.0.1:4173 [village|stress]
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { once } from 'node:events'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { arch, cpus, platform, release, tmpdir, totalmem } from 'node:os'
import { join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

const base = new URL(process.argv[2] ?? 'http://127.0.0.1:4173')
assert(base.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname), 'Use a loopback server')
assert(process.env.CHROME_PATH, 'Set CHROME_PATH to an installed Chrome/Chromium executable')
const scenarios = {
  village: { width: 12, height: 12, population: 10, duration: 100 },
  stress: { width: 100, height: 100, population: 500, duration: 255 },
}
const names = process.argv[3] ? [process.argv[3]] : Object.keys(scenarios)
assert(names.every(name => Object.hasOwn(scenarios, name)), 'Expected village or stress')
const output = resolve('artifacts', 'renderer-benchmark', String(Date.now()))
await mkdir(output, { recursive: true })

async function waitFor(check, label, timeout = 30_000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    const result = await check()
    if (result) return result
    await delay(75)
  }
  throw Error('Timed out waiting for ' + label)
}

async function api(path, body) {
  const options = { signal: AbortSignal.timeout(20_000) }
  if (body !== undefined) Object.assign(options, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  const res = await fetch(new URL('/api' + path, base), options)
  if (!res.ok) throw Error(res.status + ': ' + await res.text())
  return res.json()
}

async function runExperiment(experimentId) {
  const { id } = await api('/experiments/' + experimentId + '/runs', {})
  await waitFor(async () => {
    const run = await api('/runs/' + id)
    if (['failed', 'cancelled'].includes(run.status)) throw Error(JSON.stringify(run))
    return run.status === 'completed'
  }, 'worker ' + id, 600_000)
  return id
}

// Digest all snapshots in tick order outside the measured browser. Keep one
// response page at a time, plus the most recent crowded cell for a pointer test.
async function recording(id) {
  const hash = createHash('sha256')
  const actions = {}
  const pages = []
  let count = 0, cursor, finalCrowd
  do {
    const params = new URLSearchParams({ limit: '8' })
    if (cursor) params.set('cursor', cursor)
    const url = new URL('/api/runs/' + id + '/snapshots?' + params, base)
    const res = await fetch(url, { signal: AbortSignal.timeout(20_000) })
    assert.equal(res.status, 200)
    const bytes = await res.arrayBuffer()
    const page = JSON.parse(new TextDecoder().decode(bytes))
    assert(page.items.length > 0 && page.items.length <= 8 && bytes.byteLength <= 2 * 1024 * 1024)
    pages.push({ items: page.items.length, bytes: bytes.byteLength })
    for (const frame of page.items) {
      assert.equal(frame.completedTicks, count++)
      hash.update(JSON.stringify(frame) + '\n')
      for (const entry of frame.agentActions ?? []) actions[entry.action] = (actions[entry.action] ?? 0) + 1
    }
    cursor = page.nextCursor
    if (!cursor) {
      const agents = page.items.at(-1).state.agents
      const groups = new Map()
      for (const { id, position } of agents) {
        const key = position.join(',')
        if (!groups.has(key)) groups.set(key, { position, ids: [] })
        groups.get(key).ids.push(id)
      }
      finalCrowd = [...groups.values()].find(g => g.ids.length > 1)
    }
  } while (cursor)
  return { digest: hash.digest('hex'), count, pages, actions, finalCrowd }
}

async function browserSession(profile) {
  const chrome = spawn(process.env.CHROME_PATH, [
    '--headless', '--disable-background-networking', '--no-first-run',
    '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
    '--user-data-dir=' + profile, 'about:blank',
  ], { windowsHide: true, stdio: 'ignore' })
  const chromeClosed = new Promise(resolve => chrome.once('close', resolve))
  let startupError
  chrome.on('error', error => { startupError = error })
  try {
    const port = await waitFor(async () => {
      if (startupError) throw startupError
      if (chrome.exitCode !== null) throw Error('Chrome exited during startup')
      const file = await readFile(join(profile, 'DevToolsActivePort'), 'utf8').catch(() => '')
      return Number(file.split('\n')[0])
    }, 'Chrome debugging port')
    const targets = await (await fetch('http://127.0.0.1:' + port + '/json/list', { signal: AbortSignal.timeout(20_000) })).json()
    const socket = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl)
    await once(socket, 'open', { signal: AbortSignal.timeout(20_000) })
    const pending = new Map()
    let sequence = 0, pageRequests = 0
    socket.addEventListener('close', () => {
      for (const target of pending.values()) {
        clearTimeout(target.timer)
        target.reject(Error('Chrome debugging connection closed'))
      }
      pending.clear()
    })
    socket.addEventListener('message', ({ data }) => {
      const response = JSON.parse(data)
      if (response.method === 'Network.requestWillBeSent') {
        const url = new URL(response.params.request.url)
        if (url.pathname.endsWith('/snapshots')) {
          pageRequests++
          if (url.searchParams.get('limit') !== '8') pageRequests = NaN
        }
      }
      const target = pending.get(response.id)
      if (!target) return
      clearTimeout(target.timer)
      pending.delete(response.id)
      if (response.error) target.reject(Error(response.error.message))
      else target.resolve(response.result)
    })
    function command(method, params = {}) {
      return new Promise((resolve, reject) => {
        if (socket.readyState !== WebSocket.OPEN) {
          reject(Error('Chrome debugging connection is unavailable'))
          return
        }
        const id = ++sequence
        const timer = setTimeout(() => {
          pending.delete(id)
          reject(Error('Timed out waiting for Chrome ' + method))
        }, 20_000)
        pending.set(id, { resolve, reject, timer })
        socket.send(JSON.stringify({ id, method, params }))
      })
    }
    async function evaluate(expression) {
      const { result, exceptionDetails } = await command('Runtime.evaluate', {
        expression, returnByValue: true, awaitPromise: true,
      })
      if (exceptionDetails) throw Error(result.description ?? exceptionDetails.text)
      return result.value
    }
    return { chrome, chromeClosed, socket, command, evaluate, requests: () => pageRequests }
  } catch (error) {
    chrome.kill()
    await chromeClosed
    throw error
  }
}

// Time only synchronous rAF callbacks that clear the world canvas. This excludes
// raster/compositor completion. Allocate timing storage before the heap baseline.
function instrument() {
  const times = new Float64Array(16_384)
  const nativeRaf = window.requestAnimationFrame.bind(window)
  const nativeClear = CanvasRenderingContext2D.prototype.clearRect
  let paints = false
  const probe = window.rendererProbe = { active: false, count: 0, times, ticks: new Set() }
  CanvasRenderingContext2D.prototype.clearRect = function (...args) {
    if (this.canvas.classList.contains('live-canvas')) paints = true
    return nativeClear.apply(this, args)
  }
  window.requestAnimationFrame = callback => nativeRaf(timestamp => {
    paints = false
    const start = performance.now()
    callback(timestamp)
    const elapsed = performance.now() - start
    if (paints && probe.active) {
      times[probe.count++] = elapsed
      const tick = document.querySelector('.lab-panel-heading .hint')?.textContent
      if (tick) probe.ticks.add(tick)
    }
  })
}

async function measure(browser, id, name, view, stored) {
  const { command, evaluate } = browser
  await command('Page.navigate', { url: new URL('/?run=' + id, base).href })
  await waitFor(() => evaluate('!!document.querySelector(".live-canvas") && !document.querySelector(".world-art-status")'), 'ready canvas')
  async function click(label) {
    assert(await evaluate(`(() => {
      const b = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === ${JSON.stringify(label)})
      if (!b || b.disabled) return false
      b.click()
      return true
    })()`), label)
  }
  await click(view)
  await evaluate(`(() => {
    const s = document.querySelector('.playback-controls select')
    s.value = '4'
    s.dispatchEvent(new Event('change', { bubbles: true }))
  })()`)
  await delay(300)
  await command('HeapProfiler.collectGarbage')
  const heap = async () => (await command('Runtime.getHeapUsage')).usedSize
  const baseline = await heap()
  const samples = [baseline]
  const requestsBefore = browser.requests()
  await evaluate('window.rendererProbe.active = true')
  await click('Play')
  await waitFor(async () => {
    samples.push(await heap())
    if (await evaluate("document.querySelector('.world-panel [role=status]')?.textContent === 'At the latest recorded snapshot.'")) return true
    await delay(175) // waitFor adds 75 ms between polls
  }, name + ' ' + view + ' playback', 240_000)
  await evaluate('window.rendererProbe.active = false')
  await command('HeapProfiler.collectGarbage')
  const retainedAtEnd = await heap()
  const requestCount = browser.requests() - requestsBefore
  await click('Return to live')
  await delay(300)
  await command('HeapProfiler.collectGarbage')
  const retainedLive = await heap()
  const probe = await evaluate(`(() => {
    const p = window.rendererProbe
    return { ticks: [...p.ticks], count: p.count, draws: Array.from(p.times.slice(0,p.count)) }
  })()`)
  assert.equal(probe.count, probe.draws.length, 'timing buffer overflow')
  assert.equal(probe.ticks.length, stored.count, 'some committed samples were never painted')
  assert(requestCount >= stored.pages.length && requestCount <= stored.pages.length + 1, 'unexpected page fetch count')
  const sorted = [...probe.draws].sort((a, b) => a - b)
  const quantile = fraction => sorted[Math.ceil(sorted.length * fraction) - 1]
  const metrics = {
    view, drawnSnapshots: probe.ticks.length, drawCallbacks: probe.count,
    p50Ms: quantile(0.5), p95Ms: quantile(0.95), heapSamples: samples.length, baseline,
    sampledPeakDelta: Math.max(...samples) - baseline, retainedAtEndDelta: retainedAtEnd - baseline,
    retainedAfterLiveDelta: retainedLive - baseline, pageRequests: requestCount,
  }
  console.log(name, JSON.stringify(metrics))
  await writeFile(join(output, name + '-' + view + '.json'), JSON.stringify({ metrics, heapBytes: samples, drawMs: probe.draws }))
  return metrics
}

async function cycle(browser, crowd, config) {
  if (!crowd) return null
  const selected = []
  for (const view of ['Grid', 'Village']) {
    const id = await browser.evaluate(`(async () => {
      [...document.querySelectorAll('.world-switch button')].find(b => b.textContent === '${view}').click()
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))
      const canvas = document.querySelector('.live-canvas'), box = canvas.getBoundingClientRect()
      const pad = ${view === 'Village' ? 2 : 0}
      const cell = Math.min(box.width / (${config.width} + pad), box.height / (${config.height} + pad))
      const x = (box.width - ${config.width} * cell)/2 + (${crowd.position[0]} + 0.5)*cell
      const y = (box.height - ${config.height} * cell)/2 + (${crowd.position[1]} + 0.5)*cell
      canvas.dispatchEvent(new MouseEvent('click', {bubbles:true, clientX:box.left+x, clientY:box.top+y}))
      await new Promise(r => requestAnimationFrame(r))
      return Number(document.querySelector('#inspected-agent').value)
    })()`)
    selected.push(id)
  }
  assert.deepEqual(selected, crowd.ids.slice(0, 2))
  return { position: crowd.position, selected }
}

const profile = await mkdtemp(join(tmpdir(), 'swarmlab-benchmark-'))
let browser
try {
  browser = await browserSession(profile)
  const { command } = browser
  await command('Page.enable')
  await command('Network.enable')
  await command('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await command('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'no-preference' }] })
  await command('Page.addScriptToEvaluateOnNewDocument', { source: '(' + instrument.toString() + ')()' })
  const host = { node: process.version, os: platform() + ' ' + release(), arch: arch(), cpu: cpus()[0].model,
    logicalCpus: cpus().length, ramBytes: totalmem(), browser: (await command('Browser.getVersion')).product }
  for (const name of names) {
    const config = {
      ...scenarios[name], schemaVersion: 1, worldRulesetVersion: 1, eventRulesetVersion: 1,
      policy: 'heuristic', seed: '42', snapshotEvery: 1, events: [],
      energyCap: 100, initialEnergy: 100, initialMoney: 50,
    }
    const experiment = await api('/experiments', { name: 'Renderer benchmark ' + name, config })
    const id = await runExperiment(experiment.id)
    const stored = await recording(id)
    assert.equal(stored.count, config.duration + 1)
    if (name === 'village') {
      for (const action of ['harvest', 'eat', 'rest']) assert(stored.actions[action] > 0, 'missing ' + action)
      assert(stored.finalCrowd, 'expected a shared cell')
    }
    const metrics = []
    for (const view of ['Village', 'Grid']) metrics.push(await measure(browser, id, name, view, stored))
    const crowdedCell = await cycle(browser, stored.finalCrowd, config)
    const after = await recording(id)
    const replica = await runExperiment(experiment.id)
    const repeat = await recording(replica)
    assert.equal(after.digest, stored.digest)
    assert.equal(repeat.digest, stored.digest)
    await writeFile(join(output, name + '.json'), JSON.stringify({ host, config: experiment.config, id, replica,
      digest: stored.digest, actions: stored.actions, pages: stored.pages, crowdedCell, metrics }, null, 2))
    console.log(name, 'verified', id, replica, stored.digest, output)
  }
} finally {
  if (browser) {
    browser.socket.close()
    browser.chrome.kill()
    await browser.chromeClosed
  }
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
}
