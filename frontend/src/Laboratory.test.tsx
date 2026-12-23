// @vitest-environment jsdom

import { act } from 'react'
import { createRoot } from 'react-dom/client'
import type { Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import type { Experiment, RunSummary, Snapshot } from './api'
import { defaults } from './experimentForm'
import { latestRun, parseFrame } from './runStream'

const id = 'a'.repeat(32)
const experimentId = 'b'.repeat(32)
const experiment: Experiment = {
  id: experimentId, name: 'Live fixture', configSha256: '0'.repeat(64),
  config: { ...defaults, seed: '42', schemaVersion: 1, worldRulesetVersion: 1, eventRulesetVersion: 1, policy: 'heuristic', events: [] },
}
const running: RunSummary = {
  id, experimentId, seed: '42', status: 'running', mode: 'baseline_evaluation',
  lastCommittedTick: 4, targetTicks: 1000, terminalReason: null,
}
const cancelled: RunSummary = { ...running, lastCommittedTick: 12, status: 'cancelled', terminalReason: 'user_cancelled' }

function snapshot(tick: number): Snapshot {
  return {
    schemaVersion: 1, tick, completedTicks: tick + 1,
    state: {
      market: { food: tick, treasury: 100, jobs: 3 }, patches: [{ x: 2, y: 1, food: 5 }],
      agents: [{ id: 2, position: [2, 1], energy: 83, food: 2, foodCapacity: 10, money: 32, age: 5, alive: true, actionCount: 5, policyType: null }],
    },
    agentActions: [{ agentId: 2, action: 'move_east', reward: 0.875 }],
  }
}

function frame(type: string, run: RunSummary, sample: Snapshot | null, sequence = 1) {
  return JSON.stringify({ schemaVersion: 1, runId: id, type, sequence, run, snapshot: sample })
}

class TestSocket {
  static CLOSING = 2
  static sockets: TestSocket[] = []
  readyState = 1
  private ended = false
  onmessage: ((event: MessageEvent) => void) | null = null
  onclose: (() => void) | null = null

  constructor(readonly url: string) { TestSocket.sockets.push(this) }

  message(data: string) { this.onmessage?.(new MessageEvent('message', { data })) }

  close() {
    if (this.ended) return
    this.ended = true
    this.readyState = 3
    this.onclose?.()
  }
}

let root: Root

async function mount(read: (url: string, options?: RequestInit) => Promise<Response>) {
  vi.stubGlobal('fetch', vi.fn(read))
  await act(async () => { root.render(<App />) })
}

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('WebSocket', TestSocket)
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  vi.useFakeTimers()
  TestSocket.sockets = []
  window.history.replaceState(null, '', `/?run=${id}`)
  document.body.innerHTML = '<div id="root"></div>'
  root = createRoot(document.getElementById('root')!)
})

