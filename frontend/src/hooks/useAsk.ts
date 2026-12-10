import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, ask, normalizeQuestion } from '../lib/api'
import { findInHistory, saveToHistory } from '../lib/history'
import type { AskResponse } from '../lib/types'

export type AskState =
  | { phase: 'idle' }
  | { phase: 'loading'; question: string; requestKey: string }
  | { phase: 'success'; question: string; response: AskResponse; fromHistory: boolean; askedAt: number }
  | { phase: 'error'; question: string; error: ApiError }

interface Settled {
  key: string
  result:
    | { phase: 'success'; question: string; response: AskResponse; fromHistory: boolean; askedAt: number }
    | { phase: 'error'; question: string; error: ApiError }
}

/**
 * Drives one "expediente": serves cached history instantly unless `force` or retried,
 * otherwise calls POST /ask (de-duplicated in lib/api) and persists the result.
 */
export function useAsk(question: string | null, opts: { force?: boolean; onSuccess?: () => void } = {}) {
  const { force = false, onSuccess } = opts
  const [attempt, setAttempt] = useState(0)
  const [settled, setSettled] = useState<Settled | null>(null)
  const onSuccessRef = useRef(onSuccess)
  useEffect(() => {
    onSuccessRef.current = onSuccess
  })

  const normalized = question ? normalizeQuestion(question) : ''
  const isValid = normalized.length >= 3
  const forceRun = force || attempt > 0
  const cached = isValid && !forceRun ? findInHistory(normalized) : undefined
  const requestKey = isValid ? `${normalized}|${attempt}|${force ? '1' : '0'}` : ''

  useEffect(() => {
    if (!isValid || cached) return
    let cancelled = false

    ask(normalized, { bypassCache: forceRun })
      .then((response) => {
        const entry = saveToHistory(normalized, response)
        if (cancelled) return
        setSettled({
          key: requestKey,
          result: {
            phase: 'success',
            question: normalized,
            response,
            fromHistory: false,
            askedAt: entry.askedAt,
          },
        })
        onSuccessRef.current?.()
      })
      .catch((err: unknown) => {
        if (cancelled) return
        const error =
          err instanceof ApiError ? err : new ApiError('server', 'Ocurrió un error inesperado.', { detail: String(err) })
        setSettled({
          key: requestKey,
          result: { phase: 'error', question: normalized, error },
        })
      })

    return () => {
      cancelled = true
    }
  }, [isValid, cached, normalized, requestKey, forceRun])

  const retry = useCallback(() => {
    if (!isValid) return
    setAttempt((n) => n + 1)
  }, [isValid])

  let state: AskState
  if (!isValid) {
    state = { phase: 'idle' }
  } else if (cached) {
    state = {
      phase: 'success',
      question: normalized,
      response: cached.response,
      fromHistory: true,
      askedAt: cached.askedAt,
    }
  } else if (settled && settled.key === requestKey) {
    state = settled.result
  } else {
    state = { phase: 'loading', question: normalized, requestKey }
  }

  return { state, retry }
}
