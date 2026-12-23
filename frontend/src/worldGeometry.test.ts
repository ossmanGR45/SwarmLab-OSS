import { expect, test, vi } from 'vitest'
import type { AgentSnapshot, Snapshot } from './api'
import { actionTile, recordedPoses, tickJump } from './recordedActions'
import { bushTile, characterTile } from './villageArt'
import { cellAt, drawWorld, marketCell, nextAgentAt, worldFrame } from './worldGeometry'

function agent(id: number, position: [number, number], alive = true): AgentSnapshot {
  return { id, position, energy: 100, food: 2, foodCapacity: 10, money: 50, age: 2, policyType: null, actionCount: 2, alive }
}

test('fits rectangular grids and rejects clicks in the letterbox and outside edges', () => {
  const frame = worldFrame(300, 240, 20, 10)
  expect(frame).toEqual({ columns: 20, rows: 10, cell: 15, left: 0, top: 45 })
  expect(cellAt(frame, 0, 44.9)).toBeNull()
  expect(cellAt(frame, 0, 45)).toEqual([0, 0])
  expect(cellAt(frame, 299.9, 194.9)).toEqual([19, 9])
  expect(cellAt(frame, 300, 194)).toBeNull()
  expect(cellAt(frame, 15, 195)).toBeNull()
  expect(marketCell(21, 11)).toEqual([10, 5])
})

test('cycles agents that occupy the same cell', () => {
  const occupants = [agent(1, [1, 2]), agent(3, [1, 2]), agent(7, [2, 2])]
  expect(nextAgentAt(occupants, [1, 2], null)).toBe(1)
  expect(nextAgentAt(occupants, [1, 2], 1)).toBe(3)
  expect(nextAgentAt(occupants, [1, 2], 3)).toBe(1)
  expect(nextAgentAt(occupants, [0, 0], 1)).toBeNull()
})

test('renders the sampled patch and market cells with policy-specific marker geometry', () => {
  const ctx = {
    fillRect: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), closePath: vi.fn(),
    stroke: vi.fn(), strokeRect: vi.fn(), arc: vi.fn(), fill: vi.fn(),
  }
  const snapshot: Snapshot = {
    schemaVersion: 1, tick: 1, completedTicks: 2,
    state: {
      market: { food: 10, treasury: 20, jobs: 3 },
      patches: [{ x: 3, y: 4, food: 10 }],
      agents: [agent(0, [0, 0]), agent(1, [5, 2], false)],
    },
  }
  drawWorld(ctx as unknown as CanvasRenderingContext2D, worldFrame(200, 150, 20, 10), snapshot, 'heuristic', 1)
  expect(ctx.fillRect).toHaveBeenCalledWith(30, 65, 10, 10)
  expect(ctx.fillRect).toHaveBeenCalledWith(100, 75, 10, 10)
  expect(ctx.arc).not.toHaveBeenCalled()
  expect(ctx.closePath).toHaveBeenCalledOnce()
  expect(ctx.strokeRect).toHaveBeenCalledTimes(2)
})

test('paints village sprites in snapshot cells and keeps the cottage margin outside hit testing', () => {
  const sheet = {} as HTMLImageElement
  const ctx = {
    drawImage: vi.fn(), fillRect: vi.fn(), strokeRect: vi.fn(), save: vi.fn(),
    restore: vi.fn(), translate: vi.fn(), scale: vi.fn(),
  }
  const frame = worldFrame(220, 120, 20, 10, 1)
  const snapshot: Snapshot = {
    schemaVersion: 1, tick: 1, completedTicks: 2,
    state: {
      market: { food: 20, treasury: 15, jobs: 1 }, patches: [{ x: 3, y: 4, food: 5 }],
      agents: Array.from({ length: 5 }, (_, id) => agent(id, [3, 4])),
    },
  }
  drawWorld(ctx as unknown as CanvasRenderingContext2D, frame, snapshot, 'random', 4, { sheet, ground: null })
  expect(frame.cell).toBe(10)
  expect(cellAt(frame, 25, 5)).toBeNull()
  expect(cellAt(frame, 45, 55)).toEqual([3, 4])
  expect(ctx.drawImage).toHaveBeenCalledWith(sheet, 6 * 16, 0, 16, 16, 20, 0, 10, 10)
  expect(ctx.drawImage).toHaveBeenCalledWith(sheet, 5 * 16, 0, 16, 16, 110, 60, 10, 10)
  expect(ctx.drawImage).toHaveBeenCalledWith(sheet, 3 * 16, 0, 16, 16, 40, 50, 10, 10)
  const tile = characterTile(4)
  expect(ctx.drawImage.mock.calls.at(-1)?.slice(1, 3)).toEqual([tile % 16 * 16, Math.floor(tile / 16) * 16])
  expect(ctx.strokeRect).toHaveBeenCalledOnce()
})

