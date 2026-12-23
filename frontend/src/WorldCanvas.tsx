import { useEffect, useMemo, useRef, useState } from 'react'
import type { MouseEvent } from 'react'
import type { ExperimentConfig, Snapshot } from './api'
import { recordedPoses } from './recordedActions'
import { cellAt, drawWorld, nextAgentAt, worldFrame } from './worldGeometry'
import { groundPattern, villageSheetUrl } from './villageArt'
import type { VillageArt } from './villageArt'

export type WorldView = 'Village' | 'Grid'

export function WorldCanvas({ view, config, snapshot, previous, selected, onSelect }: {
  view: WorldView
  config: Pick<ExperimentConfig, 'width' | 'height' | 'policy'>
  previous: Snapshot | null
  snapshot: Snapshot
  selected: number | null
  onSelect: (id: number) => void
}) {
  const surface = useRef<HTMLCanvasElement>(null)
  const { width: columns, height: rows, policy } = config

  const poses = useMemo(() => recordedPoses(snapshot, previous), [snapshot, previous])
  const consecutive = previous !== null && previous.completedTicks + 1 === snapshot.completedTicks
  const started = useRef(0)
  useEffect(() => { started.current = performance.now() }, [snapshot.completedTicks])

  const margin = view === 'Village' ? 1 : 0
  const [art, setArt] = useState<VillageArt>()
  const [artFailed, setArtFailed] = useState(false)

  useEffect(() => {
    const ctx = surface.current?.getContext('2d')
    if (!ctx) return
    const sheet = new Image()
    sheet.onload = () => setArt({ sheet, ground: groundPattern(ctx, sheet) })
    sheet.onerror = () => setArtFailed(true)
    sheet.src = villageSheetUrl
    return () => { sheet.onload = null; sheet.onerror = null }
  }, [])

  useEffect(() => {
    const canvas = surface.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    let pending = 0
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    function paint(now: number) {
      if (!canvas || !ctx) return
      const { width, height } = canvas.getBoundingClientRect()
      if (!width || !height) return
      const scale = Math.min(window.devicePixelRatio || 1, 2)
      const pixelWidth = Math.round(width * scale)
      const pixelHeight = Math.round(height * scale)
      if (canvas.width !== pixelWidth) canvas.width = pixelWidth
      if (canvas.height !== pixelHeight) canvas.height = pixelHeight
      ctx.setTransform(scale, 0, 0, scale, 0, 0)
      ctx.clearRect(0, 0, width, height)
      if (view === 'Village' && !art) return
      const animate = view === 'Village' && consecutive && poses.size > 0 && !reduced.matches
      const progress = animate ? Math.min(1, Math.max(0, (now - started.current) / 200)) : 1
      drawWorld(ctx, worldFrame(width, height, columns, rows, margin), snapshot, policy, selected, view === 'Village' ? art : undefined, poses, progress)
      if (progress < 1) pending = requestAnimationFrame(paint)
    }
    function schedule() {
      cancelAnimationFrame(pending)
      pending = requestAnimationFrame(paint)
    }
    const observer = new ResizeObserver(schedule)
    reduced.addEventListener('change', schedule)
    observer.observe(canvas)
    schedule()
    return () => {
      reduced.removeEventListener('change', schedule)
      observer.disconnect()
      cancelAnimationFrame(pending)
    }
  }, [columns, rows, policy, snapshot, selected, view, margin, art, poses, consecutive])

  function inspect(event: MouseEvent<HTMLCanvasElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const frame = worldFrame(box.width, box.height, columns, rows, margin)
    const cell = cellAt(frame, event.clientX - box.left, event.clientY - box.top)
    if (cell === null) return
    const id = nextAgentAt(snapshot.state.agents, cell, selected)
    if (id !== null) onSelect(id)
  }

  return <div className="world-surface">
    {view === 'Village' && !art && <span role="status" className="world-art-status">
      {artFailed ? 'Village artwork could not load. Choose Grid to inspect the map.' : 'Loading village artwork…'}
    </span>}
    <canvas ref={surface} className="live-canvas" role="img" onClick={inspect}
    aria-label={`${columns} by ${rows} ${view.toLowerCase()} view. Use the agent selector to inspect agents.`} />
  </div>
}
