import { recordingStride } from './recordingStride'
import { useState } from 'react'
import { errorMessage, launchPair, listCheckpoints } from './api'
import type { Experiment, MatchChoice, Policy } from './api'
import { policies } from './experimentForm'
import { useCatalog } from './useCatalog'

function Checkpoints({ experiment, side, choose }: {
  experiment: Experiment; side: string; choose: (id: string) => void
}) {
  const catalog = useCatalog(listCheckpoints)
  const items = catalog.items.filter(c => c.population === experiment.config.population &&
    c.versions.worldRuleset === experiment.config.worldRulesetVersion)
  return <>
    <label className="field">{side} frozen checkpoint
      <select required defaultValue="" onChange={e => choose(e.target.value)}>
        <option value="">Choose a checkpoint</option>
        {items.map(c => <option key={c.id} value={c.id}>{c.id}</option>)}
      </select>
    </label>
    {catalog.loading && <p>Loading checkpoints…</p>}
    {catalog.error && <button type="button" onClick={catalog.reload}>Retry checkpoints</button>}
    {catalog.nextCursor && <button type="button" onClick={catalog.loadMore}>More checkpoints</button>}
    {!catalog.loading && !items.length && <p>No matching checkpoints on these pages.</p>}
  </>
}

export function HeadToHead({ experiment }: { experiment: Experiment }) {
  const [left, setLeft] = useState<MatchChoice>({ policy: 'heuristic' })
  const [right, setRight] = useState<MatchChoice>({ policy: 'random' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { population, duration, seed, worldRulesetVersion } = experiment.config
  const agents = Array.from({ length: Math.min(50, population) }, (_, i) => i)
  const stride = recordingStride(duration, agents.length)
  function choice(side: string, value: MatchChoice, change: (v: MatchChoice) => void) {
    return <div>
      <label className="field">{side} policy
        <select value={value.policy} onChange={e => change({ policy: e.target.value as Policy })}>
          {Object.entries(policies).filter(([id]) => id !== 'q_learning' || worldRulesetVersion === 1)
            .map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      {value.policy === 'q_learning' && <Checkpoints side={side} experiment={experiment}
        choose={checkpointId => change({ ...value, checkpointId })} />}
    </div>
  }
  async function launch() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const pair = await launchPair(experiment.id, {
        reference: left, candidate: right, trace: { agents, start: 0, end: duration - 1, stride },
      })
      window.location.assign('?view=compare&mode=decisions&reference=' + pair.reference + '&candidate=' + pair.candidate)
    } catch (e) {
      setError(errorMessage(e))
      setBusy(false)
    }
  }
  return <details className="panel duel-launch">
    <summary>Run head-to-head</summary>
    <form onSubmit={e => { e.preventDefault(); void launch() }}>
      <fieldset disabled={busy}>
        <legend>Two policies · Seed {seed} · {duration} ticks</legend>
        <div className="comparison-columns">
          {choice('Reference', left, setLeft)}
          {choice('Candidate', right, setRight)}
        </div>
        <p>Both runs record decisions locally for agents 0–{agents.length - 1} {stride === 1 ? 'every tick' : 'every ' + stride + ' ticks'}.
          {(stride > 1 || population > 50) && ' Sampling limits can hide an earlier difference.'}</p>
        {error && <p role="alert">{error}</p>}
        <button className="button primary" type="submit">{busy ? 'Queuing…' : 'Run comparison'}</button>
      </fieldset>
    </form>
  </details>
}
