import { TracePanel } from './TracePanel'
import { useEffect, useRef, useState } from 'react'
import { cancelRun, errorMessage, getExperiment } from './api'
import type { AgentSnapshot, Experiment, Policy, Snapshot } from './api'
import { policies } from './experimentForm'
import { committedTicks, isTerminal, statusNames, stopDescription } from './runStream'
import { actionTile, tickJump } from './recordedActions'
import { usePlayback } from './usePlayback'
import { useRunStream } from './useRunStream'
import { marketCell } from './worldGeometry'
import { villageSheetUrl } from './villageArt'
import { WorldCanvas } from './WorldCanvas'

import type { WorldView } from './WorldCanvas'

function AgentInspector({ snapshot, agent, policy, onSelect }: {
  snapshot: Snapshot
  agent: AgentSnapshot | undefined
  policy: Policy | undefined
  onSelect: (id: number | null) => void
}) {
  const action = snapshot.agentActions?.find((entry) => entry.agentId === agent?.id)
  const tile = action && actionTile(action.action)
  return (
    <section className="panel lab-panel" aria-labelledby="agent-heading">
      <h3 id="agent-heading">Agent inspector</h3>
      <div className="field">
        <label htmlFor="inspected-agent">Agent</label>
        <select id="inspected-agent" value={agent?.id ?? ''} onChange={(event) => {
          onSelect(event.target.value === '' ? null : Number(event.target.value))
        }}>
          <option value="">Select an agent</option>
          {snapshot.state.agents.map(({ id, alive }) => (
            <option key={id} value={id}>Agent {id} · {alive ? 'Alive' : 'Dead'}</option>
          ))}
        </select>
      </div>
      {agent ? (
        <dl className="lab-values agent-values">
          <div><dt>Cell (x, y)</dt><dd>{agent.position.join(', ')}</dd></div>
          <div><dt>State</dt><dd>{agent.alive ? 'Alive' : 'Dead'}</dd></div>
          <div><dt>Energy</dt><dd>{agent.energy}</dd></div>
          <div><dt>Food</dt><dd>{agent.food} / {agent.foodCapacity}</dd></div>
          <div><dt>Credits</dt><dd>{agent.money}</dd></div>
          <div><dt>Age (ticks)</dt><dd>{agent.age}</dd></div>
          <div><dt>Policy</dt><dd>{agent.policyType ?? (policy ? policies[policy] : 'Unavailable')}</dd></div>
          <div><dt>Actions taken</dt><dd>{agent.actionCount}</dd></div>
          <div><dt>Action at snapshot</dt><dd>{tile !== undefined && <span aria-hidden="true" className="recorded-action-icon" style={{
            backgroundImage: `url(${villageSheetUrl})`, backgroundPosition: `${-(tile % 16) * 16}px ${-Math.floor(tile / 16) * 16}px`,
          }} />}{action ? action.action.replaceAll('_', ' ') : 'Unavailable'}</dd></div>
          <div><dt>Reward at snapshot</dt><dd>{action ? action.reward.toLocaleString(undefined, { maximumSignificantDigits: 6 }) : 'Unavailable'}</dd></div>
        </dl>
      ) : <p className="hint">Select an agent here or pick a cell on the grid.</p>}
    </section>
  )
}

function WorldLegend({ policy, view }: { policy: Policy; view: WorldView }) {
  if (view === 'Village') return (
    <ul className="world-legend" aria-label="World legend">
      {([[4, 'Berry stock'], [5, 'Market'], [16, 'Agent']] as const).map(([tile, label]) => (
        <li key={label}><span aria-hidden="true" className="legend-sprite" style={{
          backgroundImage: `url(${villageSheetUrl})`,
          backgroundPosition: `${-(tile % 16) * 16}px ${-Math.floor(tile / 16) * 16}px`,
        }} />{label}</li>
      ))}
      <li><span aria-hidden="true">×</span>Dead agent</li>
    </ul>
  )
  const shape: Record<Policy, string> = { random: '●', heuristic: '▲', q_learning: '◆' }
  return (
    <ul className="world-legend" aria-label="World legend">
      <li><span aria-hidden="true" className="legend-mark patch">▨</span>Food patch</li>
      <li><span aria-hidden="true" className="legend-mark market">□</span>Market</li>
      <li><span aria-hidden="true" className={`legend-mark ${policy}`}>{shape[policy]}</span>{policies[policy]} agent</li>
      <li><span aria-hidden="true" className="legend-mark dead">×</span>Dead agent</li>
    </ul>
  )
}

