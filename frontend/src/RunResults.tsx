import { TracePanel } from './TracePanel'
import { useEffect, useState } from 'react'
import { downloadResults, errorMessage, getResults } from './api'
import type { ExportFormat, RunResultsData } from './api'
import { ResultsChart } from './ResultsChart'
import { statusNames, stopDescription } from './runStream'

export function RunResults({ id }: { id: string }) {
  const [results, setResults] = useState<RunResultsData | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [issue, setIssue] = useState<string | null>(null)
  const [exportFailure, setExportFailure] = useState<string | null>(null)
  const [downloading, setDownloading] = useState<ExportFormat | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void getResults(id, controller.signal).then(
      (data) => { if (!controller.signal.aborted) setResults(data) },
      (error: unknown) => { if (!controller.signal.aborted) setIssue(errorMessage(error)) },
    )
    return () => controller.abort()
  }, [id, attempt])

  function refresh() {
    setIssue(null)
    setExportFailure(null)
    setResults(null)
    setAttempt((value) => value + 1)
  }

  async function save(format: ExportFormat) {
    if (!results || downloading) return
    setDownloading(format)
    setExportFailure(null)
    try {
      const blob = await downloadResults(id, format, results.revision)
      const download = document.createElement('a')
      const url = URL.createObjectURL(blob)
      download.href = url
      download.download = `swarmlab-${id}.${format}`
      try {
        download.click()
      } finally {
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    } catch (error) {
      setExportFailure(errorMessage(error))
    } finally {
      setDownloading(null)
    }
  }

  return <div className="lab-page results-page">
    <a className="lab-back" href={`?run=${encodeURIComponent(id)}`}><span aria-hidden="true">←</span> Live laboratory</a>
    <div className="workspace-heading lab-heading">
      <div><h2>Results</h2><p>{results?.experiment.name ?? 'Run'} <code className="lab-id">{id}</code></p></div>
      {results && <div className="button-row">
        <a className="button quiet" href={`?view=compare&mode=decisions&reference=${encodeURIComponent(id)}`}>Compare decisions</a>
          <a className="button quiet" href={`?view=compare&reference=${encodeURIComponent(id)}`}>Add to comparison</a>
        <button className="button quiet" type="button" disabled={downloading !== null} onClick={refresh}>Refresh results</button>
        {(['csv', 'json'] as const).map((format) => <button className="button secondary" type="button" key={format}
          disabled={downloading !== null} onClick={() => { void save(format) }}>
          {downloading === format ? 'Downloading…' : `Download ${format.toUpperCase()}`}
        </button>)}
      </div>}
    </div>
    {exportFailure && <p className="notice error" role="alert">{exportFailure}</p>}
    {issue && <div className="notice error" role="alert">
      <p>{issue}</p><button type="button" className="button secondary" onClick={refresh}>Retry results</button>
    </div>}
    {!results && !issue && <p role="status" className="hint">Loading committed results…</p>}
    {results && <>
      <section className="panel results-panel" aria-labelledby="coverage-heading">
        <div className="lab-panel-heading"><h3 id="coverage-heading">Run coverage</h3>
          <strong className={`run-status ${results.run.status}`}>{statusNames[results.run.status]}</strong>
        </div>
        <dl className="results-coverage">
          <div><dt>Observed ticks</dt><dd>{results.coverage.observedTicks.toLocaleString()} / {results.coverage.targetTicks.toLocaleString()}</dd></div>
          <div><dt>Tick range</dt><dd>{results.coverage.lastTick === null ? 'None' : `${results.coverage.firstTick}–${results.coverage.lastTick}`}</dd></div>
          <div><dt>Committed snapshots</dt><dd>{results.coverage.snapshotCount.toLocaleString()}</dd></div>
          <div><dt>Seed</dt><dd><code>{results.run.seed}</code></dd></div>
        </dl>
        {(results.coverage.partial || results.run.terminalReason) && <p className="hint">
          {results.coverage.partial && 'Partial coverage. '}
          {results.run.terminalReason && stopDescription(results.run.terminalReason)}
        </p>}
      </section>
      <TracePanel run={results.run} key={results.run.id} />
      {results.metrics.length ? <ResultsChart rows={results.metrics} target={results.coverage.targetTicks} />
        : <p className="panel">No measurements have been committed for this run.</p>}
    </>}
  </div>
}
