import { ArrowUpRight, Trash2 } from 'lucide-react'
import { Link } from 'react-router'
import { useHistory } from '../hooks/useHistory'
import { clearHistory, removeFromHistory, type HistoryEntry } from '../lib/history'
import { relativeTime } from '../lib/format'
import { RouteDot } from './RouteBadge'

import { investigateHref } from '../lib/routes'

function Item({ entry, active, onNavigate }: { entry: HistoryEntry; active: boolean; onNavigate?: () => void }) {
  const r = entry.response
  return (
    <li className="group relative">
      <Link
        to={investigateHref(entry.question)}
        onClick={onNavigate}
        aria-current={active ? 'page' : undefined}
        className={`block rounded-lg border px-3 py-2.5 pr-9 transition-colors ${
          active
            ? 'border-accent/40 bg-accent-soft'
            : 'border-transparent hover:border-line hover:bg-surface-2'
        }`}
      >
        <span className="line-clamp-2 text-sm leading-snug text-ink-2">{entry.question}</span>
        <span className="mt-1.5 flex items-center gap-2 text-[11px] text-subtle">
          <RouteDot route={r.metadata.route} />
          <span>{relativeTime(entry.askedAt)}</span>
          {r.sources.length > 0 && <span>· {r.sources.length} fuentes</span>}
          {r.table.length > 0 && r.sources.length === 0 && <span>· {r.table.length} filas</span>}
        </span>
      </Link>
      <button
        type="button"
        onClick={() => removeFromHistory(entry.id)}
        className="absolute top-2 right-2 grid size-7 place-items-center rounded-md text-subtle opacity-0 transition hover:bg-surface-3 hover:text-danger focus-visible:opacity-100 group-hover:opacity-100"
        aria-label={`Eliminar del historial: ${entry.question}`}
      >
        <Trash2 className="size-3.5" aria-hidden />
      </button>
    </li>
  )
}

export function HistoryList({
  activeQuestion,
  onNavigate,
  limit,
}: {
  activeQuestion?: string
  onNavigate?: () => void
  limit?: number
}) {
  const history = useHistory()
  const items = limit ? history.slice(0, limit) : history
  const activeKey = activeQuestion?.trim().toLowerCase()

  if (history.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-line-strong px-4 py-6 text-center text-sm text-muted">
        Aún no hay expedientes. Tus investigaciones quedan guardadas en este navegador.
      </div>
    )
  }

  return (
    <div>
      <ul className="space-y-1">
        {items.map((e) => (
          <Item key={e.id} entry={e} active={e.question.toLowerCase() === activeKey} onNavigate={onNavigate} />
        ))}
      </ul>
      {!limit && (
        <button
          type="button"
          onClick={() => {
            if (confirm('¿Borrar todo el historial de expedientes de este navegador?')) clearHistory()
          }}
          className="mt-4 inline-flex items-center gap-1.5 text-xs text-subtle transition-colors hover:text-danger"
        >
          <Trash2 className="size-3" aria-hidden /> Borrar historial
        </button>
      )}
    </div>
  )
}

export function RecentGrid() {
  const history = useHistory()
  if (history.length === 0) return null
  return (
    <section aria-labelledby="recent-title" className="mx-auto w-full max-w-5xl px-5">
      <div className="mb-4 flex items-baseline justify-between">
        <h2 id="recent-title" className="eyebrow">
          Tus expedientes recientes
        </h2>
        <span className="text-xs text-subtle">Guardados localmente</span>
      </div>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {history.slice(0, 6).map((e) => (
          <li key={e.id}>
            <Link
              to={investigateHref(e.question)}
              className="card group flex h-full flex-col justify-between gap-3 p-4 transition hover:-translate-y-0.5 hover:border-line-strong hover:shadow-lg hover:shadow-black/5"
            >
              <span className="line-clamp-3 text-sm leading-relaxed text-ink-2">{e.question}</span>
              <span className="flex items-center justify-between text-[11px] text-subtle">
                <span className="flex items-center gap-2">
                  <RouteDot route={e.response.metadata.route} />
                  {relativeTime(e.askedAt)}
                </span>
                <ArrowUpRight className="size-3.5 transition group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-accent" aria-hidden />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
