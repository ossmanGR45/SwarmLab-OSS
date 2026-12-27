import { useEffect, useState } from 'react'
import type { ExperimentConfig, Snapshot } from './api'
import { WorldCanvas, type WorldView } from './WorldCanvas'
import recording from './decisionReplay.json?raw'
import { Evidence, type Decision } from './DecisionEvidence'

interface Recording {
  config: ExperimentConfig
  encoder: number
  algorithm: number
  table: string
  actions: string
  initial: string
  final: string
  frames: { snapshot: Snapshot; decisions: Partial<Record<number, Decision>> }[]
}

// Bundled, generated study data only. No user files or connection to a live run.
const study: Recording = JSON.parse(recording)
const { config, frames } = study
const end = frames.length - 1
const bookmarks = [[33, 'Harvest'], [34, 'Rest'], [52, 'Last decision']] as const

export default function DecisionReplay() {
  const [tick, setTick] = useState(34)
  const [selected, setSelected] = useState(6)
  const [view, setView] = useState<WorldView>('Village')
  const [playing, setPlaying] = useState(false)
  const { snapshot, decisions } = frames[tick]
  const agents = snapshot.state.agents
  const agent = agents[selected]
  const decision = decisions[selected]
  const reward = snapshot.agentActions?.find(a => a.agentId === selected)?.reward

  useEffect(() => {
    if (!playing) return
    const timer = window.setTimeout(() => {
      setTick(tick + 1)
      if (tick + 1 === end) setPlaying(false)
    }, 500)
    return () => window.clearTimeout(timer)
  }, [playing, tick])

  function inspect(at: number, id = selected) {
    setPlaying(false)
    setTick(at)
    setSelected(id)
  }

  return <section className="decision-replay" aria-labelledby="replay-title">
    <header className="replay-line">
      <div><h2 id="replay-title">Decision Replay</h2>
        <p>Agent 6 had food and 19 chances to eat. Why did it keep resting?</p>
      </div>
      <div className="replay-links" role="group" aria-label="Agent 6 highlights">
        <strong>Agent 6</strong>
        {bookmarks.map(([at, name]) => <button className="button quiet" key={at}
          aria-pressed={tick === at && selected === 6} onClick={() => inspect(at, 6)}>{at} · {name}</button>)}
      </div>
    </header>
    <div className="replay-layout">
      <section className="panel replay-map" aria-label="World after action">
        <div className="replay-line">
          <div className="world-switch" role="group" aria-label="World view">
            {(['Village', 'Grid'] as const).map(name =>
              <button key={name} aria-pressed={view === name} onClick={() => setView(name)}>{name}</button>)}
          </div>
          <span className="hint">{agents.filter(a => a.alive).length} of {agents.length} alive after tick {tick}</span>
        </div>
        <WorldCanvas view={view} config={config} snapshot={snapshot} selected={selected}
          previous={playing ? frames[tick - 1]?.snapshot ?? null : null} onSelect={id => inspect(tick, id)} />
        <div className="replay-line">
          <label htmlFor="replay-tick">Tick <strong>{tick}</strong> / {end}</label>
          <div className="button-row">
            <button className="button secondary" disabled={tick === 0} onClick={() => inspect(tick - 1)}>Previous</button>
            <button className="button primary" onClick={() => {
              if (tick === end) setTick(0)
              setPlaying(!playing)
            }}>{playing ? 'Pause' : tick === end ? 'Replay' : 'Play'}</button>
            <button className="button secondary" disabled={tick === end} onClick={() => inspect(tick + 1)}>Next</button>
          </div>
        </div>
        <input id="replay-tick" type="range" min={0} max={end} value={tick} onChange={e => inspect(e.target.valueAsNumber)} />
      </section>
      <section className="panel replay-inspector" aria-label="Decision inspector">
        <div className="replay-line">
          <label className="field"><span className="sr-only">Agent</span>
            <select value={selected} onChange={e => inspect(tick, Number(e.target.value))}>
              {agents.map(a => <option key={a.id} value={a.id}>Agent {a.id}{!a.alive && ' · Dead'}</option>)}
            </select>
          </label>
          <span className="hint">Frozen Q-learning · Tick {tick} · Cell ({agent.position.join(', ')})</span>
        </div>
        {decision ? <Evidence decision={decision} agent={agent} reward={reward} /> :
          <div className="lab-empty"><p>Agent {selected} died before this tick. No decision was made.</p>
            <button className="button secondary" onClick={() => inspect(frames.findLastIndex(f => !!f.decisions[selected]))}>
              Show last decision
            </button></div>}
      </section>
    </div>
    <div className="replay-story">
      <h3>One harvest, 19 chances to eat</h3>
      <p>Agent 6 harvested at tick 33. From tick 34 through 52, it carried food and chose Rest every time.
        Energy fell from 19 to 1 before the last choice. Levels 1–25 share an energy bucket. The other encoded inputs also stayed in the same buckets, so the agent kept looking up row 35.
        Rest adds one energy and metabolism costs two.</p>
    </div>
    <details className="replay-source">
      <summary>Study and verification · Seed {config.seed}</summary>
      <p>This is one reconstructed SL-020 episode. Food regeneration stopped for ticks 30–39.
        The control had the same survival path. The population died out after {frames.length} ticks of a planned {config.duration}.
        The replay matches the archived action digest, starting and final states, and survival counts.</p>
      <p>World v{config.worldRulesetVersion} · Q-learning v{study.algorithm} · Encoder v{study.encoder} · Frozen evaluation</p>
      <dl>{Object.entries({ 'Checkpoint table': study.table, Actions: study.actions, 'Initial state': study.initial, 'Final state': study.final })
        .map(([name, digest]) => <div key={name}><dt>{name} SHA-256</dt><dd><code>{digest}</code></dd></div>)}</dl>
    </details>
  </section>
}
