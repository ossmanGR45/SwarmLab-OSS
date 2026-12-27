export type Policy = 'random' | 'heuristic' | 'q_learning'
export type EventKind = 'scarcity' | 'localized_shortage' | 'economic_crisis' | 'recovery'
export type Multiplier = { numerator: number; denominator: number }
export type MarketFactor = 'buyPrice' | 'sellPrice' | 'wage' | 'jobs'

export interface ScheduledEvent {
  eventId: string
  kind: EventKind
  trigger: number
  duration: number
  regeneration?: Multiplier | null
  region?: { xMin: number; xMax: number; yMin: number; yMax: number } | null
  market?: Record<MarketFactor, Multiplier> | null
}

export interface ExperimentConfig {
  schemaVersion: 1
  worldRulesetVersion: 1 | 2 | 3
  seasonalRegrowth?: boolean
  movementEnergyCost?: number
  eventRulesetVersion: 1
  seed: string
  width: number
  height: number
  population: number
  duration: number
  energyCap: number
  initialEnergy: number
  initialMoney: number
  policy: Policy
  snapshotEvery: number
  events: ScheduledEvent[]
}

export interface ExperimentDraft {
  name: string
  config: ExperimentConfig
}

export interface Experiment extends ExperimentDraft {
  id: string
  configSha256: string
  state?: 'active' | 'archived' | 'superseded' | 'run_variant'
  currentExperimentId?: string
  hasRunHistory?: boolean
  activeRunId?: string | null
}

export interface ExperimentRun {
  id: string
  policy: Policy
  status: RunStatus
  createdAt: string
}

export interface Checkpoint {
  id: string
  population: number
  versions: { worldRuleset: number }
}

export type StartRun = (
  | { mode: 'baseline_evaluation' }
  | { mode: 'frozen_evaluation'; checkpointId: string }
  | { mode: 'online_adaptation'; checkpointId: string; epsilon: number }
) & { policy?: Policy; trace?: TracePlan }

export interface RunCatalogEntry extends ExperimentRun {
  ordinal: number
  experimentName: string
  seed: string
}

export interface RunReceipt {
  id: string
}

export type RunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface RunSummary extends RunReceipt {
  experimentId: string
  provenance?: Record<string, unknown>
  seed: string
  checkpointId?: string | null
  mode: StartRun['mode']
  status: RunStatus
  targetTicks: number
  lastCommittedTick: number | null
  terminalReason: string | null
}

export type StoredNumber = number | string

export interface MeasuredRatio {
  value: StoredNumber | null
  numerator: StoredNumber | null
  denominator: number
  undefinedReason: string | null
}

export interface TickMetric {
  tick: number
  survival: MeasuredRatio
  meanEnergy: MeasuredRatio
  medianWealth: StoredNumber
  gini: number
  tradeFood: StoredNumber
  tradeCredits: StoredNumber
  foodRegenerated: StoredNumber
  activeEventIds: string[]
  regrowth?: {
    decisions: number
    localFood: number
    moves: number
    lowEnergy: number
    missedMeals: number
    westStock: number
    eastStock: number
  }
  resourceEfficiency: MeasuredRatio
  cumulativeReward: MeasuredRatio
  survivorWealth: { median: StoredNumber | null; gini: number | null; count: number; undefinedReason: string | null } | null
}

export interface RunResultsData {
  schemaVersion: 1
  revision: string
  experiment: Experiment
  run: RunSummary
  coverage: {
    targetTicks: number
    observedTicks: number
    firstTick: number | null
    lastTick: number | null
    snapshotCount: number
    partial: boolean
  }
  metrics: TickMetric[]
}

export type ComparisonMetric = 'survival' | 'meanEnergy' | 'medianWealth' | 'gini' | 'tradeFood'
  | 'tradeCredits' | 'foodRegenerated' | 'resourceEfficiency' | 'cumulativeReward'

export interface ComparisonQuery {
  referenceRunIds: string[]
  candidateRunIds: string[]
  metric: ComparisonMetric
  tick?: number
}

export interface ComparisonRun extends Pick<RunSummary, 'id' | 'seed' | 'status' | 'mode' | 'targetTicks' | 'terminalReason'> {
  experimentName: string
  policy: Policy
  checkpointSha256: string | null
  configSha256: string
  observedTicks: number
  values: (StoredNumber | null)[]
  outcome: { value: StoredNumber | null; source: 'observed' | 'extinction' | 'unavailable'; undefinedReason: string | null }
}

export interface Distribution {
  count: number
  median: StoredNumber | null
  minimum: StoredNumber | null
  maximum: StoredNumber | null
}

export interface ComparisonGroup {
  runs: ComparisonRun[]
  summary: Distribution
}

export type PairStatus = 'matched' | 'missing_reference' | 'missing_candidate' | 'duplicate_seed'
  | 'mixed_conditions' | 'online_adaptation' | 'scenario_mismatch' | 'build_mismatch' | 'outcome_unavailable'

