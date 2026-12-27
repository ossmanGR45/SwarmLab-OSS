import { useEffect, useState } from 'react'
import { compareDecisions, errorMessage, getExperiment, getRun, getTrace, snapshotAt } from './api'
import type { DecisionPair, DecisionReport, Difference, ExperimentConfig, RunSummary, Snapshot, TracePage } from './api'
import { policies } from './experimentForm'
import { isTerminal, statusNames } from './runStream'
import { Evidence } from './DecisionEvidence'
import { WorldCanvas } from './WorldCanvas'
import { Timeline } from './Timeline'

interface Side { run: RunSummary; config: ExperimentConfig }
interface Frame { page: TracePage; snapshot: Snapshot | null }
interface Session { sides: Side[]; report: DecisionReport }

export function DecisionComparison({ reference, candidate }: DecisionPair) {
  const [session, setSession] = useState<Session>()
  const [progress, setProgress] = useState<RunSummary[]>([])
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let timer: number
    async function load() {
      try {
        const runs = await Promise.all([reference, candidate].map(id => getRun(id, signal)))
        if (signal.aborted) return
        setProgress(runs)
        if (!runs.every(isTerminal)) {
          timer = window.setTimeout(load, 1000)
          return
        }
        const sides = await Promise.all(runs.map(async run => ({
          run, config: (await getExperiment(run.experimentId, signal)).config,
        })))
        const report = await compareDecisions({ reference, candidate }, signal)
        if (!signal.aborted) setSession({ sides, report })
      } catch (e) {
        if (!signal.aborted) setError(errorMessage(e))
      }
    }
    void load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [reference, candidate, retry])
  if (error) return <p role="alert">{error} <button onClick={() => { setError(''); setRetry(retry + 1) }}>Retry comparison</button></p>
  if (!session) return <section className="panel results-panel">
    <h3 role="status">{progress.some(r => !isTerminal(r)) ? 'Waiting for both runs to finish…' : 'Aligning decisions…'}</h3>
    {progress.map((r, i) => <a key={r.id} href={'?run=' + r.id}>
      {i ? 'Candidate' : 'Reference'} · {statusNames[r.status]} · {(r.lastCommittedTick ?? -1) + 1} / {r.targetTicks} ticks
    </a>)}
  </section>
  return <Viewer {...session} />
}

async function readFrame({ run }: Side, tick: number, signal: AbortSignal): Promise<Frame> {
  const [page, { snapshot }] = await Promise.all([getTrace(run.id, tick, signal), snapshotAt(run.id, tick, signal)])
  return { page, snapshot }
}

function Viewer({ sides, report }: Session) {
  const first = report.differences.find(event => event.kinds.includes('decision'))
  const initial = first ?? report.differences[0]
  const [tick, setTick] = useState(initial?.tick ?? report.sharedTicks[0] ?? 0)
  const [agent, setAgent] = useState<number | null>(initial?.agent ?? null)
  const [playing, play] = useState(false)
  const [speed, setSpeed] = useState(2)
  const [batch, setBatch] = useState<{ tick: number; frames: Frame[] }>()
  const [attempt, setAttempt] = useState(0)
  const [failure, setFailure] = useState('')
  const end = Math.max(0, ...sides.map(s => s.run.lastCommittedTick ?? -1))
  const frames = batch?.tick === tick ? batch.frames : undefined
  const population = Math.max(...sides.map(s => s.config.population))

  useEffect(() => {
    const controller = new AbortController()
    void Promise.all(sides.map(side => readFrame(side, tick, controller.signal))).then(data => {
      if (!controller.signal.aborted) {
        if (data.some(f => !('plan' in f.page))) play(false)
        setBatch({ tick, frames: data })
      }
    }, e => {
      if (!controller.signal.aborted) { setFailure(errorMessage(e)); play(false) }
    })
    return () => controller.abort()
  }, [sides, tick, attempt])

  useEffect(() => {
    if (!playing || !frames) return
    const timer = window.setTimeout(() => {
      if (tick >= end) play(false)
      else setTick(tick + 1)
    }, 1000 / speed)
    return () => clearTimeout(timer)
  }, [frames, end, playing, speed, tick])

  const choices = frames?.map(f => 'plan' in f.page ? f.page.plan.agents : []) ?? []
  const selected = agent ?? choices[0]?.find(id => choices[1]?.includes(id)) ?? choices[0]?.[0] ?? choices[1]?.[0] ?? 0
  const event = report.differences.find(d => d.tick === tick && d.agent === selected)
  function seek(t: number, id = selected) { play(false); setTick(t); setAgent(id) }
  const incompatible = report.mismatches.length > 0
  const label = !report.compared ? 'Insufficient evidence' : incompatible ? 'Different conditions' :
    report.complete ? 'Matched' : 'Matched start · Partial coverage'
  const firstLabel = report.verifiedFirst ? 'First divergence' : 'First observed action difference'
  const missing = batch?.frames.some(f => !('plan' in f.page))
  if (failure) return <p role="alert">{failure} <button onClick={() => {
    setFailure('')
    setBatch(undefined)
    setAttempt(v => v + 1)
  }}>Retry frame</button></p>
  return <section className="panel results-panel duel" aria-label="Decision comparison">
    <div className="lab-panel-heading">
      <h3>{missing ? 'Recording unavailable' : label}</h3>
      {!missing && <span>{report.compared.toLocaleString()} paired decisions · {report.sharedTicks.length} shared ticks</span>}
    </div>
    {incompatible && <p className="notice">Different {report.mismatches.join(', ')}. Descriptive inspection only.</p>}
    {missing ? <p>Both runs need recordings. Reopen the experiment and choose Run head-to-head.</p> : <>
      {!report.complete && <p className="hint">{report.verifiedFirst ? 'Every living agent was recorded through the first different choice. Later coverage is incomplete.' : 'Only recorded decisions can be compared. Gaps or early stops limit coverage.'}</p>}
      {first ? <button className="button secondary" onClick={() => seek(first.tick, first.agent)}>
        {firstLabel} · Tick {first.tick} · Agent {first.agent}</button> :
        <p>{report.compared ? 'No intended action differences observed.' : 'No common agent decisions were recorded.'}</p>}
      <Timeline {...{ tick, end, selected, population, seek, playing, play, speed, setSpeed, report }}
        runs={sides.map(s => s.run)} />
      {frames && <Explanation frames={frames} id={selected} event={event} />}
    </>}
    <div className="comparison-columns">
      {sides.map((side, i) => <World key={side.run.id} side={side} title={i ? 'Candidate' : 'Reference'}
        tick={tick} current={frames?.[i]} frame={batch?.frames[i]} selected={selected} select={id => seek(tick, id)} />)}
    </div>
  </section>
}

