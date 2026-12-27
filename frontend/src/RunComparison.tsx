import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { compareRuns, errorMessage, getRunCatalogEntry } from './api'
import type { ComparisonGroup, ComparisonMetric, ComparisonResult, Distribution, PairStatus, RunCatalogEntry } from './api'
import { DecisionComparison } from './DecisionComparison'
import { policies } from './experimentForm'
import { axisLabel, plotNumber } from './measurementPlot'
import { statusNames, stopDescription } from './runStream'
import { comparisonLimit, ComparisonRunPickers } from './ComparisonRunPickers'
import type { ComparisonSide, SelectedRuns } from './ComparisonRunPickers'

const metrics: Record<ComparisonMetric, string> = {
  survival: 'Survival fraction', meanEnergy: 'Mean energy', medianWealth: 'Median wealth',
  gini: 'Wealth Gini', tradeFood: 'Trade volume (food)', tradeCredits: 'Gross trade value (credits)',
  foodRegenerated: 'Food regenerated', resourceEfficiency: 'Resource efficiency', cumulativeReward: 'Cumulative reward',
}

const pairLabels: Record<PairStatus, string> = {
  matched: 'Matched', missing_reference: 'No reference run for this seed', missing_candidate: 'No candidate run for this seed',
  duplicate_seed: 'Multiple runs for this seed in one group', mixed_conditions: 'Policy, mode, checkpoint or exploration varies within a group',
  online_adaptation: 'Online adaptation', scenario_mismatch: 'Starting conditions, horizon or events differ',
  build_mismatch: 'Recorded builds differ', outcome_unavailable: 'An outcome is unavailable at this tick',
}

const runPattern = /^[a-f0-9]{32}$/

function ComparisonChart({ result }: { result: ComparisonResult }) {
  const { plotTicks, reference, candidate, tick } = result
  const series = [reference, candidate].flatMap((group, index) => group.runs.map((run) => ({
    id: run.id, candidate: index === 1, values: run.values.map(plotNumber),
  })))
  const numbers = series.flatMap(({ values }) => values.filter((value) => value !== null))
  if (numbers.length === 0) return <p className="hint">No plottable values for this metric.</p>
  const high = Math.max(0, ...numbers)
  const low = Math.min(0, ...numbers)
  const scale = Math.max(Math.abs(high), Math.abs(low), 1)
  const spread = high / scale - low / scale || 1
  const end = plotTicks.at(-1) ?? 1
  const x = (at: number) => 6 + 788 * at / Math.max(1, end)
  const y = (value: number) => 214 - 208 * (value / scale - low / scale) / spread
  return <>
    <ul className="comparison-legend" aria-label="Chart series">
      <li><span className="legend-line" aria-hidden="true" /> Reference</li>
      <li><span className="legend-line candidate" aria-hidden="true" /> Candidate</li>
    </ul>
    <figure className="results-figure" aria-label={`${metrics[result.metric]} by tick`}>
      <div className="results-axis" aria-hidden="true"><span>{axisLabel(high)}</span><span>{axisLabel(low)}</span></div>
      <svg className="results-plot" viewBox="0 0 800 220" preserveAspectRatio="none" aria-hidden="true">
        <line className="plot-zero" x1={0} x2={800} y1={y(0)} y2={y(0)} />
        <line className="plot-cursor" x1={x(tick)} x2={x(tick)} y1={0} y2={220} />
        {series.map((run) => <path key={run.id} className={`plot-series comparison-line${run.candidate ? ' candidate' : ''}`}
          d={run.values.map((value, index) => {
            if (value === null) return ''
            const start = index === 0 || run.values[index - 1] === null
            const point = `${x(plotTicks[index]).toFixed(2)},${y(value).toFixed(2)}`
            return start ? `M${point}h0` : `L${point}`
          }).join(' ')} />)}
      </svg>
      <figcaption><span>Tick 0</span><span>Tick {end.toLocaleString()} (longest target)</span></figcaption>
    </figure>
    <p className="hint">Committed observations at {plotTicks.length.toLocaleString()} shared tick positions. The marker shows the analysis tick.</p>
  </>
}

function Summary({ title, distribution, available }: { title: string; distribution: Distribution; available: number }) {
  return <div className="comparison-summary">
    <h4>{title}</h4>
    <strong>{distribution.median === null ? 'Unavailable' : `Median ${distribution.median}`}</strong>
    <p className="hint">{distribution.count} of {available} outcomes{distribution.count > 0 &&
      ` · Range ${distribution.minimum} to ${distribution.maximum}`}</p>
  </div>
}

