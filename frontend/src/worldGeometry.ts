import type { ActionPose } from './recordedActions'
import { characterTile, drawVillageTerrain, stamp } from './villageArt'
import type { VillageArt } from './villageArt'
import type { AgentSnapshot, Policy, Snapshot } from './api'

export type Cell = readonly [number, number]
type Grid = { columns: number; rows: number }

export interface WorldFrame extends Grid {
  cell: number
  left: number
  top: number
}

export function worldFrame(width: number, height: number, columns: number, rows: number, margin = 0): WorldFrame {
  const cell = Math.min(width / (columns + 2 * margin), height / (rows + 2 * margin))
  return { cell, columns, rows, left: (width - columns * cell) / 2, top: (height - rows * cell) / 2 }
}

export function cellAt(frame: WorldFrame, x: number, y: number): Cell | null {
  if (frame.cell <= 0) return null
  const column = Math.floor((x - frame.left) / frame.cell)
  const row = Math.floor((y - frame.top) / frame.cell)
  return column >= 0 && column < frame.columns && row >= 0 && row < frame.rows ? [column, row] : null
}

export function marketCell(columns: number, rows: number): Cell {
  return [Math.floor(columns / 2), Math.floor(rows / 2)]
}

export function nextAgentAt(agents: AgentSnapshot[], cell: Cell, selected: number | null): number | null {
  const occupants = agents.filter(({ position }) => position[0] === cell[0] && position[1] === cell[1])
  if (!occupants.length) return null
  const previous = occupants.findIndex(({ id }) => id === selected)
  return occupants[(previous + 1) % occupants.length].id
}

export function markerPolicy(agent: AgentSnapshot, fallback: Policy): Policy {
  if (agent.policyType === 'random' || agent.policyType === 'heuristic' || agent.policyType === 'q_learning') {
    return agent.policyType
  }
  return fallback
}

function markAgent(ctx: CanvasRenderingContext2D, x: number, y: number, radius: number, shape: Policy, alive: boolean) {
  ctx.beginPath()
  if (!alive) {
    ctx.moveTo(x - radius, y - radius)
    ctx.lineTo(x + radius, y + radius)
    ctx.moveTo(x + radius, y - radius)
    ctx.lineTo(x - radius, y + radius)
    ctx.strokeStyle = '#f2f6fc'
    ctx.lineWidth = Math.max(1, radius / 3)
    ctx.stroke()
    return
  }
  switch (shape) {
    case 'random':
      ctx.arc(x, y, radius, 0, Math.PI * 2)
      ctx.fillStyle = '#e8edf4'
      break
    case 'heuristic':
      ctx.moveTo(x, y - radius)
      ctx.lineTo(x + radius, y + radius)
      ctx.lineTo(x - radius, y + radius)
      ctx.closePath()
      ctx.fillStyle = '#ffcc82'
      break
    case 'q_learning':
      ctx.moveTo(x, y - radius)
      ctx.lineTo(x + radius, y)
      ctx.lineTo(x, y + radius)
      ctx.lineTo(x - radius, y)
      ctx.closePath()
      ctx.fillStyle = '#a6ccff'
      break
  }
  ctx.fill()
  ctx.strokeStyle = '#131d2b'
  ctx.lineWidth = Math.min(1.4, radius * 0.35)
  ctx.stroke()
}

function drawGridTerrain(
  ctx: CanvasRenderingContext2D, frame: WorldFrame, snapshot: Snapshot,
) {
  const { left, top, columns, rows, cell } = frame
  ctx.fillStyle = '#202e40'
  ctx.fillRect(left, top, columns * cell, rows * cell)

  // World ruleset v1 caps patch stock at ten whole food units.
  ctx.fillStyle = '#79d9b0'
  for (const patch of snapshot.state.patches) {
    ctx.globalAlpha = 0.12 + 0.78 * Math.min(1, Math.max(0, patch.food / 10))
    ctx.fillRect(left + patch.x * cell, top + patch.y * cell, cell, cell)
  }
  ctx.globalAlpha = 1

  ctx.strokeStyle = '#627790'
  ctx.lineWidth = 0.6
  ctx.beginPath()
  for (let column = 0; column <= columns; column++) {
    ctx.moveTo(left + column * cell, top)
    ctx.lineTo(left + column * cell, top + rows * cell)
  }
  for (let row = 0; row <= rows; row++) {
    ctx.moveTo(left, top + row * cell)
    ctx.lineTo(left + columns * cell, top + row * cell)
  }
  ctx.stroke()

  const [mx, my] = marketCell(columns, rows)
  ctx.fillStyle = '#554432'
  ctx.fillRect(left + mx * cell, top + my * cell, cell, cell)
  ctx.strokeStyle = '#ffcc82'
  ctx.lineWidth = Math.max(1, cell * 0.1)
  ctx.strokeRect(left + (mx + 0.12) * cell, top + (my + 0.12) * cell, 0.76 * cell, 0.76 * cell)

}

export function drawWorld(
  ctx: CanvasRenderingContext2D, frame: WorldFrame, snapshot: Snapshot, policy: Policy,
  selected: number | null, village?: VillageArt, poses?: ReadonlyMap<number, ActionPose>, progress = 1,
) {
  const { cell, left, top, columns } = frame
  if (village) drawVillageTerrain(ctx, frame, snapshot, village, marketCell(columns, frame.rows))
  else drawGridTerrain(ctx, frame, snapshot)
  const cells = new Map<number, AgentSnapshot[]>()
  for (const agent of snapshot.state.agents) {
    const key = agent.position[1] * columns + agent.position[0]
    const group = cells.get(key)
    if (group) group.push(agent)
    else cells.set(key, [agent])
  }
  for (const occupants of cells.values()) {
    const chosen = occupants.find(({ id }) => id === selected)
    const representatives = occupants.slice(0, 4)
    if (chosen && !representatives.includes(chosen)) representatives[3] = chosen
    for (const [index, agent] of representatives.entries()) {
      const alone = occupants.length === 1
      const [x, y] = agent.position
      let cx = left + (x + (alone ? 0.5 : 0.28 + (index % 2) * 0.44)) * cell
      let cy = top + (y + (alone ? 0.5 : 0.28 + Math.floor(index / 2) * 0.44)) * cell
      if (village) {
        const size = cell * (alone ? 1 : 0.54)
        const pose = poses?.get(agent.id)
        const remaining = (1 - progress) * cell
        cx -= (pose?.walk?.[0] ?? 0) * remaining
        const stride = pose?.walk ? Math.sin(progress * Math.PI * 2) ** 2 * size * 0.08 : 0
        cy -= (pose?.walk?.[1] ?? 0) * remaining + stride
        ctx.globalAlpha = agent.alive ? 1 : 0.45
        stamp(ctx, village.sheet, characterTile(agent.id), cx - size / 2, cy - size / 2, size)
        ctx.globalAlpha = 1
        if (pose) {
          const lift = Math.sin(progress * Math.PI) * size * 0.08
          stamp(ctx, village.sheet, pose.tile, cx + size * 0.03, cy - size * 0.46 - lift, size * 0.43)
        }
      }
      if (!village || !agent.alive) {
        markAgent(ctx, cx, cy, Math.min(9, cell * (alone ? 0.31 : 0.19)), markerPolicy(agent, policy), agent.alive)
      }
    }
    if (chosen) {
      ctx.strokeStyle = '#fff'
      ctx.lineWidth = Math.max(1, cell * 0.09)
      ctx.strokeRect(left + (chosen.position[0] + 0.08) * cell, top + (chosen.position[1] + 0.08) * cell, 0.84 * cell, 0.84 * cell)
    }
  }
}
