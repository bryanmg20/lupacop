export function investigateHref(q: string, opts: { fresh?: boolean } = {}) {
  const params = new URLSearchParams({ q })
  if (opts.fresh) params.set('fresh', '1')
  return `/investigar?${params.toString()}`
}

export function buildShareUrl(origin: string, question: string): string {
  const cleanOrigin = origin.replace(/\/+$/, '')
  return `${cleanOrigin}${investigateHref(question.trim())}`
}

export function parseInitialQueryRedirect(search: string): string | null {
  const params = new URLSearchParams(search)
  const q = params.get('q')?.trim()
  if (!q) return null
  return investigateHref(q, { fresh: params.get('fresh') === '1' })
}

/** SPA navigation wrapped in a same-document View Transition when supported. */
export function withViewTransition(fn: () => void) {
  if (document.startViewTransition && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    document.startViewTransition(fn)
  } else {
    fn()
  }
}
