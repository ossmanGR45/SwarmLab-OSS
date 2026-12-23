import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { listExperiments } from './api'
import type { Experiment } from './api'
import { ExperimentBuilder } from './ExperimentBuilder'
import { ExperimentDetails } from './ExperimentDetails'
import { policies } from './experimentForm'
import { RunComparison } from './RunComparison'
import { RunLaboratory } from './RunLaboratory'
import { RunResults } from './RunResults'
import { Settings } from './Settings'
import { useCatalog } from './useCatalog'
import './styles.css'

const DecisionReplay = lazy(() => import('./DecisionReplay'))

function readSelection(params: URLSearchParams) {
  const id = params.get('experiment')
  return {
    id: id && /^[0-9a-f]{32}$/.test(id) ? id : null,
    archived: params.get('archived') === '1',
  }
}

export function App() {
  const params = new URLSearchParams(typeof window === 'undefined' ? '' : window.location.search)
  const runId = params.get('run')
  const view = params.get('view')
  const comparing = view === 'compare'
  const settings = view === 'settings'
  const laboratory = view === 'laboratory'
  const replay = view === 'decision-replay' && runId === null
  const inWorkspace = runId === null && !comparing && !settings && !replay
  const activePage = settings ? 'settings' : comparing ? 'compare' : laboratory || runId !== null ? 'laboratory' : 'experiments'
  const [highContrast, setHighContrast] = useState(() =>
    typeof window !== 'undefined' && window.localStorage.getItem('swarmlab-high-contrast') === 'true',
  )
  useEffect(() => {
    document.documentElement.toggleAttribute('data-high-contrast', highContrast)
    window.localStorage.setItem('swarmlab-high-contrast', String(highContrast))
  }, [highContrast])

  return (
    <>
      <a className="skip-link" href="#workspace">Skip to workspace</a>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="brand" href="?">
            <span className="brand-mark" aria-hidden="true" />
            <h1>SwarmLab</h1>
          </a>
          <nav className="topbar-nav" aria-label="Main navigation">
            <a className="topbar-link" href="?" aria-current={activePage === 'experiments' ? 'page' : undefined}>Experiments</a>
            <a className="topbar-link" href="?view=laboratory" aria-current={activePage === 'laboratory' ? 'page' : undefined}>Laboratory</a>
            <a className="topbar-link" href="?view=compare" aria-current={activePage === 'compare' ? 'page' : undefined}>Compare runs</a>
            <a className="topbar-link" href="?view=settings" aria-current={activePage === 'settings' ? 'page' : undefined}>Settings</a>
          </nav>
          <span className="product-context">Local workspace</span>
        </div>
      </header>
      {inWorkspace ? <ExperimentWorkspace laboratory={laboratory} initial={readSelection(params)} /> : (
        <main>
          <div id="workspace" className="container lab-container" tabIndex={-1}>
            {replay ? <Suspense fallback={<p role="status">Loading recording…</p>}><DecisionReplay /></Suspense>
              : settings ? <Settings highContrast={highContrast} onContrastChange={setHighContrast} /> : comparing
              ? <RunComparison initialReference={params.get('reference') ?? ''} initialCandidate={params.get('candidate') ?? ''} /> : runId !== null && (
                view === 'results' ? <RunResults id={runId} /> : <RunLaboratory id={runId} />
              )}
          </div>
        </main>
      )}
    </>
  )
}

type Selection = ReturnType<typeof readSelection>

function ExperimentCatalog({ archived, filter, created, removed, selected, onSelect }: {
  archived: boolean
  filter: string
  created: Experiment[]
  removed: ReadonlySet<string>
  selected: string | null
  onSelect: (id: string) => void
}) {
  const read = useCallback((cursor: string | null, signal: AbortSignal) =>
    listExperiments(cursor, signal, { archived, filter }), [archived, filter])
  const library = useCatalog(read)
  const loaded = new Set(library.items.map(experiment => experiment.id))
  const additions = archived ? [] : created.filter(experiment =>
    !loaded.has(experiment.id) && experiment.name.toLowerCase().includes(filter.trim().toLowerCase()),
  )
  const experiments = [...additions, ...library.items].filter(experiment => !removed.has(experiment.id))
  return <>
    {library.loading && <p className="hint" role="status">Loading experiments…</p>}
    {library.error && <div className="catalog-error">
      <p className="field-error" role="alert">{library.error}</p>
      <button className="button secondary" type="button" onClick={library.reload}>Reload library</button>
    </div>}
    {!library.error && !library.loading && experiments.length === 0 && <p className="library-empty">
      {filter.trim() ? 'No experiments match this search.' : archived ? 'No experiments have been archived.' : 'Your saved experiments will appear here.'}
    </p>}
    {experiments.length > 0 && <ul className="experiment-list">
      {experiments.map(experiment => <li key={experiment.id}>
        <button type="button" aria-current={selected === experiment.id ? 'true' : undefined}
          onClick={() => onSelect(experiment.id)}>
          <strong>{experiment.name}</strong>
          <span>{policies[experiment.config.policy]} · {experiment.config.population} agents</span>
        </button>
      </li>)}
    </ul>}
    {library.nextCursor !== null && <button type="button" className="button secondary" disabled={library.loading}
      onClick={library.loadMore}>Load more experiments</button>}
  </>
}

