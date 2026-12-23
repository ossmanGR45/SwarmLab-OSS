// @vitest-environment jsdom

import { act } from 'react'
import { createRoot } from 'react-dom/client'
import type { Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import type { ComparisonResult, ComparisonRun, RunCatalogEntry } from './api'

const referenceId = '1'.repeat(32)
const candidateId = '2'.repeat(32)

const reference: ComparisonRun = {
  id: referenceId, seed: '42', experimentName: 'Random fixture', policy: 'random', mode: 'baseline_evaluation',
  checkpointSha256: null, configSha256: 'a'.repeat(64), status: 'completed', terminalReason: 'time_limit',
  targetTicks: 100, observedTicks: 100, values: [1, 0.9, 0.4],
  outcome: { value: 0.4, source: 'observed', undefinedReason: null },
}
const candidate: ComparisonRun = {
  ...reference, id: candidateId, experimentName: 'Heuristic fixture', policy: 'heuristic', status: 'cancelled',
  terminalReason: 'user_cancelled', observedTicks: 51, values: [1, 0.8, null],
  outcome: { value: null, source: 'unavailable', undefinedReason: 'tick_unobserved' },
}
const result: ComparisonResult = {
  schemaVersion: 1, metric: 'survival', tick: 99, plotTicks: [0, 50, 99],
  reference: { runs: [reference], summary: { count: 1, median: 0.4, minimum: 0.4, maximum: 0.4 } },
  candidate: { runs: [candidate], summary: { count: 0, median: null, minimum: null, maximum: null } },
  pairs: [{ seed: '42', status: 'outcome_unavailable', difference: null }],
  differenceSummary: { count: 0, median: null, minimum: null, maximum: null },
}

let root: Root

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  window.history.replaceState(null, '', `/?view=compare&reference=${referenceId}`)
  document.body.innerHTML = '<div id="root"></div>'
  root = createRoot(document.getElementById('root')!)
})

afterEach(async () => {
  await act(async () => { root.unmount() })
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

function choice(run: ComparisonRun, ordinal: number): RunCatalogEntry {
  return {
    id: run.id, experimentName: run.experimentName, seed: run.seed,
    policy: run.policy, status: run.status, ordinal, createdAt: '2026-12-15T00:00:00Z',
  }
}

const entries = [choice(candidate, 2), choice(reference, 1)]

function mockApi(response: () => Response, catalog = entries) {
  const compare = vi.fn<(options?: RequestInit) => Response>(response)
  vi.stubGlobal('fetch', async (url: string, options?: RequestInit) => {
    if (url === '/api/runs') return Response.json({ items: catalog, nextCursor: null })
    if (url === `/api/runs/${referenceId}/catalog-entry`) return Response.json(entries[1])
    if (url === '/api/comparisons') return compare(options)
    throw new Error('Unexpected request ' + url)
  })
  return compare
}

async function choose(side: 'reference' | 'candidate', id: string) {
  const picker = document.querySelector<HTMLSelectElement>('#comparison-' + side)!
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(picker, id)
    picker.dispatchEvent(new Event('change', { bubbles: true }))
  })
  const button = document.querySelector<HTMLButtonElement>(`button[aria-label="Add selected ${side} run"]`)!
  await act(async () => { button.click() })
}

test('compares from a preselected result and shows the partial pair honestly', async () => {
  const compare = mockApi(() => Response.json(result), [entries[0]])
  await act(async () => { root.render(<App />) })
  expect(document.querySelector('.comparison-selected')?.textContent).toContain('Random fixture')
  expect(document.querySelector(`#comparison-reference option[value="${referenceId}"]`)).toBeNull()
  await choose('candidate', candidateId)
  await act(async () => { document.querySelector('form')!.requestSubmit() })
  expect(JSON.parse(String(compare.mock.calls[0][0]?.body))).toEqual({
    referenceRunIds: [referenceId], candidateRunIds: [candidateId], metric: 'survival',
  })
  expect(document.body.textContent).toContain('51 / 100 ticks')
  expect(document.body.textContent).toContain('An outcome is unavailable at this tick')
  expect(document.body.textContent).toContain('Only descriptive group results are available.')
  expect(document.querySelectorAll('path.comparison-line')).toHaveLength(2)
  expect(document.querySelector('path.candidate')?.getAttribute('d')?.match(/L/g)).toHaveLength(1)
})

test('excludes a linked run from both pickers and restores it for selection when removed', async () => {
  window.history.replaceState(null, '', `/?view=compare&reference=${referenceId}&candidate=${referenceId}`)
  const compare = mockApi(() => Response.json({
    error: { code: 'incompatible_comparison', message: 'A selected run has an unsupported world ruleset version.' },
  }, { status: 409 }))
  await act(async () => { root.render(<App />) })
  for (const side of ['reference', 'candidate']) {
    const option = document.querySelector<HTMLOptionElement>(`#comparison-${side} option[value="${referenceId}"]`)!
    expect(option.disabled).toBe(true)
  }
  await choose('candidate', referenceId)
  await act(async () => { document.querySelector('form')!.requestSubmit() })
  expect(compare).not.toHaveBeenCalled()

  const remove = document.querySelector<HTMLButtonElement>('.comparison-selected button')!
  await act(async () => { remove.click() })
  expect(document.activeElement?.tagName).toBe('FIELDSET')
  expect(document.querySelector<HTMLOptionElement>(`#comparison-candidate option[value="${referenceId}"]`)?.disabled).toBe(false)
  await choose('reference', referenceId)
  await choose('candidate', candidateId)
  await act(async () => { document.querySelector('form')!.requestSubmit() })
  expect(document.querySelector('[role="alert"]')?.textContent).toContain('unsupported world ruleset version')
})
