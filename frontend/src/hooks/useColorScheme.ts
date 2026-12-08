import { useCallback, useEffect, useSyncExternalStore } from 'react'

type Stored = 'light' | 'dark' | null
const KEY = 'lupacop:color-scheme'
const EVENT = 'lupacop:color-scheme'

const media = () => window.matchMedia('(prefers-color-scheme: dark)')

function readStored(): Stored {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : null
  } catch {
    return null
  }
}

function applyMeta(value: Stored) {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]')
  if (meta) meta.content = value ?? 'light dark'
}

function subscribe(cb: () => void) {
  const mq = media()
  mq.addEventListener('change', cb)
  window.addEventListener(EVENT, cb)
  window.addEventListener('storage', cb)
  return () => {
    mq.removeEventListener('change', cb)
    window.removeEventListener(EVENT, cb)
    window.removeEventListener('storage', cb)
  }
}

const snapshot = () => `${readStored() ?? 'system'}|${media().matches ? 'dark' : 'light'}`

/**
 * Two-state toggle per Modern Web Guidance (dark-mode-toggle):
 * system default ⇄ explicit opposite. Stored only when it diverges from the OS.
 */
export function useColorScheme() {
  const snap = useSyncExternalStore(subscribe, snapshot, () => 'system|light')
  const [storedRaw, system] = snap.split('|') as ['light' | 'dark' | 'system', 'light' | 'dark']
  const stored: Stored = storedRaw === 'system' ? null : storedRaw
  const resolved = stored ?? system

  // Keep <meta> in sync when another tab changes the preference.
  useEffect(() => applyMeta(stored), [stored])

  const toggle = useCallback(() => {
    const target = resolved === 'dark' ? 'light' : 'dark'
    const sys = media().matches ? 'dark' : 'light'
    const apply = () => {
      try {
        if (target === sys) localStorage.removeItem(KEY)
        else localStorage.setItem(KEY, target)
      } catch {
        /* storage blocked: still apply visually */
      }
      applyMeta(target === sys ? null : target)
      window.dispatchEvent(new Event(EVENT))
    }
    if (document.startViewTransition && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      document.startViewTransition(apply)
    } else {
      apply()
    }
  }, [resolved])

  return { resolved, isSystem: stored === null, toggle }
}
