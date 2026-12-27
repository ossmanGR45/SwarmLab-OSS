import { useCallback, useState } from 'react'
import { listRunCatalog } from './api'
import type { RunCatalogEntry } from './api'
import { policies } from './experimentForm'
import { statusNames } from './runStream'
import { useCatalog } from './useCatalog'

export const comparisonLimit = 12
export type ComparisonSide = 'reference' | 'candidate'
export type SelectedRuns = Record<ComparisonSide, RunCatalogEntry[]>

const sides = ['reference', 'candidate'] as const
const titles: Record<ComparisonSide, string> = { reference: 'Reference', candidate: 'Candidate' }

function runDetails(run: RunCatalogEntry) {
  return `Run #${run.ordinal} · ${policies[run.policy]} · Seed ${run.seed}`
}

export function ComparisonRunPickers({ filter, selection, disabled, add, remove, limit = comparisonLimit }: {
  limit?: number
  filter: string
  selection: SelectedRuns
  disabled: boolean
  add: (side: ComparisonSide, run: RunCatalogEntry) => void
  remove: (side: ComparisonSide, id: string) => void
}) {
  const read = useCallback((cursor: string | null, signal: AbortSignal) =>
    listRunCatalog(cursor, signal, filter), [filter])
  const catalog = useCatalog(read)
  const [draft, setDraft] = useState<Record<ComparisonSide, string>>({ reference: '', candidate: '' })
  const used = new Set([...selection.reference, ...selection.candidate].map(run => run.id))
  return <>
    <div className="comparison-columns">
      {sides.map(side => {
        const title = titles[side]
        const picked = selection[side]
        const available = catalog.items.find(run => run.id === draft[side] && !used.has(run.id))
        return <fieldset className="comparison-picker" key={side} disabled={disabled} tabIndex={-1}>
          <legend>{title} runs</legend>
          <div className="comparison-picker-controls">
            <div className="field">
              <label htmlFor={`comparison-${side}`}>Add {side} run</label>
              <select id={`comparison-${side}`} value={available ? draft[side] : ''} aria-describedby="comparison-run-help"
                disabled={catalog.items.length === 0 || picked.length >= limit}
                onChange={event => setDraft(previous => ({ ...previous, [side]: event.target.value }))}>
                <option value="">Choose a saved run</option>
                {catalog.items.map(run => <option key={run.id} value={run.id} disabled={used.has(run.id)}>
                  {run.experimentName} · {runDetails(run)} · {statusNames[run.status]}
                </option>)}
              </select>
            </div>
            <button type="button" className="button secondary" aria-label={`Add selected ${side} run`}
              disabled={!available || picked.length >= limit}
              onClick={event => {
                if (!available) return
                event.currentTarget.closest('fieldset')?.focus()
                add(side, available)
                setDraft(previous => ({
                  reference: previous.reference === available.id ? '' : previous.reference,
                  candidate: previous.candidate === available.id ? '' : previous.candidate,
                }))
              }}>Add</button>
          </div>
          {picked.length > 0 && <ul className="comparison-selected">
            {picked.map(run => <li key={run.id}>
              <div><strong>{run.experimentName}</strong><p className="hint">{runDetails(run)} · {statusNames[run.status]}</p></div>
              <button className="button secondary" type="button"
                aria-label={`Remove ${run.experimentName} run #${run.ordinal} from ${side}`}
                onClick={event => {
                  event.currentTarget.closest('fieldset')?.focus()
                  remove(side, run.id)
                }}>Remove</button>
            </li>)}
          </ul>}
          {picked.length === limit && limit > 1 && <p className="hint">This group has 12 runs.</p>}
        </fieldset>
      })}
    </div>
    {catalog.loading && <p className="hint" role="status">Loading saved runs…</p>}
    {catalog.error && <div className="catalog-error">
      <p className="field-error" role="alert">{catalog.error}</p>
      <button className="button secondary" type="button" onClick={catalog.reload}>Reload runs</button>
    </div>}
    {!catalog.loading && !catalog.error && catalog.items.length === 0 && <p className="hint" role="status">
      {filter ? 'No saved runs match this experiment name.' : 'Run an experiment to add it to this list.'}
    </p>}
    {catalog.nextCursor && <div><button className="button secondary" type="button"
      disabled={catalog.loading} onClick={catalog.loadMore}>Load more runs</button></div>}
  </>
}
