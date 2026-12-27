import { useEffect, useState } from 'react'
import { deleteTrace, errorMessage, getTrace, type RunSummary, type TracePage } from './api'
import { Evidence } from './DecisionEvidence'
import { isTerminal } from './runStream'

interface Props {
  run: RunSummary
  mapTick?: number | null
  selected?: number | null
  select?: (id: number) => void
}

export function TracePanel(props: Props) {
  const [open, setOpen] = useState(false)
  return <section className="panel replay-inspector trace-panel" aria-label="Decision recording">
    <div className="replay-line">
      <h3>Decision Replay</h3>
      {props.run.mode !== 'online_adaptation' && <button type="button" className="button secondary"
        aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Close inspector' : 'Inspect decisions'}</button>}
    </div>
    {props.run.mode === 'online_adaptation' ? <p className="hint">Adaptive runs change the table during play. Select frozen evaluation to record Q-learning decisions.</p>
      : open && <Inspector key={props.run.id} {...props} />}
  </section>
}

function Inspector({ run, mapTick, selected, select }: Props) {
  const [agent, setAgent] = useState<number | null>(null)
  const [held, setHeld] = useState<number | null>(null)
  const [page, setPage] = useState<TracePage | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [removing, setRemoving] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const tick = held ?? mapTick ?? null
  const progress = held === null ? run.lastCommittedTick : null
  const terminal = isTerminal(run)
  const deleted = page?.state === 'deleted'
  useEffect(() => {
    if (deleted || removing) return
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)])
    void getTrace(run.id, tick, signal).then(result => {
      if (!controller.signal.aborted) { setPage(result); setError('') }
    }, failure => {
      if (!controller.signal.aborted) setError(errorMessage(failure))
    })
    return () => controller.abort()
  }, [run.id, tick, progress, retry, deleted, removing, terminal])

  async function remove() {
    setRemoving(true)
    try {
      await deleteTrace(run.id)
      setPage({ state: 'deleted' })
      setError('')
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setRemoving(false)
      setConfirm(false)
    }
  }

  if (error) return <p role="alert">{error} <button className="button secondary" onClick={() => setRetry(retry + 1)}>Retry</button></p>
  if (!page) return <p role="status">Loading decision evidence…</p>
  if (page.state === 'deleted') return <p>Decision recording deleted. Metrics and map snapshots are unchanged.</p>
  if (!('plan' in page)) return <p className="hint">No decision evidence for this run. Older runs and runs with recording off have only sampled outcomes. Enable Record agent decisions in Run setup for a new run.</p>
  const { plan, lastTick } = page
  const id = (select ? selected : agent) ?? plan.agents[0]
  const cursor = tick ?? lastTick ?? plan.start
  const previous = Math.min(lastTick ?? -1, plan.start + (Math.ceil((cursor - plan.start) / plan.stride) - 1) * plan.stride)
  const next = Math.max(plan.start, plan.start + (Math.floor((cursor - plan.start) / plan.stride) + 1) * plan.stride)
  const d = page.tick === cursor ? page.decisions?.[id] : undefined
  return <>
    <p className="hint">{page.records.toLocaleString()} decisions · {(page.bytes / 1024).toFixed(1)} KiB before compression · ticks {plan.start}–{plan.end} · every {plan.stride}
      {lastTick !== null && ' · recorded through ' + lastTick}</p>
    {page.state === 'limited' && <p className="notice">Recording reached its storage limit. Later ticks have no decision evidence.</p>}
    {lastTick === null ? <p>{terminal ? 'No selected ticks were committed.' : 'Waiting for the first selected tick.'}</p> : <>
      <div className="replay-line">
        <label className="field">Recorded agent
          <select value={id} onChange={e => { const value = Number(e.target.value); setAgent(value); select?.(value) }}>
            {!plan.agents.includes(id) && <option value={id}>Agent {id} · unrecorded</option>}
            {plan.agents.map(i => <option key={i} value={i}>Agent {i}</option>)}
          </select>
        </label>
        <strong>Decision tick {cursor}</strong>
        <div className="button-row">
          <button className="button secondary" disabled={previous < plan.start} onClick={() => setHeld(previous)}>Previous decision</button>
          <button className="button secondary" disabled={next > lastTick} onClick={() => setHeld(next)}>Next decision</button>
          {held !== null && <button className="button quiet" onClick={() => setHeld(null)}>{mapTick == null ? 'Latest decision' : 'Follow map'}</button>}
        </div>
      </div>
      <input type="range" aria-label="Decision tick" min={plan.start} max={lastTick} step={plan.stride}
        value={Math.max(plan.start, Math.min(cursor, lastTick))} onChange={e => setHeld(Number(e.target.value))} />
      {mapTick !== undefined && mapTick !== cursor && <p className="hint">Inspecting a separate tick. The map shows {mapTick === null ? 'the initial state' : 'tick ' + mapTick}.</p>}
      {!plan.agents.includes(id) ? <p>Agent {id} was not selected for recording.</p> :
        cursor < plan.start || cursor > lastTick || (cursor - plan.start) % plan.stride !== 0 ?
          <p>This tick was not recorded. Choose a recorded tick above.</p> :
        page.tick !== cursor ? <p role="status">Loading decision…</p> :
        d ? <Evidence decision={d} agent={d.after} reward={d.reward} /> :
        <p>Agent {id} was no longer alive at this tick. No decision was made.</p>}
    </>}
    {terminal && <div className="button-row">
      {confirm ? <>
        <span>Delete these decisions from the local store? The run, snapshots and existing backups will remain.</span>
        <button className="button secondary" disabled={removing} onClick={() => void remove()}>Confirm deletion</button>
        <button className="button quiet" disabled={removing} onClick={() => setConfirm(false)}>Keep decisions</button>
      </> : <button className="button quiet" onClick={() => setConfirm(true)}>Delete recording</button>}
    </div>}
  </>
}
