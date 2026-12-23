import { useEffect, useState } from 'react'
import { errorMessage } from './api'
import type { Page } from './api'

export function useCatalog<T extends { id: string }>(
  readPage: (cursor: string | null, signal: AbortSignal) => Promise<Page<T>>,
) {
  const [page, setPage] = useState<Page<T>>({ items: [], nextCursor: null })
  const [request, setRequest] = useState<{ cursor: string | null }>({ cursor: null })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void readPage(request.cursor, controller.signal).then((result) => {
      if (controller.signal.aborted) return
      setPage((previous) => {
        if (request.cursor === null) return result
        const known = new Set(previous.items.map((item) => item.id))
        return { items: [...previous.items, ...result.items.filter((item) => !known.has(item.id))], nextCursor: result.nextCursor }
      })
      setLoading(false)
    }, (failure: unknown) => {
      if (controller.signal.aborted) return
      setError(errorMessage(failure))
      setLoading(false)
    })
    return () => controller.abort()
  }, [readPage, request])

  function load(cursor: string | null) {
    setError(null)
    setLoading(true)
    setRequest({ cursor })
  }

  return {
    ...page, loading, error, loadMore: () => load(page.nextCursor), reload: () => load(null),
  }
}
