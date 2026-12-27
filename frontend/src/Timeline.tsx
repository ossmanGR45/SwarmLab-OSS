import type { DecisionReport, RunSummary } from './api'

interface Props {
  tick: number
  end: number
  selected: number
  population: number
  seek: (tick: number, agent?: number) => void
  playing: boolean
  play: (active: boolean) => void
  speed: number
  setSpeed: (value: number) => void
  report: DecisionReport
  runs: RunSummary[]
}

export function Timeline({ tick, end, selected, population, seek, playing, play, speed, setSpeed, report, runs }: Props) {
  const prev = report.differences.findLast(d => d.tick < tick || (d.tick === tick && d.agent < selected))
  const next = report.differences.find(d => d.tick > tick || (d.tick === tick && d.agent > selected))
  const markers = new Set(report.differences.filter(d => d.kinds.includes('decision')).map(d => d.tick))
  const x = (t: number) => 4 + 992 * t / Math.max(1, end)
  const path = (ticks: Iterable<number>) => Array.from(ticks, t => 'M' + x(t) + ' 4v12').join('')
  return <div className="duel-timeline">
    <div className="replay-line">
      <label className="field">Agent
        <select value={selected} onChange={e => seek(tick, Number(e.target.value))}>
          {Array.from({ length: population }, (_, i) => <option key={i} value={i}>Agent {i}</option>)}
        </select>
      </label>
      <strong>Tick {tick} / {end}</strong>
      <label className="field">Speed
        <select value={speed} onChange={e => setSpeed(Number(e.target.value))}>
          {[1, 2, 4, 8].map(v => <option key={v} value={v}>{v} {v === 1 ? 'tick' : 'ticks'}/s</option>)}
        </select>
      </label>
    </div>
    <svg viewBox="0 0 1000 20" preserveAspectRatio="none" aria-hidden="true">
      <path d={path(report.sharedTicks)} stroke="var(--action)" strokeWidth="4" />
      <path d={path(markers)} stroke="var(--plot-candidate)" strokeWidth="4" />
      {runs.map(r => r.lastCommittedTick !== null &&
        <path key={r.id} d={'M' + x(r.lastCommittedTick) + ' 0v20'} stroke="var(--ink)" strokeWidth="5" />)}
    </svg>
    <input type="range" min={0} max={end} value={tick} aria-label="Comparison tick"
      onChange={e => seek(Number(e.target.value))} />
    <p className="hint">Blue · paired decisions · Orange · different choices · Dark bars · last committed ticks</p>
    <div className="button-row">
      <button className="button secondary" disabled={!tick} onClick={() => seek(0)}>Rewind</button>
      <button className="button primary" disabled={!end} onClick={() => {
        if (tick === end && !playing) seek(0)
        play(!playing)
      }}>{playing ? 'Pause' : 'Play'}</button>
      <button className="button secondary" disabled={!prev} onClick={() => prev && seek(prev.tick, prev.agent)}>Previous difference</button>
      <button className="button secondary" disabled={!next} onClick={() => next && seek(next.tick, next.agent)}>Next difference</button>
    </div>
  </div>
}
