import { ChevronRight } from 'lucide-react'
import { bigquery, formatDialect } from 'sql-formatter'
import { ROUTE_META } from '../../lib/content'
import { formatBytes, formatMs } from '../../lib/format'
import type { AskResponse } from '../../lib/types'

function prettySql(sql: string): string {
  try {
    return formatDialect(sql, { dialect: bigquery, keywordCase: 'upper' })
  } catch {
    return sql.trim()
  }
}

/**
 * Collapsed by default: how the answer was produced (route, timing, bytes,
 * exact SQL). There for anyone who wants to audit, out of the way otherwise.
 */
export function TechDetails({ response }: { response: AskResponse }) {
  const m = response.metadata
  const route = ROUTE_META[m.route]

  return (
    <details className="group no-print border-t border-line pt-4">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-sm text-muted transition-colors hover:text-ink [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" aria-hidden="true" />
        Detalles técnicos
      </summary>

      <div className="mt-4 space-y-5 text-sm">
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-3">
          <div>
            <dt className="text-subtle">Cómo se respondió</dt>
            <dd className="mt-0.5 text-ink-2">{route.label}</dd>
          </div>
          <div>
            <dt className="text-subtle">Tiempo</dt>
            <dd className="num mt-0.5 text-ink-2">
              {formatMs(m.latency_ms)}
              {m.cached && (
                <span className="ml-1.5 text-subtle" title={m.cached_at ?? undefined}>
                  · en caché
                </span>
              )}
            </dd>
          </div>
          <div>
            <dt className="text-subtle">Datos leídos en BigQuery</dt>
            <dd className="num mt-0.5 text-ink-2">{formatBytes(m.bytes_billed)}</dd>
          </div>
        </dl>
        <p className="max-w-2xl text-muted">{route.description}</p>

        {m.sql_queries.length > 0 && (
          <div className="space-y-2">
            <p className="text-subtle">
              {m.sql_queries.length === 1 ? 'Consulta ejecutada' : `Consultas ejecutadas (${m.sql_queries.length})`}
            </p>
            {m.sql_queries.map((sql, i) => (
              <pre
                key={i}
                className="overflow-x-auto rounded-md border border-line bg-surface-2 p-4 font-mono text-xs leading-relaxed text-ink-2"
              >
                <code>{prettySql(sql)}</code>
              </pre>
            ))}
          </div>
        )}
      </div>
    </details>
  )
}
