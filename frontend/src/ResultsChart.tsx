import { useMemo, useState } from 'react'
import type { MeasuredRatio, StoredNumber, TickMetric } from './api'
import { axisLabel, plotNumber } from './measurementPlot'

function scalar(value: StoredNumber | null, undefinedReason: string | null = null) {
  return { value, undefinedReason, numerator: null, denominator: null }
}

type Reading = ReturnType<typeof scalar> | MeasuredRatio
type Metric = { label: string; unit: string; read: (row: TickMetric) => Reading }

const metrics: Metric[] = [
  { label: 'Survival', unit: 'fraction of the starting cohort', read: (row) => row.survival },
  { label: 'Mean energy', unit: 'energy per living agent', read: (row) => row.meanEnergy },
  { label: 'Median wealth', unit: 'credits', read: (row) => scalar(row.medianWealth) },
  { label: 'Wealth Gini', unit: 'coefficient', read: (row) => scalar(row.gini) },
  { label: 'Trade volume', unit: 'food units', read: (row) => scalar(row.tradeFood) },
  { label: 'Gross trade value', unit: 'credits', read: (row) => scalar(row.tradeCredits) },
  { label: 'Food regenerated', unit: 'food units', read: (row) => scalar(row.foodRegenerated) },
  { label: 'Resource efficiency', unit: 'fraction of available food consumed', read: (row) => row.resourceEfficiency },
  { label: 'Cumulative reward', unit: 'reward per starting agent', read: (row) => row.cumulativeReward },
  { label: 'Survivor median wealth', unit: 'credits', read: (row) => scalar(row.survivorWealth?.median ?? null,
    row.survivorWealth ? row.survivorWealth.undefinedReason : 'not_recorded') },
  { label: 'Survivor wealth Gini', unit: 'coefficient', read: (row) => scalar(row.survivorWealth?.gini ?? null,
    row.survivorWealth ? row.survivorWealth.undefinedReason : 'not_recorded') },
]

const width = 800
const height = 220
const padding = 6

function makePlot(rows: TickMetric[], metric: Metric, target: number) {
  const values = rows.map((row) => plotNumber(metric.read(row).value))
  const numbers = values.filter((value): value is number => value !== null)
  const lower = Math.min(0, ...numbers)
  const upper = Math.max(0, ...numbers)
  const scale = Math.max(Math.abs(lower), Math.abs(upper), 1)
  const span = upper / scale - lower / scale || 1
  const x = (tick: number) => padding + tick * (width - 2 * padding) / Math.max(1, target - 1)
  const y = (value: number) => height - padding - (value / scale - lower / scale) / span * (height - 2 * padding)
  const path = values.map((value, index) => {
    if (value === null) return ''
    const starts = index === 0 || values[index - 1] === null || rows[index - 1].tick + 1 !== rows[index].tick
    const point = `${x(rows[index].tick).toFixed(2)},${y(value).toFixed(2)}`
    return starts ? `M${point}h0` : `L${point}`
  }).join(' ')
  return { path, lower, upper, values, x, y }
}

export function ResultsChart({ rows, target }: { rows: TickMetric[]; target: number }) {
  const [metricIndex, setMetricIndex] = useState(0)
  const [tickIndex, setTickIndex] = useState(rows.length - 1)
  const metric = metrics[metricIndex]
  const plot = useMemo(() => makePlot(rows, metric, target), [rows, metric, target])
  const tick = rows[tickIndex].tick
  const reading = metric.read(rows[tickIndex])
  const point = plot.values[tickIndex]

  return <section className="panel results-panel" aria-labelledby="measurements-heading">
    <div className="lab-panel-heading">
      <h3 id="measurements-heading">Measurements</h3>
      <div className="field chart-picker">
        <label htmlFor="results-metric">Metric</label>
        <select id="results-metric" value={metricIndex} onChange={(event) => setMetricIndex(Number(event.target.value))}>
          {metrics.map(({ label }, index) => <option key={label} value={index}>{label}</option>)}
        </select>
      </div>
    </div>
    <p className="hint">{metric.label} ({metric.unit})</p>
    {plot.path.trim() ? <figure className="results-figure" aria-label={`${metric.label} by tick`}>
      <div className="results-axis" aria-hidden="true">
        <span>{axisLabel(plot.upper)}</span><span>{axisLabel(plot.lower)}</span>
      </div>
      <svg className="results-plot" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
        <line className="plot-zero" x1={0} x2={width} y1={plot.y(0)} y2={plot.y(0)} />
        <line className="plot-cursor" x1={plot.x(tick)} x2={plot.x(tick)} y1={0} y2={height} />
        <path className="plot-series" d={plot.path} />
        {point !== null && <circle className="plot-point" cx={plot.x(tick)} cy={plot.y(point)} r={4} />}
      </svg>
      <figcaption><span>Tick 0</span><span>Tick {(target - 1).toLocaleString()} (target)</span></figcaption>
    </figure> : <p className="hint">No plottable values for this metric.</p>}
    <div className="chart-inspector">
      <div className="field">
        <label htmlFor="results-tick">Inspect tick</label>
        <input id="results-tick" type="range" min={0} max={rows.length - 1} value={tickIndex}
          aria-valuetext={`Tick ${tick}`} disabled={rows.length === 1}
          onChange={(event) => setTickIndex(Number(event.target.value))} />
      </div>
      <p aria-live="polite"><strong>Tick {tick.toLocaleString()}</strong> · {reading.value === null
        ? `Undefined${reading.undefinedReason ? ` (${reading.undefinedReason.replaceAll('_', ' ')})` : ''}`
        : `${reading.value}${point === null ? ' (outside chart range)' : ''}`}
        {reading.denominator !== null && <span className="hint"> · Numerator {reading.numerator ?? 'unavailable'} · Denominator {reading.denominator}</span>}
      </p>
    </div>
  </section>
}
