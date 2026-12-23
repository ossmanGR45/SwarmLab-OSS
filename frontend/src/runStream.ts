import type { RunStatus, RunSummary, Snapshot } from './api'

export const statusNames: Record<RunStatus, string> = {
  queued: 'Queued', running: 'Running', completed: 'Completed', failed: 'Failed', cancelled: 'Cancelled',
}

const reasons: Record<string, string> = {
  time_limit: 'The run reached its tick limit.',
  extinction: 'All agents died.',
  user_cancelled: 'Cancellation was applied.',
  server_restarted: 'The server restarted while this run was active or queued.',
  server_shutdown: 'The server stopped while this run was active.',
  worker_timeout: 'The worker reached its execution deadline.',
  worker_exited: 'The worker exited before the run ended.',
  snapshot_budget_exceeded: 'The run reached its stored snapshot limit.',
  worker_failed: 'The worker could not finish the run.',
}

export function stopDescription(reason: string) {
  return reasons[reason] ?? reason.replaceAll('_', ' ')
}

const statusOrder: Record<RunStatus, number> = {
  queued: 0, running: 1, completed: 2, failed: 2, cancelled: 2,
}

export function isTerminal(run: RunSummary) {
  return statusOrder[run.status] === 2
}

export function committedTicks(run: RunSummary) {
  return (run.lastCommittedTick ?? -1) + 1
}

export function latestRun(previous: RunSummary | null, next: RunSummary): RunSummary {
  if (previous && (isTerminal(previous) || statusOrder[next.status] < statusOrder[previous.status]
    || committedTicks(next) < committedTicks(previous))) return previous
  return next
}

export function latestSnapshot(previous: Snapshot | null, next: Snapshot | null): Snapshot | null {
  return next && (!previous || next.completedTicks > previous.completedTicks) ? next : previous
}

type StreamUpdate = {
  type: 'status' | 'progress' | 'terminal'
  sequence: number
  run: RunSummary
  snapshot: Snapshot | null
}

type StreamFailure = { type: 'error'; sequence: number; error: { message: string } }

export function parseFrame(text: unknown, runId: string): StreamUpdate | StreamFailure {
  const invalid = () => new Error('The run stream sent an invalid update.')
  if (typeof text !== 'string' || text.length > 1024 * 1024) throw invalid()
  const frame = JSON.parse(text)
  if (frame?.schemaVersion !== 1 || frame.runId !== runId
    || !Number.isSafeInteger(frame.sequence) || frame.sequence < 1) throw invalid()
  if (frame.type === 'error' && typeof frame.error?.message === 'string') return frame as StreamFailure
  if (frame.type !== 'status' && frame.type !== 'progress' && frame.type !== 'terminal') throw invalid()
  const { run, snapshot } = frame as StreamUpdate
  if (run?.id !== runId || !Object.hasOwn(statusOrder, run.status)
    || (frame.type === 'terminal') !== isTerminal(run)) throw invalid()
  if (snapshot !== null && (snapshot?.schemaVersion !== 1 || !Number.isSafeInteger(snapshot.completedTicks)
    || snapshot.completedTicks < 0 || snapshot.completedTicks > committedTicks(run)
    || !Array.isArray(snapshot.state?.agents) || snapshot.state.agents.length > 500
    || !Array.isArray(snapshot.state?.patches) || snapshot.state.patches.length > 10000
    || !snapshot.state.market || (snapshot.agentActions != null
      && (!Array.isArray(snapshot.agentActions) || snapshot.agentActions.length > 500)))) throw invalid()
  return frame as StreamUpdate
}

export function streamUrl(id: string, page: Location) {
  const url = new URL(`/ws/runs/${encodeURIComponent(id)}`, page.href)
  url.protocol = page.protocol === 'https:' ? 'wss:' : 'ws:'
  return url.href
}
