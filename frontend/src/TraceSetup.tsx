import { recordingStride } from './recordingStride'
import { useState } from 'react'
import type { ExperimentConfig } from './api'
import { InputField, SelectField } from './Fields'

export function useTracePlan({ population, duration }: ExperimentConfig) {
  const [enabled, enable] = useState(false)
  const [all, setAll] = useState(population <= 50)
  const [ids, setIds] = useState('0')
  const [range, setRange] = useState({ start: '0', end: String(duration - 1),
    stride: String(recordingStride(duration, population <= 50 ? population : 1)) })
  const agents = all ? Array.from({ length: population }, (_, i) => i) : ids.split(',').map(Number)
  const start = Number(range.start), end = Number(range.end), stride = Number(range.stride)
  const count = (1 + Math.floor((end - start) / stride)) * agents.length
  let error = ''
  if (enabled) {
    if ((!all && !/^\s*\d+(\s*,\s*\d+)*\s*$/.test(ids)) || new Set(agents).size !== agents.length ||
      agents.length > 50 || agents.some(i => i >= population)) error = 'Choose up to 50 distinct IDs from 0 to ' + (population - 1) + '.'
    else if (Object.values(range).some(v => !/^\d+$/.test(v)) || start > end || end >= duration || stride < 1 || stride > 10000)
      error = 'Use whole ticks from 0 to ' + (duration - 1) + ' in order and a positive interval up to 10,000.'
    else if (count > 10000) error = 'Over 10,000 decisions. Increase the interval or select fewer ticks or agents.'
  }
  return { enabled, enable, all, setAll, ids, setIds, range, setRange, count, error, population, duration,
    plan: enabled && !error ? { agents, start, end, stride } : null }
}

export function TraceSetup(p: ReturnType<typeof useTracePlan>) {
  return <div className="trace-setup">
    <label><input type="checkbox" checked={p.enabled} onChange={e => p.enable(e.target.checked)} /> Record agent decisions</label>
    {p.enabled && <>
      <SelectField name="scope" label="Agents to record" value={p.all ? 'all' : 'selected'}
        onChange={e => p.setAll(e.target.value === 'all')}>
        <option value="all" disabled={p.population > 50}>All agents · {p.population} (max 50)</option>
        <option value="selected">Selected agents</option>
      </SelectField>
      {!p.all && <InputField name="agent-ids" label="Agent IDs" maxLength={250} value={p.ids}
        hint={'Separate IDs with commas. Available IDs are 0–' + (p.population - 1) + '.'}
        onChange={e => p.setIds(e.target.value)} />}
      <div className="trace-range">
        {(['start', 'end', 'stride'] as const).map((key, i) =>
          <InputField key={key} name={'trace-' + key} label={['First tick', 'Last tick', 'Every N ticks'][i]}
            type="number" required min={i === 2 ? 1 : 0} max={i === 2 ? 10000 : p.duration - 1} value={p.range[key]}
            onChange={e => p.setRange({ ...p.range, [key]: e.target.value })} />)}
      </div>
      {p.error ? <p className="field-error" role="alert">{p.error}</p> :
        <p className="hint" role="status">Up to {p.count.toLocaleString()} decisions · about {(p.count / 1024).toFixed(2)} MiB at 1 KiB each.
          Recording stops at 16 MiB. Decisions stay on this device until deleted.</p>}
    </>}
  </div>
}