export function RunLaboratory({ id }: { id: string }) {
  if (!/^[0-9a-f]{32}$/.test(id)) return (
    <div className="lab-page"><h2>Live laboratory</h2><p role="alert">This run ID is invalid.</p><a href="?">Experiments</a></div>
  )
  return <Laboratory id={id} key={id} />
}

function Laboratory({ id }: { id: string }) {
  const { run, snapshot: latest, connection, issue, retry, accept } = useRunStream(id)
  const playback = usePlayback(id, latest)
  const snapshot = playback.frame
  const [display, setDisplay] = useState<{ current: Snapshot | null; previous: Snapshot | null }>({ current: snapshot, previous: null })
  if (display.current?.completedTicks !== snapshot?.completedTicks) {
    setDisplay({ current: snapshot, previous: display.current })
  }
  const jump = tickJump(display.previous, snapshot)
  const [experiment, setExperiment] = useState<Experiment | null>(null)
  const [experimentFailure, setExperimentFailure] = useState<string | null>(null)
  const [configAttempt, setConfigAttempt] = useState(0)
  const [view, setView] = useState<WorldView>('Village')
  const [selected, setSelected] = useState<number | null>(null)
  const [cancelling, setCancelling] = useState(false)
  const [cancelFailure, setCancelFailure] = useState<string | null>(null)
  const cancelPending = useRef(false)
  const experimentId = run?.experimentId

  useEffect(() => {
    if (experimentId === undefined) return
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10_000)])
    void getExperiment(experimentId, signal).then(
      (response) => { if (!controller.signal.aborted) setExperiment(response) },
      (error: unknown) => { if (!controller.signal.aborted) setExperimentFailure(errorMessage(error)) },
    )
    return () => controller.abort()
  }, [experimentId, configAttempt])

  async function cancel() {
    if (cancelPending.current || !run || isTerminal(run)) return
    cancelPending.current = true
    setCancelling(true)
    setCancelFailure(null)
    try {
      accept(await cancelRun(id, AbortSignal.timeout(10_000)))
    } catch (error) {
      setCancelFailure(`Could not confirm cancellation. ${errorMessage(error)}`)
    } finally {
      cancelPending.current = false
      setCancelling(false)
    }
  }

  const libraryId = experiment?.currentExperimentId ?? experimentId
  const config = experiment?.config
  const agent = snapshot?.state.agents.find((item) => item.id === selected)
  const alive = snapshot?.state.agents.filter((item) => item.alive).length

  return (
    <div className="lab-page">
      <a className="lab-back" href={libraryId ? `?experiment=${encodeURIComponent(libraryId)}` : '?'}>
        <span aria-hidden="true">←</span> {experimentId ? 'Back to experiment' : 'Experiments'}
      </a>
      <div className="workspace-heading lab-heading">
        <div><h2>Live laboratory</h2><p>{experiment?.name ?? 'Run'} <code className="lab-id">{id}</code></p></div>
        {run && <div className="button-row">
          <a className="button quiet" href={`?view=compare&mode=decisions&reference=${encodeURIComponent(id)}`}>Compare decisions</a>
          <a className="button secondary" href={`?run=${encodeURIComponent(id)}&view=results`}>View results</a>
          {!isTerminal(run) && <button type="button" className="button danger" onClick={cancel} disabled={cancelling}>
            {cancelling ? 'Cancelling…' : 'Cancel run'}
          </button>}
        </div>}
      </div>

      {run && <section className="panel run-progress" aria-label="Run progress">
        <div className="progress-reading">
          <div role="status">
            <strong className={`run-status ${run.status}`}>{statusNames[run.status]}</strong>
            {run.terminalReason && <p>{stopDescription(run.terminalReason)}</p>}
          </div>
          <span>{committedTicks(run).toLocaleString()} / {run.targetTicks.toLocaleString()} ticks</span>
        </div>
        <progress aria-label="Committed ticks" value={committedTicks(run)} max={run.targetTicks} />
      </section>}
      {cancelFailure && run && !isTerminal(run) && <p className="notice error" role="alert">{cancelFailure}</p>}
      {connection === 'connecting' && <p className="hint" role="status">{run ? 'Connecting to the run stream…' : 'Loading run…'}</p>}
      {connection === 'reconnecting' && <p className="notice" role="status">Reconnecting to the run stream. {issue}</p>}
      {connection === 'offline' && <div className="notice error" role="alert">
        <p>{issue}</p><button type="button" className="button secondary" onClick={retry}>Reconnect</button>
      </div>}

      {run && (
        <div className="lab-layout">
          <section className="panel lab-panel world-panel" aria-labelledby="world-heading">
            <div className="lab-panel-heading"><h3 id="world-heading">World</h3>
              {snapshot && <span className="hint">{snapshot.tick === null ? 'Initial snapshot' : `Sampled at tick ${snapshot.tick}`}</span>}
            </div>
            {jump && <p className="hint">{jump}</p>}
            <div className="playback-controls" role="group" aria-label="Recorded playback">
              <strong>{playback.playing ? 'Playing' : playback.held ? 'Paused' : 'Latest snapshot'}</strong>
              <button type="button" disabled={playback.playing || playback.loading} onClick={playback.play}>Play</button>
              <button type="button" disabled={!snapshot || (!!playback.held && !playback.playing && !playback.loading)} onClick={playback.pause}>Pause</button>
              <button type="button" disabled={!snapshot || playback.loading || snapshot.completedTicks === 0} onClick={() => playback.step('previous')}>Previous</button>
              <button type="button" disabled={!snapshot || playback.loading} onClick={() => playback.step('next')}>Next</button>
              <label>Speed <select value={playback.speed} onChange={event => playback.setSpeed(Number(event.target.value))}>
                {[0.5, 1, 2, 4].map(speed => <option key={speed} value={speed}>{speed}×</option>)}
              </select></label>
              <button type="button" disabled={!playback.held && !playback.loading && !playback.playing} onClick={playback.live}>Return to live</button>
            </div>
            {(playback.loading || playback.message) && <p role="status" className="hint">{playback.loading ? 'Loading recording…' : playback.message}</p>}
            {snapshot && config ? (
              <>
                <div className="world-switch" role="group" aria-label="World view">
                  {(['Village', 'Grid'] as const).map((name) => (
                    <button key={name} type="button" aria-pressed={view === name} onClick={() => setView(name)}>{name}</button>
                  ))}
                </div>
                <WorldCanvas previous={display.previous} view={view} config={config} snapshot={snapshot} selected={selected} onSelect={setSelected} />
                <WorldLegend view={view} policy={config.policy} />
                <p className="hint">{alive} of {snapshot.state.agents.length} agents alive · {config.width} × {config.height} cells</p>
              </>
            ) : <div className="lab-empty">
              {experimentFailure ? <><p role="alert">{experimentFailure}</p><button type="button" className="button secondary" onClick={() => {
                setExperimentFailure(null)
                setConfigAttempt((value) => value + 1)
              }}>Retry world configuration</button></> : <p>{snapshot ? 'Loading world configuration…' : (
                isTerminal(run) && connection === 'finished' ? 'No snapshots were committed for this run.'
                  : connection === 'offline' ? 'The latest snapshot is unavailable over the current connection.'
                    : 'Waiting for a committed snapshot.'
              )}</p>}
            </div>}
          </section>
          {snapshot && <div className="lab-side">
            <section className="panel lab-panel" aria-labelledby="market-heading">
              <h3 id="market-heading">Market</h3>
              <dl className="lab-values">
                <div><dt>Food</dt><dd>{snapshot.state.market.food}</dd></div>
                <div><dt>Treasury</dt><dd>{snapshot.state.market.treasury}</dd></div>
                <div><dt>Jobs remaining</dt><dd>{snapshot.state.market.jobs}</dd></div>
                {config && <div><dt>Cell (x, y)</dt><dd>{marketCell(config.width, config.height).join(', ')}</dd></div>}
              </dl>
            </section>
            <AgentInspector snapshot={snapshot} agent={agent} policy={config?.policy} onSelect={setSelected} />
          </div>}
        </div>
      )}
      {run && <TracePanel run={run} mapTick={snapshot?.tick} selected={selected} select={setSelected} />}
    </div>
  )
}