function RunCoverage({ group, label }: { group: ComparisonGroup; label: string }) {
  return <section className="coverage-group" aria-label={`${label} run coverage`}>
    <h4>{label}</h4>
    <ul className="coverage-runs">
      {group.runs.map((run) => <li key={run.id}>
        <div><a href={`?run=${run.id}&view=results`}>{run.experimentName}</a>
          <p className="hint">{policies[run.policy]} · {run.mode.replaceAll('_', ' ')} · Seed <code>{run.seed}</code></p>
          {run.checkpointSha256 && <details><summary>Checkpoint table hash</summary><code>{run.checkpointSha256}</code></details>}
          <p className="hint">{statusNames[run.status]} · {run.observedTicks.toLocaleString()} / {run.targetTicks.toLocaleString()} ticks
            {run.terminalReason && ` · ${stopDescription(run.terminalReason)}`}</p>
        </div>
        <strong className="comparison-value">{run.outcome.value ?? 'Undefined'}
          {run.outcome.source === 'extinction' && <span className="hint">Extinction rule</span>}
          {run.outcome.undefinedReason && <span className="hint">{run.outcome.undefinedReason.replaceAll('_', ' ')}</span>}
        </strong>
      </li>)}
    </ul>
  </section>
}

function ComparisonReport({ result }: { result: ComparisonResult }) {
  const matched = result.pairs.filter((pair) => pair.status === 'matched').length
  return <>
    <section className="panel results-panel" aria-labelledby="compared-metric">
      <div className="lab-panel-heading"><h3 id="compared-metric">{metrics[result.metric]}</h3><p className="hint">Analysis tick {result.tick.toLocaleString()}</p></div>
      <ComparisonChart result={result} />
      <div className="comparison-columns">
        <Summary title="Reference" distribution={result.reference.summary} available={result.reference.runs.length} />
        <Summary title="Candidate" distribution={result.candidate.summary} available={result.candidate.runs.length} />
      </div>
    </section>
    <section className="panel results-panel" aria-labelledby="comparison-coverage">
      <h3 id="comparison-coverage">Run coverage</h3>
      <div className="comparison-columns"><RunCoverage group={result.reference} label="Reference" />
        <RunCoverage group={result.candidate} label="Candidate" /></div>
    </section>
    <section className="panel results-panel" aria-labelledby="comparison-pairs">
      <h3 id="comparison-pairs">Seed pairs</h3>
      <p>{matched} of {result.pairs.length} selected seeds have comparable outcomes.</p>
      {matched === 0 ? <p className="hint">Only descriptive group results are available.</p>
        : result.differenceSummary ? <Summary title="Candidate minus reference" distribution={result.differenceSummary} available={result.pairs.length} />
          : <p className="hint">Matched pairs span multiple scenarios. Differences are shown per seed.</p>}
      {matched > 0 && <p className="hint">The observed range describes the selected seeds. Held-out inference requires a prespecified evaluation.</p>}
      <div className="comparison-table" tabIndex={0} role="region" aria-label="Seed pairing details">
        <table><thead><tr><th scope="col">Seed</th><th scope="col">Pairing</th><th scope="col">Difference</th></tr></thead>
          <tbody>{result.pairs.map((pair) => <tr key={pair.seed}>
            <th scope="row"><code>{pair.seed}</code></th><td>{pairLabels[pair.status]}</td><td>{pair.difference ?? '—'}</td>
          </tr>)}</tbody></table>
      </div>
    </section>
  </>
}