export interface ComparisonResult {
  schemaVersion: 1
  metric: ComparisonMetric
  tick: number
  plotTicks: number[]
  reference: ComparisonGroup
  candidate: ComparisonGroup
  pairs: { seed: string; status: PairStatus; difference: StoredNumber | null }[]
  differenceSummary: Distribution | null
}

export interface AgentSnapshot {
  id: number
  position: [number, number]
  energy: number
  money: number
  food: number
  foodCapacity: number
  age: number
  alive: boolean
  policyType: string | null
  actionCount: number
}

export interface Snapshot {
  schemaVersion: 1
  tick: number | null
  completedTicks: number
  state: {
    market: { food: number; treasury: number; jobs: number }
    patches: { x: number; y: number; food: number }[]
    agents: AgentSnapshot[]
  }
  agentActions?: { agentId: number; action: string; reward: number }[] | null
}

export interface LocalLimits {
  schemaVersion: 1
  activeWorkers: number
  queuedRuns: number
  workerTimeoutSeconds: number
  snapshotsPerRun: number
  snapshotBytes: number
  snapshotBytesPerRun: number
  snapshotPageBytes: number
  checkpointBytes: number
  subscribers: number
  updatesPerSecond: number
  streamFrameBytes: number
  exportsInFlight: number
  exportBytes: number
  comparisonsInFlight: number
  comparisonBytes: number
}

export interface Page<T> {
  items: T[]
  nextCursor: string | null
}

interface FieldIssue {
  field: string
  code: string
  message: string | null
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly fields: FieldIssue[] = [],
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function localResponse(path: string, options?: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, options)
  } catch (error) {
    if (options?.signal?.aborted) throw error
    throw new Error('Could not reach the local SwarmLab API.', { cause: error })
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const issue = body?.error
    if (typeof issue?.message === 'string' && typeof issue.code === 'string') {
      throw new ApiError(issue.message, issue.code, Array.isArray(issue.fields) ? issue.fields : [])
    }
    throw new Error(`The local SwarmLab API returned an unexpected response (${response.status}).`)
  }
  return response
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await localResponse(path, options)
  const body = await response.json().catch(() => null)
  if (body === null) {
    throw new Error(`The local SwarmLab API returned an unexpected response (${response.status}).`)
  }
  return body as T
}

function post<T>(path: string, body: ExperimentDraft | StartRun | DecisionPair | MatchRequest, signal?: AbortSignal) {
  return request<T>(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
  })
}

function query(cursor: string | null) {
  return cursor === null ? '' : `?${new URLSearchParams({ cursor })}`
}

export const getLocalLimits = (signal: AbortSignal) =>
  request<LocalLimits>('/settings/limits', { signal })

export function listExperiments(cursor: string | null, signal: AbortSignal, options = { archived: false, filter: '' }) {
  const params = new URLSearchParams(query(cursor))
  if (options.archived) params.set('archived', 'true')
  if (options.filter.trim()) params.set('q', options.filter.trim())
  return request<Page<Experiment>>('/experiments' + (params.size ? '?' + params : ''), { signal })
}

export function listRunCatalog(cursor: string | null, signal: AbortSignal, filter: string) {
  const params = new URLSearchParams(query(cursor))
  if (filter) params.set('q', filter)
  return request<Page<RunCatalogEntry>>('/runs' + (params.size ? '?' + params : ''), { signal })
}

export const getRunCatalogEntry = (id: string, signal: AbortSignal) =>
  request<RunCatalogEntry>(`/runs/${encodeURIComponent(id)}/catalog-entry`, { signal })

export const getExperiment = (id: string, signal: AbortSignal) =>
  request<Experiment>(`/experiments/${encodeURIComponent(id)}`, { signal })

export const listExperimentRuns = (id: string, cursor: string | null, signal: AbortSignal) =>
  request<Page<ExperimentRun>>(`/experiments/${encodeURIComponent(id)}/runs${query(cursor)}`, { signal })

export const createExperiment = (draft: ExperimentDraft, signal?: AbortSignal) => post<Experiment>('/experiments', draft, signal)

