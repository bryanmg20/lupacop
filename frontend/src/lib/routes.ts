export function investigateHref(q: string, opts: { fresh?: boolean } = {}) {
  const params = new URLSearchParams({ q })
  if (opts.fresh) params.set('fresh', '1')
  return `/investigar?${params.toString()}`
}

/** SPA navigation wrapped in a same-document View Transition when supported. */
export function withViewTransition(fn: () => void) {
  if (document.startViewTransition && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    document.startViewTransition(fn)
  } else {
    fn()
  }
}
