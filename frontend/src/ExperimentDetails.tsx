import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { errorMessage, getExperiment, listCheckpoints, listExperimentRuns, removeExperiment, startRun } from './api'
import type { Experiment, ExperimentConfig, Policy, RunReceipt, StartRun } from './api'
import { ExperimentBuilder, GridPreview } from './ExperimentBuilder'
import { eventDescriptions, eventKinds, formProblem, policies } from './experimentForm'
import type { FieldErrors, FormProblem } from './experimentForm'
import { InputField, ProblemNotice, SelectField } from './Fields'
import { statusNames } from './runStream'
import { TraceSetup, useTracePlan } from './TraceSetup'
import { HeadToHead } from './HeadToHead'
import { useCatalog } from './useCatalog'

type LearningMode = 'frozen_evaluation' | 'online_adaptation'

function CheckpointFields({ config, errors, mode, setMode }: {
  mode: LearningMode
  setMode: (mode: LearningMode) => void
  config: ExperimentConfig
  errors: FieldErrors
}) {
  const catalog = useCatalog(listCheckpoints)

  const compatible = catalog.items.filter((checkpoint) =>
    checkpoint.population === config.population && checkpoint.versions.worldRuleset === config.worldRulesetVersion,
  )

  return (
    <>
      <div className="field-grid">
        <SelectField name="mode" label="Run mode" value={mode} error={errors.mode}
          hint={mode === 'frozen_evaluation' ? 'Uses the saved checkpoint with learning and exploration off.' :
            'Allows the policy to learn during the run. Set the exploration rate below.'}
          onChange={(event) => setMode(event.target.value as LearningMode)}>
          <option value="frozen_evaluation">Frozen evaluation</option>
          <option value="online_adaptation">Online adaptation</option>
        </SelectField>
        {mode === 'online_adaptation' && <InputField name="epsilon" label="Exploration (epsilon)" type="number"
          min={0} max={1} step="any" required defaultValue="0.1" error={errors.epsilon} />}
      </div>
      <SelectField name="checkpointId" label="Checkpoint" required defaultValue="" error={errors.checkpointId}
        hint={`Showing checkpoints for ${config.population} agents and world ruleset v${config.worldRulesetVersion}.`}>
        <option value="">Select a registered checkpoint</option>
        {compatible.map((checkpoint) => <option key={checkpoint.id} value={checkpoint.id}>{checkpoint.id}</option>)}
      </SelectField>
      {catalog.loading && <p className="hint" role="status">Loading checkpoints…</p>}
      {catalog.error && <div className="catalog-error">
        <p className="field-error" role="alert">{catalog.error}</p>
        <button type="button" className="button secondary" onClick={catalog.reload}>Reload checkpoints</button>
      </div>}
      {!catalog.loading && !catalog.error && compatible.length === 0 && catalog.nextCursor === null && (
        <p className="hint">{catalog.items.length === 0 ? 'No checkpoints are registered.' : 'No registered checkpoint matches this experiment.'}
          {' '}Register a compatible checkpoint with the storage CLI, then reload the catalog.</p>
      )}
      <div className="button-row">
        {catalog.nextCursor !== null && <button type="button" className="button secondary" disabled={catalog.loading}
          onClick={catalog.loadMore}>Load more checkpoints</button>}
        {!catalog.loading && !catalog.error && <button type="button" className="button quiet" onClick={catalog.reload}>Reload checkpoints</button>}
      </div>
    </>
  )
}

