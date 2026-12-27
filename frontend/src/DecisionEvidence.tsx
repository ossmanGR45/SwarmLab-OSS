import type { AgentSnapshot } from './api'
import './decisionReplay.css'

const rules: Record<string, string> = {
  eat: 'Energy is at or below 50 and food is available to eat.',
  harvest: 'Fewer than three food units remain. Harvest is available.',
  buy: 'Fewer than three food units remain. Buy is the first available supply action.',
  work: 'Credits are below five and work is available.',
  sell: 'Inventory exceeds five food units and selling is legal.',
  seek_food: 'Low inventory. Take the first legal move toward adjacent food.',
  approach_market: 'Low credits. Move closer to the market.',
  search: 'Low energy and no way to eat, harvest or buy. Take the first legal move.',
  fallback: 'No earlier rule matched. Rest if possible, otherwise wait.',
}

export interface Decision {
  row: number | null
  rule?: string | null
  blocked?: Record<string, string>
  market?: { food: number; treasury: number; jobs: number } | null
  marketPosition?: [number, number]
  foodCapacity?: number
  age?: number
  energy: number
  food: number
  position: [number, number]
  money: number
  marketInRange: boolean
  foodHere: number
  adjacentFood: Record<string, number>
  legal: [string, number | null][]
  intended: string
  executed: string
  conflict: string | null
  rewards: Record<string, number>
}

function label(action: string) {
  return action[0].toUpperCase() + action.slice(1).replaceAll('_', ' ')
}

export function Evidence({ decision: d, agent, reward }: {
  decision: Decision
  agent: Pick<AgentSnapshot, 'position' | 'money' | 'alive' | 'energy' | 'food'>
  reward: number | undefined
}) {
  const ranked = d.legal.filter((pair): pair is [string, number] => pair[1] !== null).sort((a, b) => b[1] - a[1])
  const scale = Math.max(...ranked.map(([, value]) => Math.abs(value))) || 1
  return <>
    <div className="replay-outcome" role="status">
      <strong>{label(d.executed)}{!agent.alive && ' · Died'}</strong>
      <span>Energy {d.energy} → {agent.energy}</span>
      <span>Food {d.food} → {agent.food}</span>
    </div>
    {d.conflict && <p className="notice">{label(d.intended)} became unavailable during resolution ({d.conflict}). Executed {label(d.executed)} instead.</p>}
    {!agent.alive && <p className="hint">Energy reached zero. Death settlement clears remaining food and credits.</p>}
    {d.row === null ? <>
      <h3>{d.rule ? 'Rule-based' : 'Random'} · {label(d.intended)}</h3>
      <p>{d.rule ? rules[d.rule] : 'Uniform draw from ' + d.legal.length + ' legal actions. Each had the same chance.'}</p>
      <p className="hint">Legal actions · {d.legal.map(([name]) => label(name)).join(', ')}</p>
    </> : <>
    <div className="replay-line">
      <h3>Legal actions</h3>
      <span className="hint">Q-table row {d.row}</span>
    </div>
    <table className="q-ranking">
      <thead><tr><th>Action</th><th>Choice</th><th>Q-value</th></tr></thead>
      <tbody>{ranked.map(([name, value]) => <tr key={name} className={name === d.intended ? 'chosen' : ''}>
        <th scope="row">{label(name)}</th>
        <td>{name === d.intended ? 'Chosen' : ''}</td>
        <td><span aria-hidden="true" className="q-axis">
          <i style={{ left: (50 + 50 * Math.min(0, value / scale)) + '%', width: Math.abs(value / scale) * 50 + '%' }} />
        </span><span className="q-value">{value.toFixed(4)}</span></td>
      </tr>)}</tbody>
    </table>
    <p className="hint">The frozen policy picks the highest estimated return. Ties follow action order. Values are rounded to four decimals.</p>
    </>}
    {d.blocked && <details><summary>Unavailable actions ({Object.keys(d.blocked).length})</summary>
      <dl className="lab-values">{Object.entries(d.blocked).map(([name, why]) =>
        <div key={name}><dt>{label(name)}</dt><dd>{why}</dd></div>)}</dl>
    </details>}
    <details>
      <summary>Observation and outcome</summary>
      <dl className="lab-values">
        <div><dt>Cell before → after</dt><dd>{d.position.join(', ')} → {agent.position.join(', ')}</dd></div>
        <div><dt>Credits before → after</dt><dd>{d.money} → {agent.money}</dd></div>
        <div><dt>Food on cell before</dt><dd>{d.foodHere}</dd></div>
        <div><dt>Adjacent food before</dt><dd>{Object.entries(d.adjacentFood).map(([move, n]) =>
          label(move.slice(5)) + ' ' + n).join(', ')}</dd></div>
        {d.market && <>
          <div><dt>Age · capacity</dt><dd>{d.age} · {d.foodCapacity}</dd></div>
          <div><dt>Market cell</dt><dd>{d.marketPosition?.join(', ')}</dd></div>
          <div><dt>Food · treasury · jobs</dt><dd>{d.market.food} · {d.market.treasury} · {d.market.jobs}</dd></div>
        </>}
        <div><dt>Market in range before</dt><dd>{d.marketInRange ? 'Yes' : 'No'}</dd></div>
        <div><dt>Intended → executed</dt><dd>{label(d.intended)} → {label(d.executed)}</dd></div>
        <div><dt>Conflict</dt><dd>{d.conflict ?? 'None'}</dd></div>
        <div><dt>Tick reward</dt><dd>{reward?.toFixed(3) ?? 'Unavailable'}</dd></div>
        {Object.entries(d.rewards).map(([name, value]) =>
          <div key={name}><dt>{label(name)} reward</dt><dd>{value.toFixed(3)}</dd></div>)}
      </dl>
    </details>
  </>
}
