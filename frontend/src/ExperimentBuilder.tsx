import { useEffect, useRef, useState } from 'react'
import type { CSSProperties, FormEvent } from 'react'
import { createExperiment, reviseExperiment } from './api'
import type { EventKind, Experiment, ExperimentDraft, MarketFactor, ScheduledEvent } from './api'
import {
  defaults, eventDescriptions, eventKinds, formProblem, localFields, marketFactors, maxEvents, policies, readDraft, regionFields, villageExample,
} from './experimentForm'
import type { FieldErrors, FormProblem } from './experimentForm'
import { InputField, ProblemNotice, SelectField } from './Fields'
import { marketCell } from './worldGeometry'

const scenarioFields = [
  { key: 'width', label: 'Grid width', min: 10, max: 100 },
  { key: 'height', label: 'Grid height', min: 10, max: 100 },
  { key: 'population', label: 'Population', min: 10, max: 500 },
  { key: 'duration', label: 'Maximum ticks', min: 100, max: 10000 },
] as const

const initialFields = [
  { key: 'energyCap', label: 'Energy cap', min: 1, max: Number.MAX_SAFE_INTEGER },
  { key: 'initialEnergy', label: 'Starting energy', min: 1, max: Number.MAX_SAFE_INTEGER },
  { key: 'initialMoney', label: 'Starting credits', min: 0, max: Number.MAX_SAFE_INTEGER },
  { key: 'snapshotEvery', label: 'Snapshot interval (ticks)', min: 1, max: 10000 },
] as const

type Preview = { [Key in keyof typeof defaults]: number }

export function GridPreview({ width, height, population, duration }: Pick<Preview, 'width' | 'height' | 'population' | 'duration'>) {
  const valid = Number.isInteger(width) && width >= 10 && width <= 100 && Number.isInteger(height) && height >= 10 && height <= 100
  const [marketX, marketY] = marketCell(width, height)
  const geometry = valid ? {
    '--columns': width, '--rows': height,
    '--market-x': marketX, '--market-y': marketY,
  } as CSSProperties : undefined
  return (
    <aside className="world-preview" aria-label="World dimensions">
      <header className="world-preview-heading">
        <h3>World preview</h3>
        {valid && <span className="preview-key">Market ({marketX}, {marketY})</span>}
      </header>
      <div className="grid-stage">
        {valid ? <div className="grid-paper" style={geometry} aria-hidden="true" /> : <span>Enter valid grid dimensions</span>}
      </div>
      <dl className="world-stats">
        <div><dt>Grid</dt><dd>{valid ? `${width} × ${height}` : '—'}</dd></div>
        <div><dt>Agents</dt><dd>{population >= 10 && population <= 500 ? population : '—'}</dd></div>
        <div><dt>Maximum ticks</dt><dd>{duration >= 100 && duration <= 10000 ? duration.toLocaleString() : '—'}</dd></div>
      </dl>
    </aside>
  )
}

function RatioFields({ path, label, errors, numerator = 1, denominator = 1 }: {
  path: string; label: string; errors: FieldErrors; numerator?: number; denominator?: number
}) {
  return (
    <div className="ratio-fields" role="group" aria-label={label}>
      <span>{label}</span>
      <div className="field-grid">
        <InputField name={`${path}.numerator`} label="Numerator" type="number" min={0} max={1000}
          defaultValue={numerator} required error={errors[`${path}.numerator`]} />
        <InputField name={`${path}.denominator`} label="Denominator" type="number" min={1} max={1000}
          defaultValue={denominator} required error={errors[`${path}.denominator`]} />
      </div>
    </div>
  )
}

