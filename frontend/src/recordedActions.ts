import type { Snapshot } from './api'
import type { Cell } from './worldGeometry'

const actions = [
  'move_north', 'move_east', 'move_south', 'move_west',
  'harvest', 'eat', 'work', 'buy', 'sell', 'rest', 'wait',
]
const directions: Cell[] = [[0, -1], [1, 0], [0, 1], [-1, 0]]

export function actionTile(action: string) {
  const index = actions.indexOf(action)
  return index === -1 ? undefined : 528 + index
}

export interface ActionPose {
  tile: number
  walk?: Cell
}

export function recordedPoses(frame: Snapshot, previous: Snapshot | null) {
  const poses = new Map<number, ActionPose>()
  if (frame.tick === null || !frame.agentActions?.length) return poses
  const consecutive = previous && previous.completedTicks + 1 === frame.completedTicks
  const origins = new Map(consecutive ? previous.state.agents.map(agent => [agent.id, agent.position]) : [])
  const records = new Map(frame.agentActions.map(record => [record.agentId, record.action]))
  for (const agent of frame.state.agents) {
    const action = records.get(agent.id)
    if (action === undefined) continue
    const tile = actionTile(action)
    if (tile === undefined) continue
    const delta = directions[actions.indexOf(action)]
    const from = origins.get(agent.id)
    const walk = from && delta && from[0] + delta[0] === agent.position[0]
      && from[1] + delta[1] === agent.position[1] ? delta : undefined
    poses.set(agent.id, { tile, walk })
  }
  return poses
}

export function tickJump(previous: Snapshot | null, frame: Snapshot | null) {
  if (!previous || !frame || Math.abs(frame.completedTicks - previous.completedTicks) <= 1) return null
  return `Tick jump: ${previous.tick ?? 'initial'} → ${frame.tick ?? 'initial'}`
}