export function RunComparison({ initialReference, initialCandidate = '' }: { initialReference: string; initialCandidate?: string }) {
  const referenceId = runPattern.test(initialReference) ? initialReference : ''
  const candidateId = runPattern.test(initialCandidate) && initialCandidate !== referenceId ? initialCandidate : ''
  const [selection, setSelection] = useState<SelectedRuns>({ reference: [], candidate: [] })
  const [decisions, setDecisions] = useState(() => new URLSearchParams(window.location.search).get('mode') === 'decisions')
  const paired = selection.reference.length === 1 && selection.candidate.length === 1
  const [filter, setFilter] = useState('')
  const [loadingSelection, setLoadingSelection] = useState(Boolean(referenceId || candidateId))
  const [prefillMessage, setPrefillMessage] = useState(
    referenceId && initialCandidate === referenceId ? 'Choose a different run for the candidate.' : '',
  )
  const [metric, setMetric] = useState<ComparisonMetric>('survival')
  const [tick, setTick] = useState('')
  const [issue, setIssue] = useState<string | null>(null)
  const [result, setResult] = useState<ComparisonResult | null>(null)
  const [working, setWorking] = useState(false)
  const request = useRef<AbortController | null>(null)

  useEffect(() => () => request.current?.abort(), [])

  useEffect(() => {
    if (!referenceId && !candidateId) return
    const controller = new AbortController()
    const signal = controller.signal
    void Promise.allSettled([
      referenceId ? getRunCatalogEntry(referenceId, signal) : undefined,
      candidateId ? getRunCatalogEntry(candidateId, signal) : undefined,
    ]).then(([reference, candidate]) => {
      if (signal.aborted) return
      setSelection({
        reference: reference.status === 'fulfilled' && reference.value ? [reference.value] : [],
        candidate: candidate.status === 'fulfilled' && candidate.value ? [candidate.value] : [],
      })
      if (reference.status === 'rejected' || candidate.status === 'rejected') {
        setPrefillMessage('A linked run could not be loaded. Choose a saved run below.')
      }
      setLoadingSelection(false)
    })
    return () => controller.abort()
  }, [referenceId, candidateId])

  function addRun(side: ComparisonSide, run: RunCatalogEntry) {
    setSelection(current => {
      if (current[side].length >= comparisonLimit ||
        [...current.reference, ...current.candidate].some(item => item.id === run.id)) return current
      return { ...current, [side]: [...current[side], run] }
    })
    setPrefillMessage('')
    setResult(null)
    setIssue(null)
  }

  function removeRun(side: ComparisonSide, id: string) {
    setSelection(current => ({ ...current, [side]: current[side].filter(run => run.id !== id) }))
    setResult(null)
    setIssue(null)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (request.current || loadingSelection || !selection.reference.length || !selection.candidate.length) return
    setIssue(null)
    setResult(null)
    const controller = new AbortController()
    try {
      const referenceRunIds = selection.reference.map(run => run.id)
      const candidateRunIds = selection.candidate.map(run => run.id)
      const selected = [...referenceRunIds, ...candidateRunIds]
      if (new Set(selected).size !== selected.length) throw new Error('Each run may appear only once.')
      request.current = controller
      setWorking(true)
      const response = await compareRuns({ referenceRunIds, candidateRunIds, metric,
        ...(tick === '' ? {} : { tick: Number(tick) }) }, controller.signal)
      if (!controller.signal.aborted) setResult(response)
    } catch (error) {
      if (!controller.signal.aborted) setIssue(errorMessage(error))
    } finally {
      request.current = null
      if (!controller.signal.aborted) setWorking(false)
    }
  }

  return <div className="lab-page comparison-page">
    <a className="lab-back" href={runPattern.test(initialReference) ? `?run=${initialReference}&view=results` : '?'}>
      <span aria-hidden="true">←</span> {runPattern.test(initialReference) ? 'Run results' : 'Experiments'}
    </a>
    <div className="workspace-heading">
      <div><h2>Compare runs</h2><p>Align saved runs by tick and inspect outcomes across matched seeds.</p></div>
    </div>
    <div className="world-switch" role="group" aria-label="Comparison view">
      <button type="button" aria-pressed={!decisions} onClick={() => setDecisions(false)}>Outcomes</button>
      <button type="button" aria-pressed={decisions} onClick={() => setDecisions(true)}>Decisions</button>
    </div>
    {decisions && paired && <DecisionComparison key={selection.reference[0].id + selection.candidate[0].id}
      reference={selection.reference[0].id} candidate={selection.candidate[0].id} />}
    <form className="panel results-panel" onSubmit={(event) => { if (decisions) event.preventDefault(); else void submit(event) }}>
      <div className="field comparison-search">
        <label htmlFor="comparison-search">Find runs by experiment name</label>
        <input id="comparison-search" type="search" value={filter} maxLength={120}
          onChange={event => setFilter(event.target.value)} />
      </div>
      <p className="hint" id="comparison-run-help">{decisions ? 'Choose one run per side. Remove extra runs to inspect a pair.' :
        'Choose at least one run for each group. Each run can be used once, with up to 12 per group.'}</p>
      {loadingSelection && <p className="hint" role="status">Loading linked runs…</p>}
      {prefillMessage && <p className="hint" role="status">{prefillMessage}</p>}
      <ComparisonRunPickers key={filter.trim()} filter={filter.trim()} selection={selection}
        limit={decisions ? 1 : comparisonLimit} disabled={working || loadingSelection} add={addRun} remove={removeRun} />
      {!decisions && <>
      <div className="comparison-columns">
        <div className="field"><label htmlFor="comparison-metric">Metric</label>
          <select id="comparison-metric" value={metric} onChange={(event) => setMetric(event.target.value as ComparisonMetric)}>
            {Object.entries(metrics).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></div>
        <div className="field"><label htmlFor="comparison-tick">Analysis tick</label>
          <input id="comparison-tick" type="number" min={0} max={9999} step={1} placeholder="Final shared tick"
            value={tick} onChange={(event) => setTick(event.target.value)} /></div>
      </div>
      <div><button className="button primary" type="submit" disabled={working || loadingSelection || !selection.reference.length || !selection.candidate.length}>Compare</button></div></>}
    </form>
    {!decisions && working && <p className="hint" role="status">Reading committed measurements…</p>}
    {!decisions && issue && <p className="notice error" role="alert">{issue}</p>}
    {!decisions && result && <ComparisonReport result={result} />}
  </div>
}