function EventFields({ id, index, initial, errors, onRemove }: {
  id: number; index: number; initial?: ScheduledEvent; errors: FieldErrors; onRemove: () => void
}) {
  const [kind, setKind] = useState<EventKind>(initial?.kind ?? 'scarcity')
  const row = useRef<HTMLFieldSetElement>(null)
  const path = `config.events.${index}`
  useEffect(() => { if (!initial) row.current?.querySelector('select')?.focus() }, [initial])
  return (
    <fieldset className="scheduled-event" ref={row}>
      <legend>Event {index + 1}</legend>
      <div className="event-controls">
        <button type="button" className="button quiet" aria-label={`Remove event ${index + 1}`} onClick={onRemove}>Remove</button>
      </div>
      <div className="field-grid event-main">
        <SelectField name={`${path}.kind`} label="Event type" value={kind} required hint={eventDescriptions[kind]} error={errors[`${path}.kind`]}
          onChange={(event) => setKind(event.target.value as EventKind)}>
          {Object.entries(eventKinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </SelectField>
        <InputField name={`${path}.eventId`} label="Event ID" defaultValue={initial?.eventId ?? `event-${id}`} required
          maxLength={64} pattern={'[A-Za-z0-9._\\-]+'} error={errors[`${path}.eventId`]} />
        <InputField name={`${path}.trigger`} label="Start tick" type="number" required min={0} max={9999}
          defaultValue={initial?.trigger ?? 50} error={errors[`${path}.trigger`]} />
        <InputField name={`${path}.duration`} label="Duration (ticks)" type="number" required min={1} max={10000}
          defaultValue={initial?.duration ?? 20} error={errors[`${path}.duration`]} />
      </div>
      {kind === 'economic_crisis' ? (
        <div className="field-grid event-factors">
          {(Object.keys(marketFactors) as MarketFactor[]).map((key) =>
            <RatioFields key={key} path={`${path}.market.${key}`} label={marketFactors[key]} errors={errors}
              {...(initial?.kind === kind ? initial.market?.[key] : undefined)} />)}
        </div>
      ) : (
        <RatioFields key={kind === 'recovery' ? 'recovery' : 'shortage'} path={`${path}.regeneration`}
          label="Regeneration multiplier" errors={errors} numerator={(initial?.kind === kind ? initial.regeneration?.numerator : undefined) ?? (kind === 'recovery' ? 2 : 1)}
          denominator={(initial?.kind === kind ? initial.regeneration?.denominator : undefined) ?? (kind === 'recovery' ? 1 : 2)} />
      )}
      {kind === 'localized_shortage' && (
        <div role="group" aria-label="Affected grid region">
          <p className="hint">The minimum cell is included. The maximum edge is excluded.</p>
          <div className="field-grid event-main">
            {regionFields.map((key) => {
              const maximum = key.endsWith('Max')
              return <InputField key={key} name={`${path}.region.${key}`} label={`${key[0].toUpperCase()} ${maximum ? 'max' : 'min'}`}
                type="number" required min={maximum ? 1 : 0} max={100} defaultValue={(initial?.kind === kind ? initial.region?.[key] : undefined) ?? (maximum ? 5 : 0)}
                error={errors[`${path}.region.${key}`]} />
            })}
          </div>
        </div>
      )}
    </fieldset>
  )
}

export function ExperimentBuilder({ onSaved, initial, onCancel }: {
  onSaved: (value: Experiment) => void
  initial?: Experiment
  onCancel?: () => void
}) {
  const initialEvents = initial?.config.events
  const [events, setEvents] = useState<number[]>(() => initialEvents?.map((_, index) => index + 1) ?? [])
  const nextEvent = useRef(events.length + 1)
  const pending = useRef(false)
  const addButton = useRef<HTMLButtonElement>(null)
  const focusAfterRemoval = useRef(false)
  const [preview, setPreview] = useState<Preview>(initial?.config ?? defaults)
  const [problem, setProblem] = useState<FormProblem | null>(null)
  const [saving, setSaving] = useState(false)
  const errors = problem?.fields ?? {}

  useEffect(() => {
    if (focusAfterRemoval.current) addButton.current?.focus()
    focusAfterRemoval.current = false
  }, [events.length])

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending.current) return
    const draft = readDraft(new FormData(event.currentTarget), events.length)
    if (initial) {
      const { worldRulesetVersion, seasonalRegrowth, movementEnergyCost } = initial.config
      draft.config = { ...draft.config, worldRulesetVersion, seasonalRegrowth, movementEnergyCost }
    }
    const fields = localFields(draft)
    if (Object.keys(fields).length) {
      setProblem({ message: 'Check the highlighted fields.', fields })
      return
    }
    void saveDraft(draft)
  }

  async function saveDraft(draft: ExperimentDraft) {
    if (pending.current) return
    setProblem(null)
    pending.current = true
    setSaving(true)
    try {
      onSaved(await (initial ? reviseExperiment(initial.id, draft) : createExperiment(draft)))
    } catch (error) {
      setProblem(formProblem(error, draft))
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  function revise(form: HTMLFormElement) {
    if (problem) setProblem(null)
    const values = new FormData(form)
    setPreview({ ...defaults, width: Number(values.get('config.width')),
      height: Number(values.get('config.height')), population: Number(values.get('config.population')),
      duration: Number(values.get('config.duration')) })
  }

  return (
    <form aria-labelledby="workspace-title" className="builder" onSubmit={save} onChange={(event) => revise(event.currentTarget)}>
      <div className="workspace-heading">
        <div><h2 id="workspace-title" tabIndex={-1}>{initial ? 'Edit experiment' : 'New experiment'}</h2>
          <p>{initial ? 'Save a new revision for future runs.' : 'Set the world, policy, and starting conditions for a reproducible run.'}</p>
        </div>
        <div className="button-row">
          {onCancel && <button className="button secondary" type="button" onClick={onCancel} disabled={saving}>Cancel edit</button>}
          <button className="button primary" type="submit" disabled={saving}>{saving ? 'Saving…' : initial ? 'Save changes' : 'Save experiment'}</button>
        </div>
      </div>
      <ProblemNotice problem={problem} />
      <div className="editor-layout">
        <fieldset className="panel fieldset" disabled={saving}>
          <legend>Scenario</legend>
          <InputField name="name" label="Experiment name" defaultValue={initial?.name} required maxLength={120} placeholder="e.g. Resource scarcity study" error={errors.name} />
          <div className="field-grid">
            {scenarioFields.map(({ key, ...field }) => <InputField {...field} key={key} name={`config.${key}`}
              type="number" required defaultValue={initial?.config[key] ?? defaults[key]} error={errors[`config.${key}`]} />)}
            <InputField name="config.seed" label="Seed" inputMode="numeric" required defaultValue={initial?.config.seed ?? '42'} maxLength={20}
              pattern="0|[1-9][0-9]{0,19}" hint="Unsigned 64-bit decimal" error={errors['config.seed']} />
            <SelectField name="config.policy" label="Policy" defaultValue={initial?.config.policy ?? 'random'} error={errors['config.policy']}>
              {Object.entries(policies).filter(([value]) => (!initial || initial.config.worldRulesetVersion === 1) || value !== 'q_learning')
                .map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </SelectField>
          </div>
        </fieldset>
        <div className="editor-sidebar">
          <GridPreview {...preview} />
          {!initial && <section className="panel example-panel" aria-labelledby="village-example-title">
            <div>
              <h3 id="village-example-title">Village example</h3>
              <p className="hint">10 rule-based agents · 100 ticks</p>
            </div>
            <button className="button secondary" type="button" disabled={saving}
              onClick={() => { void saveDraft(villageExample) }}>Save Village example</button>
          </section>}
        </div>
      </div>
      <fieldset className="panel fieldset" disabled={saving}>
        <legend>Initial conditions and sampling</legend>
        <div className="field-grid four-fields">
          {initialFields.map(({ key, ...field }) => <InputField {...field} key={key} name={`config.${key}`}
            type="number" required defaultValue={initial?.config[key] ?? defaults[key]} error={errors[`config.${key}`]} />)}
        </div>
      </fieldset>
      <fieldset className="panel fieldset schedule" disabled={saving}>
        <legend>Event schedule</legend>
        {events.length === 0 && <p className="hint">No events scheduled.</p>}
        {events.map((id, index) => <EventFields key={id} id={id} index={index} initial={initialEvents?.[id - 1]} errors={errors} onRemove={() => {
          setProblem(null)
          focusAfterRemoval.current = true
          setEvents((previous) => previous.filter((value) => value !== id))
        }} />)}
        <button className="button secondary" type="button" ref={addButton} disabled={events.length >= maxEvents} onClick={() => {
          while (initialEvents?.some(event => event.eventId === 'event-' + nextEvent.current)) nextEvent.current++
          const id = nextEvent.current++
          setEvents((previous) => [...previous, id])
        }}><span aria-hidden="true">+</span> Add event</button>
        {events.length >= maxEvents && <p className="hint">This schedule has the maximum of {maxEvents} events.</p>}
      </fieldset>
    </form>
  )
}