test('maps increasing stock to four berry stages and gives each supported agent a distinct outfit', () => {
  expect(Array.from({ length: 11 }, (_, food) => bushTile(food))).toEqual([1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 4])
  expect(new Set(Array.from({ length: 500 }, (_, id) => characterTile(id))).size).toBe(500)
})

function actionFrame(tick: number, position: [number, number], action: string): Snapshot {
  return { schemaVersion: 1, tick, completedTicks: tick + 1,
    state: { agents: [agent(7, position)], market: { food: 0, treasury: 0, jobs: 0 }, patches: [] },
    agentActions: [{ agentId: 7, action, reward: 0 }],
  }
}

test.each([
  ['move_north', 528, 0, -1], ['move_east', 529, 1, 0],
  ['move_south', 530, 0, 1], ['move_west', 531, -1, 0],
] as const)('walks only on a matching forward recorded %s', (action, tile, dx, dy) => {
  const previous = actionFrame(10, [2, 2], 'wait')
  const next = actionFrame(11, [2 + dx, 2 + dy], action)
  expect(recordedPoses(next, previous).get(7)).toEqual({ tile, walk: [dx, dy] })
  expect(recordedPoses(next, { ...previous, completedTicks: 6, tick: 5 }).get(7)?.walk).toBeUndefined()
  expect(recordedPoses(next, actionFrame(10, [2 + dx, 2 + dy], 'wait')).get(7)?.walk).toBeUndefined()
  expect(recordedPoses(next, actionFrame(12, [2, 2], 'wait')).get(7)?.walk).toBeUndefined()
})

test('uses only the selected tick’s executed actions and preserves unknown and legacy records', () => {
  const actions = ['harvest', 'eat', 'work', 'buy', 'sell', 'rest', 'wait']
  for (const [i, action] of actions.entries()) {
    const sample = actionFrame(5, [1, 2], action)
    expect(recordedPoses(sample, null).get(7)).toEqual({ tile: 532 + i, walk: undefined })
  }
  const sample = actionFrame(5, [1, 2], 'unknown')
  expect(actionTile('unknown')).toBeUndefined()
  for (const records of [sample.agentActions, null, undefined, [], [{ agentId: 8, action: 'eat', reward: 1 }]]) {
    expect(recordedPoses({ ...sample, agentActions: records }, null).size).toBe(0)
  }
  expect(tickJump(null, sample)).toBeNull()
  expect(tickJump(actionFrame(4, [0, 0], 'wait'), sample)).toBeNull()
  expect(tickJump(actionFrame(9, [0, 0], 'wait'), sample)).toBe('Tick jump: 9 → 5')
})

test('interpolates the sprite only for supported walks and leaves the recorded action visible at rest', () => {
  const sheet = {} as HTMLImageElement
  const ctx = { drawImage: vi.fn(), fillRect: vi.fn(), save: vi.fn(), restore: vi.fn(), translate: vi.fn(), scale: vi.fn() }
  const previous = actionFrame(8, [1, 2], 'rest')
  const next = actionFrame(9, [2, 2], 'move_east')
  function paint(origin: Snapshot, progress: number) {
    ctx.drawImage.mockClear()
    drawWorld(ctx as unknown as CanvasRenderingContext2D, worldFrame(100, 100, 10, 10), next,
      'random', null, { sheet, ground: null }, recordedPoses(next, origin), progress)
    const [sprite, badge] = ctx.drawImage.mock.calls.slice(-2)
    expect(badge.slice(1, 3)).toEqual([16, 528])
    return sprite[5]
  }
  expect(paint(previous, 0)).toBe(10)
  expect(paint(previous, 0.5)).toBe(15)
  expect(paint(previous, 1)).toBe(20)
  expect(paint(actionFrame(3, [1, 2], 'wait'), 0)).toBe(20)

  // An agent can execute a move and die during metabolism in the same tick.
  const marks = { beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), stroke: vi.fn() }
  Object.assign(ctx, marks)
  next.state.agents[0].alive = false
  expect(paint(previous, 0.5)).toBe(15)
  const radius = 10 * 0.31
  expect(marks.moveTo).toHaveBeenCalledWith(20 - radius, 25 - radius)
})
