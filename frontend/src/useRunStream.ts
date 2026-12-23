import { useEffect, useState } from 'react'
import { ApiError, errorMessage, getRun } from './api'
import type { RunSummary, Snapshot } from './api'
import { latestRun, latestSnapshot, parseFrame, streamUrl } from './runStream'

type Connection = 'connecting' | 'live' | 'reconnecting' | 'offline' | 'finished'
type View = {
  run: RunSummary | null
  snapshot: Snapshot | null
  connection: Connection
  issue: string | null
}

const retryDelays = [500, 1000, 2000, 4000]

export function useRunStream(id: string) {
  const [view, setView] = useState<View>({ run: null, snapshot: null, connection: 'connecting', issue: null })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const lifetime = new AbortController()
    let connection: WebSocket | null = null
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0

    function stopSocket() {
      const previous = connection
      connection = null
      if (previous && previous.readyState < WebSocket.CLOSING) previous.close()
    }

    function interrupted(message: string) {
      clearTimeout(timer)
      stopSocket()
      if (lifetime.signal.aborted) return
      const delay = retryDelays[failures++]
      setView((current) => ({
        ...current, issue: message, connection: delay === undefined ? 'offline' : 'reconnecting',
      }))
      if (delay !== undefined) timer = setTimeout(() => { void connect() }, delay)
    }

    async function connect() {
      try {
        const run = await getRun(id, AbortSignal.any([lifetime.signal, AbortSignal.timeout(10_000)]))
        if (lifetime.signal.aborted) return
        setView((current) => ({ ...current, run: latestRun(current.run, run) }))
        const socket = new WebSocket(streamUrl(id, window.location))
        connection = socket
        let sequence = 0
        timer = setTimeout(() => interrupted('Timed out waiting for the run stream.'), 10_000)

        socket.onmessage = (event) => {
          if (socket !== connection) return
          try {
            const frame = parseFrame(event.data, id)
            if (frame.sequence <= sequence) return
            sequence = frame.sequence
            if (frame.type === 'error') {
              interrupted(frame.error.message)
              return
            }
            clearTimeout(timer)
            failures = 0
            setView((current) => ({
              run: latestRun(current.run, frame.run),
              snapshot: latestSnapshot(current.snapshot, frame.snapshot),
              connection: frame.type === 'terminal' ? 'finished' : 'live',
              issue: null,
            }))
            if (frame.type === 'terminal') stopSocket()
          } catch {
            interrupted('The run stream sent an invalid update.')
          }
        }
        socket.onclose = () => {
          if (socket === connection) interrupted('The connection to the run stream closed.')
        }
      } catch (error) {
        if (lifetime.signal.aborted) return
        const issue = errorMessage(error)
        if (error instanceof ApiError && error.code === 'not_found') {
          setView((current) => ({ ...current, issue, connection: 'offline' }))
          return
        }
        interrupted(issue)
      }
    }

    void connect()
    return () => {
      lifetime.abort()
      clearTimeout(timer)
      stopSocket()
    }
  }, [id, attempt])

  return {
    ...view,
    retry() {
      setView((current) => ({ ...current, connection: 'connecting', issue: null }))
      setAttempt((value) => value + 1)
    },
    accept(run: RunSummary) {
      setView((current) => ({ ...current, run: latestRun(current.run, run) }))
    },
  }
}
