import { ROUTE_META } from '../lib/content'
import type { Route } from '../lib/types'

/**
 * Editorial forensic route label — monospace tag with a crisp 2px color bar
 * instead of a rounded AI-style pill.
 */
export function RouteBadge({ route, size = 'md' }: { route: Route; size?: 'sm' | 'md' }) {
  const meta = ROUTE_META[route]
  return (
    <span
      className={`inline-flex items-center gap-2 font-mono font-medium uppercase tracking-[0.12em] ${
        size === 'sm' ? 'text-[10px]' : 'text-[11px]'
      }`}
      style={{ color: meta.color }}
      title={meta.description}
    >
      <span
        className={size === 'sm' ? 'h-3 w-0.5 shrink-0' : 'h-3.5 w-0.5 shrink-0'}
        style={{ background: meta.color }}
        aria-hidden="true"
      />
      {size === 'sm' ? meta.short : meta.label}
    </span>
  )
}

export function RouteDot({ route }: { route: Route }) {
  return (
    <span
      className="inline-block size-1.5 shrink-0 rounded-[2px]"
      style={{ background: ROUTE_META[route].color }}
      aria-hidden="true"
    />
  )
}