export const reviseExperiment = (id: string, draft: ExperimentDraft) =>
  request<Experiment>(`/experiments/${encodeURIComponent(id)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft),
  })

export async function removeExperiment(id: string, archive: boolean) {
  const path = `/experiments/${encodeURIComponent(id)}`
  await localResponse(archive ? path + '/archive' : path, { method: archive ? 'POST' : 'DELETE' })
}

export const listCheckpoints = (cursor: string | null, signal: AbortSignal) =>
  request<Page<Checkpoint>>(`/checkpoints${query(cursor)}`, { signal })

export const startRun = (id: string, command: StartRun, signal?: AbortSignal) =>
  post<RunReceipt>(`/experiments/${encodeURIComponent(id)}/runs`, command, signal)

export const getRun = (id: string, signal: AbortSignal) =>
  request<RunSummary>(`/runs/${encodeURIComponent(id)}`, { signal })

export const cancelRun = (id: string, signal: AbortSignal) =>
  request<RunSummary>(`/runs/${encodeURIComponent(id)}/cancel`, { method: 'POST', signal })

export type ExportFormat = 'csv' | 'json'

function exportPath(id: string, format: ExportFormat, revision?: string) {
  const query = new URLSearchParams({ format })
  if (revision !== undefined) query.set('revision', revision)
  return `/runs/${encodeURIComponent(id)}/export?${query}`
}

async function readMeasurements<T>(response: Response): Promise<T> {
  // Use the original token for integers that JavaScript would otherwise round.
  return JSON.parse(await response.text(), (_key, value: unknown, context?: { source?: string }) =>
    typeof value === 'number' && !Number.isSafeInteger(value) && /^-?\d+$/.test(context?.source ?? '')
      ? context?.source : value) as T
}

export async function compareRuns(command: ComparisonQuery, signal: AbortSignal): Promise<ComparisonResult> {
  const response = await localResponse('/comparisons', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(command), signal,
  })
  return readMeasurements<ComparisonResult>(response)
}

export async function getResults(id: string, signal: AbortSignal): Promise<RunResultsData> {
  const runPath = `/runs/${encodeURIComponent(id)}`
  const manifest = await request<Omit<RunResultsData, 'metrics'>>(`${runPath}/results`, { signal })
  const { observedTicks } = manifest.coverage
  const metrics: TickMetric[] = []
  let cursor: string | null = null
  while (metrics.length < observedTicks) {
    const limit = Math.min(observedTicks - metrics.length, 100)
    const query = new URLSearchParams({ limit: String(limit) })
    if (cursor !== null) query.set('cursor', cursor)
    const response = await localResponse(`${runPath}/metrics?${query}`, { signal })
    const page = await readMeasurements<Page<TickMetric>>(response)
    if (page.items.length !== limit || page.items.some((row, index) => row.tick !== metrics.length + index)
      || (metrics.length + limit < observedTicks && page.nextCursor === null)) {
      throw new Error('A committed measurement is unavailable.')
    }
    metrics.push(...page.items)
    cursor = page.nextCursor
  }
  return { ...manifest, metrics }
}

export async function downloadResults(id: string, format: ExportFormat, revision: string): Promise<Blob> {
  const response = await localResponse(exportPath(id, format, revision))
  return response.blob()
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'The local request failed.'
}

export const snapshotPageSize = 8

export function listSnapshots(id: string, cursor: string | null, signal: AbortSignal) {
  const params = new URLSearchParams({ limit: String(snapshotPageSize) })
  if (cursor !== null) params.set('cursor', cursor)
  return request<Page<Snapshot>>(`/runs/${encodeURIComponent(id)}/snapshots?${params}`, { signal })
}

export interface TracePlan {
  agents: number[]
  start: number
  end: number
  stride: number
}

export type TracePage = { state: 'unavailable' | 'deleted' } | {
  state: 'recorded' | 'limited'
  plan: TracePlan
  records: number
  bytes: number
  lastTick: number | null
  tick?: number
  decisions?: Partial<Record<number, import('./DecisionEvidence').Decision & {
    after: Pick<AgentSnapshot, 'position' | 'money' | 'alive' | 'energy' | 'food'>
    reward: number
  }>>
}

export const getTrace = (id: string, tick: number | null, signal: AbortSignal) =>
  request<TracePage>(`/runs/${encodeURIComponent(id)}/trace` + (tick === null ? '' : '?tick=' + tick), { signal })

export const deleteTrace = (id: string) =>
  localResponse(`/runs/${encodeURIComponent(id)}/trace`, { method: 'DELETE', signal: AbortSignal.timeout(10000) })

export interface TraceUsage { storedBytes: number; runs: number; bytes: number; maxBytes: number; maxAgents: number; maxDecisions: number }
export const getTraceUsage = (signal: AbortSignal) => request<TraceUsage>('/settings/traces', { signal })

export interface DecisionPair { reference: string; candidate: string }
export interface MatchChoice { policy: Policy; checkpointId?: string }
interface MatchRequest { reference: MatchChoice; candidate: MatchChoice; trace: TracePlan }
export interface Difference {
  tick: number
  agent: number
  kinds: ('observation' | 'decision' | 'execution' | 'outcome')[]
}
export interface DecisionReport {
  mismatches: string[]
  compared: number
  complete: boolean
  verifiedFirst: boolean
  differences: Difference[]
  sharedTicks: number[]
}
export const launchPair = (id: string, command: MatchRequest) =>
  post<DecisionPair>(`/experiments/${encodeURIComponent(id)}/head-to-head`, command)
export const compareDecisions = (pair: DecisionPair, signal: AbortSignal) =>
  post<DecisionReport>('/comparisons/decisions', pair, signal)
export const snapshotAt = (id: string, tick: number, signal: AbortSignal) =>
  request<{ snapshot: Snapshot | null }>(`/runs/${encodeURIComponent(id)}/snapshot-at?tick=${tick}`, { signal })