function ExperimentWorkspace({ initial, laboratory }: { initial: Selection; laboratory: boolean }) {
  const [screen, setScreen] = useState(initial)
  const [filter, setFilter] = useState('')
  const [created, setCreated] = useState<Experiment[]>([])
  const [removed, setRemoved] = useState<Set<string>>(() => new Set())
  const [generation, setGeneration] = useState(0)
  const [notice, setNotice] = useState('')
  const workspace = useRef<HTMLDivElement>(null)
  const previousScreen = useRef(screen)
  const currentScreen = useRef(screen)

  useEffect(() => {
    function restore() {
      const selection = readSelection(new URLSearchParams(window.location.search))
      currentScreen.current = selection
      setScreen(selection)
      setNotice('')
    }
    window.addEventListener('popstate', restore)
    return () => window.removeEventListener('popstate', restore)
  }, [])

  useEffect(() => {
    if (previousScreen.current !== screen) workspace.current?.focus()
    previousScreen.current = screen
  }, [screen])

  function select(id: string | null, archived = screen.archived) {
    const url = new URL(window.location.href)
    if (id) url.searchParams.set('experiment', id)
    else url.searchParams.delete('experiment')
    if (archived) url.searchParams.set('archived', '1')
    else url.searchParams.delete('archived')
    if (url.href !== window.location.href) window.history.pushState(null, '', url)
    const selection = { id, archived }
    currentScreen.current = selection
    setScreen(selection)
    setNotice('')
  }

  function saved(experiment: Experiment, previous?: string) {
    setCreated(items => [experiment, ...items])
    if (previous) {
      setRemoved(items => new Set([...items, previous]))
      setGeneration(count => count + 1)
    }
    if (currentScreen.current !== screen) return
    select(experiment.id, false)
    if (previous) setNotice('Experiment changes saved.')
  }

  function removedExperiment() {
    const id = screen.id
    if (!id) return
    setRemoved(items => new Set([...items, id]))
    setGeneration(count => count + 1)
    if (currentScreen.current !== screen) return
    select(null, false)
    setNotice('Experiment removed from the active library.')
  }

  return (
    <div className="app-shell">
      <aside className="library" aria-labelledby="library-title">
        <header className="library-heading">
          <h2 id="library-title">{screen.archived ? 'Archive' : 'Experiment library'}</h2>
          {!laboratory && !screen.archived && <button type="button" className="button secondary" onClick={() =>
            screen.id === null ? workspace.current?.focus() : select(null)
          }><span aria-hidden="true">+</span> New experiment</button>}
          {laboratory && <label className="field">
            Search experiments
            <input type="search" value={filter} maxLength={120} onChange={event => setFilter(event.target.value)} />
          </label>}
        </header>
        {!screen.archived && <a className="replay-example" href="?view=decision-replay">
          <strong>Decision Replay →</strong>
          <span>Why did Agent 6 rest with food in its inventory?</span>
        </a>}
        <ExperimentCatalog key={`${screen.archived}:${filter}:${generation}`} archived={screen.archived}
          filter={filter} created={created} removed={screen.archived ? new Set() : removed} selected={screen.id}
          onSelect={id => select(id)} />
        {!laboratory && <div className="library-footer">
          <button className="button quiet" type="button" onClick={() => select(null, !screen.archived)}>
            {screen.archived ? 'Active experiments' : 'Archived experiments'}
          </button>
        </div>}
      </aside>
      <main>
        <div id="workspace" className="container" tabIndex={-1} ref={workspace}>
          <p role="status" className={notice ? 'notice success workspace-notice' : 'sr-only'}>{notice}</p>
          {screen.id === null ? laboratory || screen.archived ? (
            <div className="workspace-heading"><div>
              <h2>{laboratory ? 'Laboratory' : 'Archived experiments'}</h2>
              <p>{laboratory ? 'Select a saved experiment to set up a run.' : 'Select an archived experiment to view its run history.'}</p>
            </div></div>
          ) : <ExperimentBuilder onSaved={experiment => saved(experiment)} /> : (
            <ExperimentDetails key={screen.id} id={screen.id} laboratory={laboratory}
              onRevised={experiment => saved(experiment, screen.id ?? undefined)} onRemoved={removedExperiment} />
          )}
        </div>
      </main>
    </div>
  )
}
