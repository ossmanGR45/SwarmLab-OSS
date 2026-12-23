import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { errorMessage, listSnapshots, snapshotPageSize } from './api'
import type { Page, Snapshot } from './api'

type Move = 'first' | 'previous' | 'next'
type SnapshotPage = Page<Snapshot> & { cursor: string | null; offset: number }
type Position = { frame: Snapshot; page: SnapshotPage }

// The cursor is opaque. Keep one page of frames; seek from the beginning when moving
// backwards out of it. Re-read a former tail page when a running recording grows.
async function seek(id: string, move: Move, anchor: number, cached: SnapshotPage | null, signal: AbortSignal) {
  const index = cached?.items.findIndex(frame => frame.completedTicks === anchor) ?? -1
  if (cached && index >= 0 && move !== 'first') {
    const neighbor = cached.items[index + (move === 'next' ? 1 : -1)]
    if (neighbor) return { frame: neighbor, page: cached }
  }
  let cursor: string | null = null
  let offset = 0
  let last = -1
  if (cached && index >= 0 && move === 'next') {
    cursor = cached.nextCursor ?? cached.cursor
    offset = cached.offset + (cached.nextCursor ? cached.items.length : 0)
    if (cached.nextCursor) last = anchor
  }
  let previous: Position | null = null
  while (offset < 256) {
    const data = await listSnapshots(id, cursor, signal)
    signal.throwIfAborted()
    if (!Array.isArray(data.items) || data.items.length > snapshotPageSize || offset + data.items.length > 256
      || (data.nextCursor !== null && (typeof data.nextCursor !== 'string' || !data.items.length))) {
      throw new Error('Invalid recorded snapshot page.')
    }
    const page: SnapshotPage = { ...data, cursor, offset }
    for (const frame of page.items) {
      if (frame?.schemaVersion !== 1 || !Number.isSafeInteger(frame.completedTicks) || frame.completedTicks <= last
        || frame.tick !== (frame.completedTicks === 0 ? null : frame.completedTicks - 1)
        || !Array.isArray(frame.state?.agents) || !Array.isArray(frame.state?.patches) || !frame.state.market
        || (frame.agentActions != null && !Array.isArray(frame.agentActions))) {
        throw new Error('Invalid recorded snapshot.')
      }
      last = frame.completedTicks
    }
    for (const frame of page.items) {
      if (move === 'first' || (move === 'next' && frame.completedTicks > anchor)) return { frame, page }
      if (move === 'previous' && frame.completedTicks >= anchor) return previous
      previous = { frame, page }
    }
    if (page.nextCursor === null) return move === 'previous' ? previous : null
    cursor = page.nextCursor
    offset += page.items.length
  }
  throw new Error('The recording exceeds the snapshot budget.')
}

export function usePlayback(id: string, latest: Snapshot | null) {
  const [held, setHeld] = useState<Snapshot | null>(null)
  const [playing, setPlaying] = useState(false)
  const [endReached, setEndReached] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState('')
  const cache = useRef<SnapshotPage | null>(null)
  const request = useRef<AbortController | null>(null)
  const frame = held ?? latest

  useEffect(() => () => request.current?.abort(), [])

  function stop() {
    request.current?.abort()
    request.current = null
    setPlaying(false)
    setLoading(false)
    setMessage('')
  }

  async function move(direction: Move, autoplay = false) {
    stop()
    setHeld(frame)
    setLoading(true)
    setPlaying(autoplay)
    const controller = new AbortController()
    request.current = controller
    try {
      const result = await seek(id, direction, frame?.completedTicks ?? -1, cache.current,
        AbortSignal.any([controller.signal, AbortSignal.timeout(15_000)]))
      if (controller.signal.aborted) return
      if (result) {
        setEndReached(false)
        cache.current = result.page
        setHeld(result.frame)
      } else {
        setPlaying(false)
        setEndReached(direction === 'next')
        setMessage(direction === 'first' ? 'No recorded snapshots yet.' :
          direction === 'previous' ? 'At the first recorded snapshot.' : 'At the latest recorded snapshot.')
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        cache.current = null
        setPlaying(false)
        setMessage(errorMessage(error))
      }
    } finally {
      if (!controller.signal.aborted) {
        request.current = null
        setLoading(false)
      }
    }
  }

  const advance = useEffectEvent(() => { void move('next', true) })
  useEffect(() => {
    if (!playing || loading) return
    const timer = setTimeout(advance, 1000 / speed)
    return () => clearTimeout(timer)
  }, [playing, loading, speed, held])

  return {
    frame, held, playing, speed, setSpeed, loading, message,
    pause() { stop(); setHeld(frame) },
    play() {
      if (!held || (endReached && held.completedTicks >= (latest?.completedTicks ?? 0))) void move('first', true)
      else { setMessage(''); setPlaying(true) }
    },
    step(direction: 'previous' | 'next') { void move(direction) },
    live() { stop(); cache.current = null; setHeld(null); setEndReached(false) },
  }
}