function RunSetup({ experiment, openOnQueue, onQueued }: {
  experiment: Experiment
  openOnQueue: boolean
  onQueued: (run: RunReceipt) => void
}) {
  const [problem, setProblem] = useState<FormProblem | null>(null)
  const [receipt, setReceipt] = useState<RunReceipt | null>(null)
  const [queuing, setQueuing] = useState(false)
  const pending = useRef(false)
  const [policy, setPolicy] = useState<Policy>(experiment.config.policy)
  const [mode, setMode] = useState<LearningMode>('frozen_evaluation')
  const recording = useTracePlan(experiment.config)
  const learned = policy === 'q_learning'

  const adaptive = learned && mode === 'online_adaptation'
  async function queue(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending.current) return
    const values = new FormData(event.currentTarget)
    let command: StartRun = { mode: 'baseline_evaluation' }
    if (learned) {
      const checkpointId = String(values.get('checkpointId') ?? '')
      command = values.get('mode') === 'online_adaptation'
        ? { mode: 'online_adaptation', checkpointId, epsilon: Number(values.get('epsilon')) }
        : { mode: 'frozen_evaluation', checkpointId }
    }
    pending.current = true
    setQueuing(true)
    setProblem(null)
    setReceipt(null)
    try {
      if (policy !== experiment.config.policy) command.policy = policy
      if (!adaptive && recording.plan) command.trace = recording.plan
      const result = await startRun(experiment.id, command)
      setReceipt(result)
      onQueued(result)
      if (openOnQueue) window.location.assign('?run=' + encodeURIComponent(result.id))
    } catch (error) {
      setProblem(formProblem(error))
    } finally {
      pending.current = false
      setQueuing(false)
    }
  }

  return (
    <form className="run-form" onSubmit={queue} onChange={() => { if (problem) setProblem(null) }}>
      <fieldset className="panel fieldset" disabled={queuing}>
        <legend>Run setup</legend>
        <ProblemNotice problem={problem} />
        <SelectField name="run-policy" label="Run policy" value={policy}
          hint="Choose a policy for this run. The saved experiment supplies the scenario and seed."
          onChange={event => { setMode('frozen_evaluation'); setPolicy(event.target.value as Policy) }}>
          {Object.entries(policies).filter(([value]) => experiment.config.worldRulesetVersion === 1 || value !== 'q_learning')
            .map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </SelectField>
        {learned ? <CheckpointFields mode={mode} setMode={setMode} config={experiment.config} errors={problem?.fields ?? {}} />
          : <p className="hint">Baseline evaluation · {policies[policy]}</p>}
        {adaptive ? <p className="hint">Decision recording is unavailable while the policy learns. Choose frozen evaluation to record decisions.</p>
          : <TraceSetup {...recording} />}
        {receipt && <div className="notice success run-receipt">
          <p role="status">Run submitted <code>{receipt.id}</code></p>
          <a className="button primary" href={`?run=${encodeURIComponent(receipt.id)}`}>Open laboratory <span aria-hidden="true">↗</span></a>
        </div>}
        <button type="submit" className="button primary" disabled={queuing || (!adaptive && !!recording.error)}>
          {queuing ? 'Submitting…' : receipt ? 'Queue another run' : 'Queue run'}<span aria-hidden="true">↗</span>
        </button>
      </fieldset>
    </form>
  )
}

type Detail = { data: Experiment | null; error: string | null }

function RunHistory({ id, activity }: { id: string; activity: string }) {
  const read = useCallback((cursor: string | null, signal: AbortSignal) => listExperimentRuns(id, cursor, signal), [id])
  const history = useCatalog(read)
  const previousActivity = useRef(activity)
  const reload = history.reload

  useEffect(() => {
    if (previousActivity.current === activity) return
    previousActivity.current = activity
    reload()
  }, [activity, reload])
  return <section className="panel review" aria-labelledby="history-heading">
    <h3 id="history-heading">Run history</h3>
    {history.loading && <p role="status">Loading runs…</p>}
    {history.error && <p role="alert">{history.error} <button className="button secondary" type="button" onClick={history.reload}>Retry</button></p>}
    {history.items.length > 0 && <ul className="event-list">
      {history.items.map(run => {
        const when = new Date(run.createdAt).toLocaleString()
        const label = policies[run.policy] + ' run on ' + when + ', ID ' + run.id.slice(0, 8)
        return <li key={run.id}>
          <strong>{policies[run.policy]} · {statusNames[run.status]}</strong>
          <time dateTime={run.createdAt}>{when}</time>
          <span><a href={'?run=' + run.id} aria-label={'Laboratory for ' + label}>Laboratory</a>
            {' · '}<a href={'?run=' + run.id + '&view=results'} aria-label={'Results for ' + label}>Results</a></span>
        </li>
      })}
    </ul>}
    {history.nextCursor && <button className="button secondary" type="button" onClick={history.loadMore} disabled={history.loading}>Load more runs</button>}
  </section>
}

