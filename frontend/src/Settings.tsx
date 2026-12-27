import { useEffect, useState } from 'react'
import { errorMessage, getLocalLimits, getTraceUsage, type TraceUsage } from './api'
import type { LocalLimits } from './api'

function bytes(value: number) {
  return value < 1024 ** 2 ? `${value / 1024} KiB` : `${value / 1024 ** 2} MiB`
}

function LimitList({ title, items }: { title: string; items: [string, number | string][] }) {
  return (
    <section className="panel">
      <h3>{title}</h3>
      <dl className="settings-limits">
        {items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
    </section>
  )
}

export function Settings({ highContrast, onContrastChange }: { highContrast: boolean; onContrastChange: (value: boolean) => void }) {
  const [usage, setUsage] = useState<TraceUsage | null>(null)
  const [limits, setLimits] = useState<LocalLimits | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10_000)])
    void getTraceUsage(signal).then(value => {
      if (!controller.signal.aborted && value.maxBytes) setUsage(value)
    }, () => { if (!controller.signal.aborted) setUsage(null) })
    void getLocalLimits(signal).then((value) => {
      if (!controller.signal.aborted) setLimits(value)
    }, (failure: unknown) => {
      if (!controller.signal.aborted) setError(errorMessage(failure))
    })
    return () => controller.abort()
  }, [attempt])

  return (
    <section className="builder" aria-labelledby="settings-title">
      <header className="workspace-heading">
        <div>
          <h2 id="settings-title">Settings</h2>
          <p>Resource limits for this local SwarmLab service. Set the tick limit and sampling interval in each experiment.</p>
        </div>
      </header>
      <section className="panel settings-access" aria-labelledby="accessibility-heading">
        <h3 id="accessibility-heading">Accessibility</h3>
        <label><input type="checkbox" checked={highContrast}
          onChange={event => onContrastChange(event.target.checked)} /> High contrast</label>
        <p className="hint">SwarmLab follows your system’s reduced-motion preference.</p>
      </section>
      {usage ? <LimitList title="Decision recordings" items={[
        ['Saved recordings', usage.runs],
        ['Stored payloads', (usage.storedBytes / 1024).toFixed(1) + ' KiB'],
        ['Before compression', (usage.bytes / 1024).toFixed(1) + ' KiB'],
        ['Per run', usage.maxAgents + ' agents · ' + usage.maxDecisions.toLocaleString() + ' decisions · ' + bytes(usage.maxBytes)],
      ]} /> : <p className="hint">Decision recording usage unavailable.</p>}
      {error !== null ? <div className="catalog-error">
        <p className="notice error" role="alert">{error}</p>
        <button className="button secondary" type="button" onClick={() => {
          setError(null)
          setAttempt((previous) => previous + 1)
        }}>Retry</button>
      </div> : limits === null ? <p role="status">Loading limits…</p> : (
        <div className="settings-columns">
          <LimitList title="Compute and streaming" items={[
            ['Active workers', limits.activeWorkers],
            ['Queued runs', limits.queuedRuns],
            ['Worker deadline', `${limits.workerTimeoutSeconds} seconds`],
            ['Stream subscribers', limits.subscribers],
            ['Updates per second per subscriber', limits.updatesPerSecond],
            ['Stream frame', bytes(limits.streamFrameBytes)],
          ]} />
          <LimitList title="Storage and results" items={[
            ['Snapshots per run', limits.snapshotsPerRun],
            ['Snapshot file', bytes(limits.snapshotBytes)],
            ['Snapshot payload per run', bytes(limits.snapshotBytesPerRun)],
            ['Snapshot response', bytes(limits.snapshotPageBytes)],
            ['Checkpoint file', bytes(limits.checkpointBytes)],
            ['Concurrent exports', limits.exportsInFlight],
            ['Export response', bytes(limits.exportBytes)],
            ['Concurrent comparisons', limits.comparisonsInFlight],
            ['Comparison response', bytes(limits.comparisonBytes)],
          ]} />
        </div>
      )}
    </section>
  )
}
