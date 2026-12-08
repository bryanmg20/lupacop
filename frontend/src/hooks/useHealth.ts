import { createContext, createElement, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { ApiError, fetchHealth } from '../lib/api'
import type { HealthResponse } from '../lib/types'

export type HealthState =
  | { status: 'checking'; data?: HealthResponse; checkedAt?: number }
  | { status: 'ok' | 'degraded'; data: HealthResponse; checkedAt: number }
  | { status: 'offline'; error: string; checkedAt: number }

interface HealthCtx {
  health: HealthState
  refresh: () => void
}

const Ctx = createContext<HealthCtx | null>(null)

const POLL_OK_MS = 30_000
const POLL_BAD_MS = 8_000

export function HealthProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<HealthState>({ status: 'checking' })
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    let timerId: number | undefined
    let activeCtrl: AbortController | null = null
    let cancelled = false

    const poll = async () => {
      window.clearTimeout(timerId)
      activeCtrl?.abort()
      const ctrl = new AbortController()
      activeCtrl = ctrl
      let next: HealthState
      try {
        const data = await fetchHealth(ctrl.signal)
        next = { status: data.status, data, checkedAt: Date.now() }
      } catch (err) {
        if (ctrl.signal.aborted || cancelled) return
        next = {
          status: 'offline',
          error: err instanceof ApiError ? err.message : 'Sin conexión',
          checkedAt: Date.now(),
        }
      }
      if (cancelled) return
      setHealth(next)
      if (document.visibilityState === 'visible') {
        timerId = window.setTimeout(poll, next.status === 'ok' ? POLL_OK_MS : POLL_BAD_MS)
      }
    }

    poll()
    const onVisible = () => {
      if (document.visibilityState === 'visible') poll()
      else window.clearTimeout(timerId)
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      cancelled = true
      document.removeEventListener('visibilitychange', onVisible)
      window.clearTimeout(timerId)
      activeCtrl?.abort()
    }
  }, [nonce])

  const refresh = useCallback(() => {
    setHealth((h) => ({ ...h, status: 'checking' }) as HealthState)
    setNonce((n) => n + 1)
  }, [])

  return createElement(Ctx.Provider, { value: { health, refresh } }, children)
}

export function useHealth(): HealthCtx {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useHealth must be used within HealthProvider')
  return ctx
}
