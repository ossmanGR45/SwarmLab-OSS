// @vitest-environment jsdom

import { act } from 'react'
import { createRoot } from 'react-dom/client'
import type { Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import type { TickMetric } from './api'

const id = 'a'.repeat(32)
const revision = 'b'.repeat(64)
const measurement = { value: 8, numerator: 80, denominator: 10, undefinedReason: null }
const missing = { value: null, numerator: null, denominator: 0, undefinedReason: 'rewards_unavailable' }
const rows: TickMetric[] = [0, 1, 2].map((tick) => ({
  tick, survival: { ...measurement, value: 1 }, meanEnergy: measurement,
  medianWealth: 50, gini: 0, tradeFood: 0, tradeCredits: 0, foodRegenerated: 3, activeEventIds: [],
  resourceEfficiency: measurement, cumulativeReward: tick === 1 ? missing : measurement,
  survivorWealth: null,
}))

function exported(metrics: TickMetric[]) {
  return {
    schemaVersion: 1, revision, experiment: { name: 'Stored run fixture' },
    run: { id, status: 'cancelled', terminalReason: 'user_cancelled', seed: '18446744073709551615' },
    coverage: { targetTicks: 100, observedTicks: metrics.length, firstTick: metrics[0]?.tick ?? null,
      lastTick: metrics.at(-1)?.tick ?? null, snapshotCount: 1, partial: true },
  }
}

let root: Root

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  window.history.replaceState(null, '', `/?run=${id}&view=results`)
  document.body.innerHTML = '<div id="root"></div>'
  root = createRoot(document.getElementById('root')!)
})

afterEach(async () => {
  await act(async () => { root.unmount() })
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

function button(label: string) {
  return Array.from(document.querySelectorAll('button')).find((element) => element.textContent === label)!
}

test('charts stored ticks, leaves a gap for undefined values and preserves large integers', async () => {
  const raw = JSON.stringify({ items: rows, nextCursor: 'later' }).replaceAll('"medianWealth":50', '"medianWealth":9007199254740993')
  const fetch = vi.fn(async (url: string) => url.endsWith('/results') ? Response.json(exported(rows)) : new Response(raw))
  vi.stubGlobal('fetch', fetch)
  await act(async () => { root.render(<App />) })
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([`/api/runs/${id}/results`, `/api/runs/${id}/metrics?limit=3`])
  expect(document.body.textContent).toContain('3 / 100')
  expect(document.body.textContent).toContain('Partial coverage. Cancellation was applied.')
  expect(document.body.textContent).toContain('18446744073709551615')
  const select = document.querySelector<HTMLSelectElement>('#results-metric')!
  async function choose(metric: string) {
    select.value = Array.from(select.options).find((option) => option.text === metric)!.value
    await act(async () => { select.dispatchEvent(new Event('change', { bubbles: true })) })
  }
  await choose('Median wealth')
  expect(document.body.textContent).toContain('9007199254740993')
  await choose('Cumulative reward')
  expect(document.querySelector('path.plot-series')?.getAttribute('d')?.match(/M/g)).toHaveLength(2)
  expect(document.querySelector('path.plot-series')?.getAttribute('d')).not.toContain('L')
  const tick = document.querySelector<HTMLInputElement>('#results-tick')!
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(tick, '1')
    tick.dispatchEvent(new Event('input', { bubbles: true }))
  })
  expect(tick.getAttribute('aria-valuetext')).toBe('Tick 1')
  expect(document.body.textContent).toContain('Undefined (rewards unavailable)')
  expect(document.body.textContent).toContain('Denominator 0')
})

test('exports the displayed revision and refreshes after results change', async () => {
  const fetch = vi.fn(async (url: string) => {
    if (url.includes('&revision=')) return Response.json({
      error: { code: 'results_changed', message: 'Run results changed. Refresh results to download them.' },
    }, { status: 409 })
    return Response.json(exported([]))
  })
  vi.stubGlobal('fetch', fetch)
  await act(async () => { root.render(<App />) })
  expect(document.body.textContent).toContain('No measurements have been committed')
  await act(async () => { button('Download CSV').click() })
  expect(fetch.mock.calls[1][0]).toBe(`/api/runs/${id}/export?format=csv&revision=${revision}`)
  expect(document.querySelector('[role="alert"]')?.textContent).toContain('Run results changed.')
  await act(async () => { button('Refresh results').click() })
  expect(fetch.mock.calls[2][0]).toBe(`/api/runs/${id}/results`)
  expect(document.querySelector('[role="alert"]')).toBeNull()
})

test('reads only the captured prefix when additional metrics are available', async () => {
  const captured = Array.from({ length: 101 }, (_, tick) => ({ ...rows[0], tick }))
  const manifest = exported(captured)
  manifest.coverage.targetTicks = 150
  const runPath = `/api/runs/${id}`
  const fetch = vi.fn(async (url: string) => {
    if (url.endsWith('/results')) return Response.json(manifest)
    if (url.endsWith('limit=100')) return Response.json({ items: captured.slice(0, 100), nextCursor: 'page-2' })
    expect(url).toBe(`${runPath}/metrics?limit=1&cursor=page-2`)
    return Response.json({ items: captured.slice(100), nextCursor: 'more' })
  })
  vi.stubGlobal('fetch', fetch)
  await act(async () => { root.render(<App />) })
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    `${runPath}/results`, `${runPath}/metrics?limit=100`, `${runPath}/metrics?limit=1&cursor=page-2`,
  ])
  expect(document.querySelector('#results-tick')?.getAttribute('aria-valuetext')).toBe('Tick 100')
})