function Explanation({ frames, id, event }: { frames: Frame[]; id: number; event?: Difference }) {
  const [a, b] = frames.map(f => 'plan' in f.page && f.page.decisions?.[id])
  if (!a || !b) return <p className="notice">No paired decision for Agent {id} at this tick.</p>
  const left = a.intended.replaceAll('_', ' ')
  const right = b.intended.replaceAll('_', ' ')
  if (!event) return <p>Agent {id} chose {left} in both runs. Recorded inputs, execution and outcome agree.</p>
  const kinds = event.kinds
  const changes = [
    ['energy', a.energy, b.energy], ['food', a.food, b.food], ['credits', a.money, b.money],
    ['cell', a.position.join(','), b.position.join(',')], ['local food', a.foodHere, b.foodHere],
  ].filter(([, x, y]) => x !== y).map(([name, x, y]) => name + ' ' + x + ' vs ' + y)

  return <div className="duel-note">
    <strong>Agent {id} · {kinds.join(' · ')}</strong>
    <p>{kinds.includes('observation') ? 'The recorded inputs differ.' : 'The recorded inputs match.'}
      {' '}{kinds.includes('decision') ? 'The reference chose ' + left + ' and the candidate chose ' + right + '.' :
        'Both chose ' + left + '.'}
      {kinds.includes('execution') && (a.conflict || b.conflict) && ' Execution or conflict resolution differed.'}
      {kinds.includes('outcome') && ' Settled state or reward differed.'}</p>
    {changes.length > 0 && <p>Before choosing · {changes.join(' · ')}</p>}
    {a.reward !== b.reward && <p>Tick reward · {a.reward.toFixed(3)} vs {b.reward.toFixed(3)}</p>}
  </div>
}

function World({ title, side: { run, config }, tick, selected, select, current, frame }: {
  title: string; side: Side; tick: number; selected: number; select: (id: number) => void; current?: Frame; frame?: Frame
}) {
  const page = current?.page
  const snapshot = frame?.snapshot
  const d = page && 'plan' in page && page.decisions?.[selected]
  const plan = frame && 'plan' in frame.page ? frame.page.plan : null
  return <section aria-label={title + ' decisions'} className="duel-world">
    <h3>{title} · {policies[config.policy]}</h3>
    <p className="hint">Seed {run.seed} · {statusNames[run.status]} · {(run.lastCommittedTick ?? -1) + 1} ticks
      {run.terminalReason && ' · ' + run.terminalReason.replaceAll('_', ' ')}</p>
    {run.checkpointId && <p className="hint">Frozen checkpoint <code>{run.checkpointId}</code></p>}
    {plan && <p className="hint">Recording {plan.start}–{plan.end} · every {plan.stride} · {plan.agents.length} agents
      {frame && 'plan' in frame.page && frame.page.lastTick !== null && ' · through tick ' + frame.page.lastTick}
      {frame?.page.state === 'limited' && ' · storage limit reached'}</p>}
    {snapshot ? <WorldCanvas previous={null} view="Village" snapshot={snapshot} config={config}
      selected={selected} onSelect={select} /> : <div className="duel-blank">{current ? 'No map recorded' : 'Loading maps…'}</div>}
    {snapshot && <p className="hint">{!current ? "Updating both maps…" : snapshot.tick === null ? 'Initial map' :
      snapshot.tick === tick ? 'Map at tick ' + tick : 'Held map from tick ' + snapshot.tick}</p>}
    {page && (d ? <Evidence decision={d} agent={d.after} reward={d.reward} /> :
      <p>{tick > (run.lastCommittedTick ?? -1) ? 'Run ended before this tick.' :
        !('plan' in page) ? 'Recording ' + page.state + '.' : !page.plan.agents.includes(selected) ?
          'Agent outside recorded selection.' : page.tick !== tick ? 'Tick not recorded.' : 'Agent no longer alive.'}</p>)}
    <a href={'?view=results&run=' + run.id}>View {title.toLowerCase()} results</a>
  </section>
}