afterEach(async () => {
  await act(async () => { root.unmount() })
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

test('presents committed actions after reconnect and confirms cancellation from the API', async () => {
  let cancelRequests = 0
  let reply!: (response: Response) => void
  await mount(async (url, options) => {
    if (url === `/api/runs/${id}/cancel`) {
      expect(options?.method).toBe('POST')
      cancelRequests++
      return new Promise<Response>((resolve) => { reply = resolve })
    }
    return Response.json(url.includes('/experiments/') ? experiment : running)
  })
  const first = TestSocket.sockets[0]
  expect(first.url).toMatch(new RegExp(`/ws/runs/${id}$`))
  expect(document.body.textContent).toContain('Waiting for a committed snapshot.')
  await act(async () => { first.message(frame('status', running, snapshot(4))) })
  const picker = document.querySelector<HTMLSelectElement>('#inspected-agent')!
  await act(async () => {
    picker.focus()
    picker.value = '2'
    picker.dispatchEvent(new Event('change', { bubbles: true }))
  })
  expect(document.activeElement).toBe(picker)
  expect(document.body.textContent).toContain('move east')
  expect(document.body.textContent).toContain('0.875')

  await act(async () => { first.close() })
  expect(document.body.textContent).toContain('Reconnecting')
  expect(document.body.textContent).toContain('Sampled at tick 4')
  await act(async () => { await vi.advanceTimersByTimeAsync(500) })
  const second = TestSocket.sockets[1]
  await act(async () => { second.message(frame('status', { ...running, lastCommittedTick: 11 }, snapshot(11))) })
  expect(document.body.textContent).toContain('Sampled at tick 11')
  expect(picker.value).toBe('2')

  const button = document.querySelector<HTMLButtonElement>('.button.danger')!
  await act(async () => { button.click(); button.click() })
  expect(cancelRequests).toBe(1)
  expect(document.body.textContent).toContain('Cancelling…')
  expect(document.body.textContent).not.toContain('Cancellation was applied.')
  await act(async () => { reply(Response.json(cancelled)) })
  expect(document.body.textContent).toContain('Cancellation was applied.')
  await act(async () => { second.message(frame('terminal', cancelled, null, 2)) })
  await act(async () => { await vi.advanceTimersByTimeAsync(20_000) })
  expect(TestSocket.sockets).toHaveLength(2)
})

test('opens a completed run and renders a legacy snapshot without invented observations', async () => {
  const completed: RunSummary = { ...running, status: 'completed', terminalReason: 'time_limit', targetTicks: 1000, lastCommittedTick: 999 }
  await mount(async (url) => Response.json(url.includes('/experiments/') ? experiment : completed))
  const { agentActions, ...legacy } = snapshot(999)
  expect(agentActions).toHaveLength(1)
  await act(async () => { TestSocket.sockets[0].message(frame('terminal', completed, legacy)) })
  expect(document.body.textContent).toContain('Completed')
  expect(document.body.textContent).toContain('Sampled at tick 999')
  expect(document.querySelector('.button.danger')).toBeNull()
  const picker = document.querySelector<HTMLSelectElement>('#inspected-agent')!
  await act(async () => { picker.value = '2'; picker.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(document.body.textContent).toContain('Action at snapshotUnavailable')
  expect(document.body.textContent).toContain('Reward at snapshotUnavailable')
})

test('trusts a terminal stream frame when the cancel response is lost', async () => {
  let reject!: (error: Error) => void
  await mount(async (url, options) => {
    if (url.endsWith('/cancel')) {
      expect(options?.signal).toBeInstanceOf(AbortSignal)
      return new Promise<Response>((_, fail) => { reject = fail })
    }
    return Response.json(url.includes('/experiments/') ? experiment : running)
  })
  const socket = TestSocket.sockets[0]
  await act(async () => { socket.message(frame('status', running, snapshot(4))) })
  await act(async () => { document.querySelector<HTMLButtonElement>('.button.danger')!.click() })
  await act(async () => { socket.message(frame('terminal', cancelled, snapshot(12), 2)) })
  await act(async () => { reject(new Error('Connection dropped')) })
  expect(document.body.textContent).toContain('Cancellation was applied.')
  expect(document.body.textContent).not.toContain('Could not confirm cancellation')
})

test('bounds reconnect attempts and allows a manual reconnect after an outage', async () => {
  await mount(async (url) => Response.json(url.includes('/experiments/') ? experiment : running))
  for (const delay of [500, 1000, 2000, 4000]) {
    await act(async () => {
      TestSocket.sockets.at(-1)?.close()
      await vi.advanceTimersByTimeAsync(delay)
    })
  }
  await act(async () => { TestSocket.sockets.at(-1)?.close(); await vi.advanceTimersByTimeAsync(30_000) })
  expect(TestSocket.sockets).toHaveLength(5)
  const reconnect = document.querySelector<HTMLButtonElement>('[role="alert"] button')!
  expect(reconnect.textContent).toBe('Reconnect')
  await act(async () => { reconnect.click() })
  expect(TestSocket.sockets).toHaveLength(6)
})

test('ignores stale run progress and rejects snapshots beyond the committed tick', () => {
  expect(latestRun(cancelled, running)).toBe(cancelled)
  expect(() => parseFrame(frame('status', running, snapshot(7)), id)).toThrow('invalid update')
})

test('keeps selection and cycles a crowded cell across Village and Grid', async () => {
  await mount(async (url) => Response.json(url.includes('/experiments/') ? experiment : running))
  const sample = snapshot(4)
  sample.state.agents.push({ ...sample.state.agents[0], id: 3 })
  await act(async () => { TestSocket.sockets[0].message(frame('status', running, sample)) })
  const canvas = document.querySelector('canvas')!
  const picker = document.querySelector<HTMLSelectElement>('#inspected-agent')!
  vi.spyOn(canvas, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 220, 220))
  const buttons = document.querySelectorAll<HTMLButtonElement>('[aria-label="World view"] button')
  const [village, grid] = buttons
  const click = async (x: number, y: number) => act(async () => {
    canvas.dispatchEvent(new MouseEvent('click', { clientX: x, clientY: y, bubbles: true }))
  })
  expect(village.getAttribute('aria-pressed')).toBe('true')
  await click(35, 25)
  expect(picker.value).toBe('2')
  await act(async () => { grid.click() })
  expect(grid.getAttribute('aria-pressed')).toBe('true')
  expect(picker.value).toBe('2')
  await click(27, 16)
  expect(picker.value).toBe('3')
  await act(async () => { village.click() })
  await click(25, 5)
  expect(picker.value).toBe('3')
  await click(35, 25)
  expect(picker.value).toBe('2')
})

function playbackButton(label: string) {
  return Array.from(document.querySelectorAll<HTMLButtonElement>('[aria-label="Recorded playback"] button'))
    .find(button => button.textContent === label)!
}

async function press(label: string) {
  await act(async () => playbackButton(label).click())
}

test('holds one frame across views as the run advances, steps across REST pages and returns to live', async () => {
  const pages: string[] = []
  const samples = [snapshot(1), snapshot(4), snapshot(9), snapshot(12)]
  for (const item of samples) item.state.agents[0].energy = 100 - item.completedTicks
  await mount(async url => {
    if (!url.includes('/snapshots?')) return Response.json(url.includes('/experiments/') ? experiment : running)
    const cursor = new URL(url, window.location.origin).searchParams.get('cursor')
    pages.push(cursor ?? 'first')
    return Response.json(cursor ? { items: samples.slice(2), nextCursor: null }
      : { items: samples.slice(0, 2), nextCursor: 'page/2' })
  })
  const socket = TestSocket.sockets[0]
  await act(async () => socket.message(frame('status', running, samples[1])))
  const picker = document.querySelector<HTMLSelectElement>('#inspected-agent')!
  await act(async () => { picker.value = '2'; picker.dispatchEvent(new Event('change', { bubbles: true })) })
  await press('Pause')
  await act(async () => socket.message(frame('progress', { ...running, lastCommittedTick: 12 }, samples[3], 2)))
  await act(async () => document.querySelectorAll<HTMLButtonElement>('[aria-label="World view"] button')[1].click())
  expect(document.body.textContent).toContain('13 / 1,000 ticks')
  expect(document.body.textContent).toContain('Sampled at tick 4')
  expect(document.body.textContent).toContain('Energy95')
  await press('Next')
  expect(pages).toEqual(['first', 'page/2'])
  expect(document.body.textContent).toContain('Sampled at tick 9')
  expect(document.body.textContent).toContain('Energy90')
  expect(document.body.textContent).toContain('Tick jump: 4 → 9')
  expect(document.querySelector<HTMLElement>('.recorded-action-icon')?.style.backgroundPosition).toBe('-16px -528px')
  await press('Previous')
  expect(document.body.textContent).toContain('Sampled at tick 4')
  await press('Return to live')
  expect(document.body.textContent).toContain('Sampled at tick 12')
  expect(document.body.textContent).toContain('Energy87')
  expect(picker.value).toBe('2')
})

test('replays a reopened completed run from its initial snapshot at the selected speed', async () => {
  const initial = { ...snapshot(-1), tick: null }
  const completed: RunSummary = { ...running, lastCommittedTick: 12, status: 'completed', terminalReason: 'time_limit' }
  await mount(async url => Response.json(url.includes('/snapshots?') ?
    { items: [initial, snapshot(4), snapshot(12)], nextCursor: null }
    : url.includes('/experiments/') ? experiment : completed))
  await act(async () => TestSocket.sockets[0].message(frame('terminal', completed, snapshot(12))))
  await press('Play')
  expect(document.body.textContent).toContain('Initial snapshot')
  const speed = document.querySelector<HTMLSelectElement>('[aria-label="Recorded playback"] select')!
  await act(async () => { speed.value = '4'; speed.dispatchEvent(new Event('change', { bubbles: true })) })
  await act(async () => { await vi.advanceTimersByTimeAsync(249) })
  expect(document.body.textContent).toContain('Initial snapshot')
  await act(async () => { await vi.advanceTimersByTimeAsync(1) })
  expect(document.body.textContent).toContain('Sampled at tick 4')
  await press('Pause')
  await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
  expect(document.body.textContent).toContain('Sampled at tick 4')
  await press('Play')
  await act(async () => { await vi.advanceTimersByTimeAsync(250) })
  expect(document.body.textContent).toContain('Sampled at tick 12')
  await act(async () => { await vi.advanceTimersByTimeAsync(250) })
  expect(document.body.textContent).toContain('At the latest recorded snapshot.')
})

test('ignores a delayed page after returning to live', async () => {
  let reply!: (response: Response) => void
  await mount(async url => url.includes('/snapshots?') ? new Promise<Response>(resolve => { reply = resolve })
    : Response.json(url.includes('/experiments/') ? experiment : running))
  await act(async () => TestSocket.sockets[0].message(frame('status', running, snapshot(4))))
  await press('Play')
  await press('Return to live')
  await act(async () => reply(Response.json({ items: [snapshot(1)], nextCursor: null })))
  expect(document.body.textContent).toContain('Sampled at tick 4')
  expect(playbackButton('Return to live').disabled).toBe(true)
})

test('resumes a REST frame ahead of the stream and replays after reaching the recorded end', async () => {
  const history = [snapshot(4), snapshot(9), snapshot(12)]
  await mount(async url => Response.json(url.includes('/snapshots?') ? { items: history, nextCursor: null } :
    url.includes('/experiments/') ? experiment : running))
  await act(async () => TestSocket.sockets[0].message(frame('status', running, snapshot(4))))
  await press('Next')
  expect(document.body.textContent).toContain('Sampled at tick 9')
  await press('Play')
  await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
  expect(document.body.textContent).toContain('Sampled at tick 12')
  await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
  expect(document.body.textContent).toContain('At the latest recorded snapshot.')
  await press('Play')
  expect(document.body.textContent).toContain('Sampled at tick 4')
})
