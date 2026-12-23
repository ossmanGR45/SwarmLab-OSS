// @vitest-environment jsdom

import { act } from 'react'
import { createRoot } from 'react-dom/client'
import type { Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import type { Experiment, ExperimentDraft, StartRun } from './api'
import { defaults, maxEvents, maxSeed } from './experimentForm'

const experimentId = 'a'.repeat(32)
const checkpointId = 'b'.repeat(32)
const rejectedId = 'c'.repeat(32)
const runId = 'd'.repeat(32)
let root: Root

function fixture(policy: Experiment['config']['policy'] = 'heuristic'): Experiment {
  return {
    id: experimentId, configSha256: '0'.repeat(64), name: 'Scarcity study',
    config: { ...defaults, schemaVersion: 1, worldRulesetVersion: 1, eventRulesetVersion: 1,
      seed: maxSeed, policy, events: [] },
  }
}

function control<T extends HTMLInputElement | HTMLSelectElement>(name: string) {
  const element = document.querySelector<T>(`[name="${name}"]`)
  if (!element) throw new Error(`No control named ${name}`)
  return element
}

function button(label: string) {
  const result = [...document.querySelectorAll('button')].find((item) => {
    const copy = item.cloneNode(true) as HTMLButtonElement
    copy.querySelectorAll('[aria-hidden="true"]').forEach((icon) => icon.remove())
    return (item.getAttribute('aria-label') ?? copy.textContent.trim()).startsWith(label)
  })
  if (!result) throw new Error(`No button named ${label}`)
  return result
}

function choose(name: string, value: string) {
  const select = control<HTMLSelectElement>(name)
  select.value = value
  select.dispatchEvent(new Event('change', { bubbles: true }))
}

function json(value: unknown, status = 200) {
  return Response.json(value, { status })
}

function page(items: unknown[], nextCursor: string | null = null) {
  return json({ schemaVersion: 1, items, nextCursor })
}

function requestBody<T>(options: RequestInit | undefined) {
  return JSON.parse(String(options?.body)) as T
}

async function mount(fetcher: (url: string, options?: RequestInit) => Promise<Response>) {
  vi.stubGlobal('fetch', vi.fn(fetcher))
  await act(async () => { root.render(<App />) })
}

beforeEach(() => {
  window.history.replaceState(null, '', '?')
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  document.body.innerHTML = '<div id="root"></div>'
  root = createRoot(document.getElementById('root')!)
})

afterEach(async () => {
  await act(async () => { root.unmount() })
  vi.unstubAllGlobals()
})

test('Settings displays the service limits after retrying an API failure', async () => {
  const original = window.location.href
  window.history.replaceState(null, '', '?view=settings')
  let requests = 0
  try {
    await mount(async (url) => {
      expect(url).toBe('/api/settings/limits')
      requests += 1
      if (requests === 1) return json({ error: { code: 'unavailable', message: 'Service unavailable' } }, 503)
      return json({
        schemaVersion: 1, activeWorkers: 1, queuedRuns: 7, workerTimeoutSeconds: 600,
        snapshotsPerRun: 9, snapshotBytes: 524288, snapshotBytesPerRun: 4718592,
        snapshotPageBytes: 2097152, checkpointBytes: 8388608, subscribers: 8, updatesPerSecond: 4,
        streamFrameBytes: 1048576, exportsInFlight: 2, exportBytes: 50331648,
        comparisonsInFlight: 2, comparisonBytes: 8388608,
      })
    })
    expect(document.querySelector('[role=alert]')?.textContent).toBe('Service unavailable')
    await act(async () => { button('Retry').click() })
    expect(document.querySelector('[aria-current=page]')?.textContent).toBe('Settings')
    expect(document.body.textContent).toContain('Queued runs7')
    expect(document.body.textContent).toContain('Snapshot payload per run4.5 MiB')
    expect(document.querySelector('[role=alert]')).toBeNull()
  } finally {
    window.history.replaceState(null, '', original)
  }
})

test('distinguishes a loading library from an empty library', async () => {
  let resolve!: (value: Response) => void
  const pending = new Promise<Response>((reply) => { resolve = reply })
  await mount(() => pending)
  expect(document.body.textContent).toContain('Loading experiments…')
  expect(document.body.textContent).not.toContain('Your saved experiments will appear here.')
  await act(async () => { resolve(page([])) })
  expect(document.body.textContent).toContain('Your saved experiments will appear here.')
  expect(document.body.textContent).not.toContain('Loading experiments…')
})

test('publishes the complete event form and exact seed, reopens the saved config, then queues a baseline run', async () => {
  let stored: Experiment | undefined
  const calls: string[] = []
  await mount(async (url, options) => {
    calls.push(url)
    if (url === '/api/experiments' && options?.method === 'POST') {
      const draft = requestBody<ExperimentDraft>(options)
      stored = { ...fixture(), ...draft }
      return json(stored, 201)
    }
    if (url === `/api/experiments/${experimentId}`) return json(stored)
    if (url === `/api/experiments/${experimentId}/runs`) {
      expect(requestBody<StartRun>(options)).toEqual({ mode: 'baseline_evaluation' })
      return json({ id: runId }, 202)
    }
    return page(stored ? [stored] : [])
  })
  control('name').value = 'Scarcity study'
  control('config.seed').value = maxSeed
  for (let index = 0; index < 4; index += 1) {
    await act(async () => { button('Add event').click() })
  }
  await act(async () => {
    choose('config.events.1.kind', 'localized_shortage')
    choose('config.events.2.kind', 'economic_crisis')
    choose('config.events.3.kind', 'recovery')
  })
  control('config.events.1.region.xMax').value = '9'
  control('config.events.2.market.jobs.numerator').value = '0'
  await act(async () => { button('Save experiment').click() })
  expect(stored?.config.events).toMatchObject([
    { kind: 'scarcity', regeneration: { numerator: 1, denominator: 2 } },
    { kind: 'localized_shortage', region: { xMin: 0, xMax: 9, yMin: 0, yMax: 5 } },
    { kind: 'economic_crisis', market: { jobs: { numerator: 0, denominator: 1 } } },
    { kind: 'recovery', regeneration: { numerator: 2, denominator: 1 } },
  ])
  expect(stored?.config.seed).toBe(maxSeed)
  expect(calls).toContain(`/api/experiments/${experimentId}`)
  expect(document.querySelector('#workspace')?.textContent).toContain(maxSeed)
  expect(document.querySelector('.experiment-list button')?.textContent).toContain('Scarcity study')
  await act(async () => { button('Queue run').click() })
  expect(document.querySelector('.notice.success')?.textContent).toContain(runId)
  expect(document.querySelector('.run-receipt a')?.getAttribute('href')).toBe(`?run=${runId}`)
})

test('uses browser size constraints and routes API field and relationship errors to controls', async () => {
  let submitted = 0
  await mount(async (_url, options) => {
    if (options?.method !== 'POST') return page([])
    submitted += 1
    return json({ error: { code: 'invalid_request', message: 'Request validation failed.', fields: [
      { field: 'body.config.initialMoney', code: 'greater_than_equal', message: null },
      { field: 'body.config', code: 'invalid_scenario', message: 'initial_energy must be an integer from 1 to energy_cap' },
    ] } }, 422)
  })
  control('name').value = 'Invalid scenario'
  control('config.width').value = '9'
  expect(control('config.width').validity.rangeUnderflow).toBe(true)
  await act(async () => { button('Save experiment').click() })
  expect(submitted).toBe(0)
  control('config.width').value = '20'
  control('config.energyCap').value = '60'
  await act(async () => { button('Save experiment').click() })
  expect(submitted).toBe(1)
  expect(control('config.initialMoney').getAttribute('aria-invalid')).toBe('true')
  expect(control('config.initialEnergy').getAttribute('aria-invalid')).toBe('true')
  expect(document.activeElement).toBe(control('config.initialMoney'))
  expect(document.querySelector('[role="alert"]')?.textContent).toContain('initial_energy')
})

test('moves keyboard focus to a new event and returns it after removal', async () => {
  await mount(async () => page([]))
  await act(async () => { button('Add event').click() })
  expect(document.activeElement).toBe(control('config.events.0.kind'))
  await act(async () => {
    for (let count = 1; count < maxEvents; count += 1) button('Add event').click()
  })
  expect(button('Add event').disabled).toBe(true)
  expect(document.activeElement).toBe(control(`config.events.${maxEvents - 1}.kind`))
  await act(async () => { button('Remove event 1').click() })
  expect(control('config.events.0.eventId').value).toBe('event-2')
  expect(document.activeElement).toBe(button('Add event'))
})

test('filters paged checkpoint choices, sends the selected opaque ID and explains a rejected reference', async () => {
  const experiment = fixture('q_learning')
  const sent: StartRun[] = []
  await mount(async (url, options) => {
    if (url === '/api/experiments') return page([experiment])
    if (url === `/api/experiments/${experimentId}`) return json(experiment)
    if (url === '/api/checkpoints') {
      return page([{ id: rejectedId, population: 10, versions: { worldRuleset: 1 } }], 'opaque+cursor')
    }
    if (url === '/api/checkpoints?cursor=opaque%2Bcursor') {
      return page([{ id: checkpointId, population: 50, versions: { worldRuleset: 1 } }])
    }
    sent.push(requestBody<StartRun>(options))
    if (sent.length === 1) {
      return json({ error: { code: 'incompatible_checkpoint', message: 'run seed overlaps checkpoint training or tuning', fields: [] } }, 409)
    }
    if (sent.length === 2) {
      return json({ error: { code: 'not_found', message: 'checkpoint not found', fields: [] } }, 404)
    }
    return json({ id: runId }, 202)
  })
  await act(async () => { button('Scarcity study').click() })
  await act(async () => { button('Load more checkpoints').click() })
  const checkpoint = control<HTMLSelectElement>('checkpointId')
  expect([...checkpoint.options].map((option) => option.value)).toEqual(['', checkpointId])
  await act(async () => { choose('checkpointId', checkpointId) })
  await act(async () => { button('Queue run').click() })
  expect(sent[0]).toEqual({ mode: 'frozen_evaluation', checkpointId })
  expect(document.getElementById('checkpointId-error')?.textContent).toContain('seed overlaps')
  expect(document.activeElement).toBe(checkpoint)
  await act(async () => { button('Queue run').click() })
  expect(document.getElementById('checkpointId-error')?.textContent).toBe('checkpoint not found')
  await act(async () => { choose('mode', 'online_adaptation') })
  control('epsilon').value = '0.25'
  await act(async () => { button('Queue run').click() })
  expect(sent[2]).toEqual({ mode: 'online_adaptation', checkpointId, epsilon: 0.25 })
  expect(document.body.textContent).toContain(runId)
})

test('opts into the fixed Village example through the standard save and run workflow', async () => {
  let stored: Experiment | undefined
  const sent: ExperimentDraft[] = []
  await mount(async (url, options) => {
    if (url === '/api/experiments' && options?.method === 'POST') {
      const draft = requestBody<ExperimentDraft>(options)
      sent.push(draft)
      stored = { ...fixture(), ...draft }
      return json(stored, 201)
    }
    if (url === `/api/experiments/${experimentId}`) return json(stored)
    if (url === `/api/experiments/${experimentId}/runs`) {
      expect(requestBody<StartRun>(options)).toEqual({ mode: 'baseline_evaluation' })
      return json({ id: runId }, 202)
    }
    return page([])
  })
  expect(sent).toEqual([])
  expect(control('config.snapshotEvery').value).toBe(String(defaults.snapshotEvery))
  control('name').value = 'Unrelated draft'
  await act(async () => { button('Save Village example').click() })
  expect(sent).toEqual([{
    name: 'Village example',
    config: {
      schemaVersion: 1, worldRulesetVersion: 1, eventRulesetVersion: 1,
      width: 12, height: 12, population: 10, duration: 100, snapshotEvery: 1,
      energyCap: 100, initialEnergy: 100, initialMoney: 50,
      seed: '42', policy: 'heuristic', events: [],
    },
  }])
  await act(async () => { button('Queue run').click() })
  expect(document.querySelector('.run-receipt a')?.getAttribute('href')).toBe(`?run=${runId}`)
})