function ExperimentActions({ experiment, onEdit, onRemoved }: {
  experiment: Experiment
  onEdit: () => void
  onRemoved: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [error, setError] = useState<string | null>(null)
  const [removing, setRemoving] = useState(false)
  const archive = Boolean(experiment.hasRunHistory)
  const action = archive ? 'Archive' : 'Delete'

  async function remove() {
    setRemoving(true)
    setError(null)
    try {
      await removeExperiment(experiment.id, archive)
      dialog.current?.close()
      onRemoved()
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setRemoving(false)
    }
  }

  return <div className="button-row">
    <button className="button secondary" type="button" onClick={onEdit}>Edit</button>
    {experiment.activeRunId ? <a className="button secondary" href={'?run=' + experiment.activeRunId}>Open active run</a> :
      <button className="button secondary" type="button" onClick={() => {
        setError(null)
        dialog.current?.showModal()
      }}>{action}</button>}
    <dialog className="confirm-dialog" ref={dialog} aria-labelledby="remove-heading"
      onCancel={event => { if (removing) event.preventDefault() }}>
      <h3 id="remove-heading">{action} {experiment.name}?</h3>
      <p>{archive
        ? 'The experiment will move to Archived experiments. Its run links, results, and exports will stay available.'
        : 'This permanently removes the experiment and its saved revisions.'}</p>
      {error && <p className="notice error" role="alert">{error}</p>}
      <div className="button-row">
        <button className="button secondary" type="button" autoFocus disabled={removing} onClick={() => dialog.current?.close()}>Cancel</button>
        <button className="button danger" type="button" disabled={removing} onClick={() => { void remove() }}>{action} experiment</button>
      </div>
    </dialog>
  </div>
}

export function ExperimentDetails({ id, laboratory = false, onRevised, onRemoved }: {
  id: string
  laboratory?: boolean
  onRevised: (experiment: Experiment) => void
  onRemoved: () => void
}) {
  const [detail, setDetail] = useState<Detail>({ data: null, error: null })
  const [attempt, retry] = useState(0)
  const [editing, setEditing] = useState(false)
  const [lastQueued, setLastQueued] = useState<string | null>(null)
  const focusHeading = useRef(false)
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    if (!focusHeading.current) return
    if (editing) document.getElementById('workspace-title')?.focus()
    else heading.current?.focus()
    focusHeading.current = false
  }, [editing])

  useEffect(() => {
    const controller = new AbortController()
    void getExperiment(id, controller.signal).then(
      (data) => { if (!controller.signal.aborted) setDetail({ data, error: null }) },
      (error: unknown) => {
        if (!controller.signal.aborted) setDetail(current => current.data ? current : { data: null, error: errorMessage(error) })
      },
    )
    return () => controller.abort()
  }, [id, attempt])

  const experiment = detail.data
  const activeRunId = experiment?.activeRunId

  useEffect(() => {
    if (!activeRunId || editing) return
    const timeout = window.setTimeout(() => retry(count => count + 1), 2500)
    return () => window.clearTimeout(timeout)
  }, [activeRunId, attempt, editing])

  function queued(run: RunReceipt) {
    setLastQueued(run.id)
    setDetail(current => current.data ? {
      ...current, data: { ...current.data, hasRunHistory: true, activeRunId: current.data.activeRunId ?? run.id },
    } : current)
    retry(count => count + 1)
  }
  if (!experiment) return (
    <div className="workspace-heading">
      <div><h2 id="workspace-title">Experiment</h2>
        {detail.error ? <><p className="field-error" role="alert">{detail.error}</p>
          <button className="button secondary" type="button" onClick={() => {
            setDetail({ data: null, error: null })
            retry((value) => value + 1)
          }}>Retry experiment</button></> : <p role="status">Loading experiment…</p>}
      </div>
    </div>
  )

  const { config } = experiment
  const active = experiment.state === undefined || experiment.state === 'active'
  if (editing && active) return <ExperimentBuilder initial={experiment} onSaved={onRevised} onCancel={() => {
    focusHeading.current = true
    setEditing(false)
  }} />
  const setup = active ? <><HeadToHead key={experiment.id + "-pair"} experiment={experiment} /><RunSetup key={experiment.id} experiment={experiment} openOnQueue={laboratory} onQueued={queued} /></> : null
  return (
    <div className="builder">
      <div className="workspace-heading"><div>
        <h2 id="workspace-title" tabIndex={-1} ref={heading}>{experiment.name}</h2>
        {active ? <p>{experiment.activeRunId ? 'Finish or cancel the active run before removing this experiment.' :
          'Review the saved configuration before submitting a run.'}</p> : (
          <p>{experiment.state === 'archived' ? 'Archived experiment.' : 'Saved run configuration.'}
            {experiment.currentExperimentId && experiment.currentExperimentId !== id && (
              <> <a href={'?experiment=' + experiment.currentExperimentId}>Open current experiment</a></>
            )}</p>
        )}
      </div>
        {active && <ExperimentActions experiment={experiment} onEdit={() => {
          focusHeading.current = true
          setEditing(true)
        }} onRemoved={onRemoved} />}
      </div>
      {laboratory && setup}
      <div className="editor-layout">
        <section className="panel review" aria-labelledby="saved-configuration">
          <h3 id="saved-configuration">Saved configuration</h3>
          <dl className="config-summary">
            <div><dt>Seed</dt><dd><code>{config.seed}</code></dd></div>
            <div><dt>Policy</dt><dd>{policies[config.policy]}</dd></div>
            {config.worldRulesetVersion !== 1 && <div><dt>Food regrowth</dt><dd>{config.seasonalRegrowth ? 'Seasonal' : 'Constant'} · World ruleset v{config.worldRulesetVersion}</dd></div>}
            {config.movementEnergyCost !== undefined && <div><dt>Travel cost</dt><dd>{config.movementEnergyCost} energy per move</dd></div>}
            <div><dt>Energy cap</dt><dd>{config.energyCap}</dd></div>
            <div><dt>Starting energy</dt><dd>{config.initialEnergy}</dd></div>
            <div><dt>Starting credits</dt><dd>{config.initialMoney}</dd></div>
            <div><dt>Snapshot interval</dt><dd>{config.snapshotEvery} ticks</dd></div>
          </dl>
          <details>
            <summary>Versioned configuration and hash</summary>
            <p><code className="identifier">{experiment.configSha256}</code></p>
            <pre>{JSON.stringify(config, null, 2)}</pre>
          </details>
        </section>
        <GridPreview {...config} />
      </div>
      <section className="panel review" aria-labelledby="saved-events">
        <h3 id="saved-events">Event schedule</h3>
        {config.events.length === 0 ? <p className="hint">No events scheduled.</p> : (
          <ul className="event-list">
            {config.events.map((event) => <li key={event.eventId}>
              <strong>{event.eventId}</strong><span>{eventKinds[event.kind]}</span>
              <span>Starts at tick {event.trigger} · {event.duration} ticks</span>
              <span>{eventDescriptions[event.kind]}</span>
            </li>)}
          </ul>
        )}
      </section>
      {!laboratory && setup}
      {experiment.hasRunHistory && <RunHistory id={experiment.id} activity={(lastQueued ?? '') + ':' + (activeRunId ?? '')} />}
    </div>
  )
}
