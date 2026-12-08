import { ArrowDown, ArrowUp, ArrowUpDown, Download, ExternalLink, Search } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import { downloadText, rowsToCsv, slugify } from '../../lib/export'
import { columnLabel, formatCell, inferColumnKind, type ColumnKind } from '../../lib/format'
import type { TableRow } from '../../lib/types'

const collator = new Intl.Collator('es-CO', { numeric: true, sensitivity: 'base' })

type SortDir = 'ascending' | 'descending'

function isNumericKind(kind: ColumnKind) {
  return kind === 'currency' || kind === 'count' || kind === 'percent' || kind === 'number'
}

function compareValues(a: unknown, b: unknown, kind: ColumnKind): number {
  const aNil = a === null || a === undefined || a === ''
  const bNil = b === null || b === undefined || b === ''
  if (aNil && bNil) return 0
  if (aNil) return 1
  if (bNil) return -1
  if (isNumericKind(kind) && typeof a === 'number' && typeof b === 'number') {
    return a - b
  }
  if (kind === 'date' && typeof a === 'string' && typeof b === 'string') {
    return a.localeCompare(b)
  }
  return collator.compare(String(a), String(b))
}

export function DataTable({ rows, question }: { rows: TableRow[]; question: string }) {
  const captionId = useId()
  const [sortCol, setSortCol] = useState<string | null>(null)
  const [sortDir, setSortDir] = useState<SortDir>('ascending')
  const [filter, setFilter] = useState('')
  const [statusMsg, setStatusMsg] = useState('')

  const columns = useMemo(() => (rows[0] ? Object.keys(rows[0]) : []), [rows])
  const kinds = useMemo(
    () => Object.fromEntries(columns.map((c) => [c, inferColumnKind(c, rows)])) as Record<string, ColumnKind>,
    [columns, rows],
  )

  const visibleRows = useMemo(() => {
    const q = filter.trim().toLowerCase()
    const filtered = q
      ? rows.filter((row) =>
          columns.some((col) => {
            const v = row[col]
            return v !== null && v !== undefined && String(v).toLowerCase().includes(q)
          }),
        )
      : rows

    if (!sortCol) return filtered
    const factor = sortDir === 'ascending' ? 1 : -1
    const kind = kinds[sortCol] ?? 'text'
    return [...filtered].sort((a, b) => factor * compareValues(a[sortCol], b[sortCol], kind))
  }, [rows, columns, filter, sortCol, sortDir, kinds])

  const handleSort = (col: string) => {
    const nextDir: SortDir = sortCol === col && sortDir === 'ascending' ? 'descending' : 'ascending'
    setSortCol(col)
    setSortDir(nextDir)
    setStatusMsg(
      `Tabla ordenada por ${columnLabel(col)}, ${nextDir === 'ascending' ? 'ascendente' : 'descendente'}, ${visibleRows.length} filas.`,
    )
  }

  const exportCsv = () => {
    const csv = rowsToCsv(visibleRows, columns)
    downloadText(csv, `lupacop-${slugify(question)}.csv`, 'text/csv;charset=utf-8')
  }

  if (rows.length === 0 || columns.length === 0) return null

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="num text-xs text-subtle">
            {visibleRows.length === rows.length
              ? `${rows.length} filas`
              : `${visibleRows.length} de ${rows.length} filas`}
          </span>
          {rows.length > 6 && (
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-subtle" aria-hidden="true" />
              <input
                type="search"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder="Filtrar filas…"
                aria-label="Filtrar filas de la tabla"
                className="h-8 w-44 rounded-lg border border-line bg-surface-2 pr-2.5 pl-8 text-xs text-ink outline-none placeholder:text-subtle focus:border-accent/60 sm:w-56"
              />
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={exportCsv}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
        >
          <Download className="size-3.5" aria-hidden="true" />
          Exportar CSV
        </button>
      </div>

      {/* Single live region per Modern Web Guidance (sortable-table) */}
      <div role="status" className="sr-only-live">
        {statusMsg}
      </div>

      <div
        role="region"
        aria-labelledby={captionId}
        tabIndex={0}
        className="overflow-x-auto rounded-md border border-line"
      >
        <table className="w-full min-w-[540px] border-collapse text-left text-sm">
          <caption id={captionId} className="sr-only">
            Resultados tabulares para: {question}
          </caption>
          <thead className="border-b border-line bg-surface-2 text-xs text-muted">
            <tr>
              {columns.map((col) => {
                const kind = kinds[col]
                const numeric = isNumericKind(kind)
                const isSorted = sortCol === col
                const sortable = kind !== 'url'
                return (
                  <th
                    key={col}
                    scope="col"
                    aria-sort={isSorted ? sortDir : undefined}
                    className={`font-semibold whitespace-nowrap ${sortable ? 'p-0' : 'px-3.5 py-2.5'} ${
                      numeric ? 'text-right' : 'text-left'
                    }`}
                  >
                    {sortable ? (
                      <button
                        type="button"
                        onClick={() => handleSort(col)}
                        aria-description="Ordenable"
                        className={`flex min-h-9 w-full items-center gap-1.5 px-3.5 py-2 transition-colors hover:text-ink ${
                          numeric ? 'justify-end' : 'justify-start'
                        } ${isSorted ? 'text-ink' : ''}`}
                      >
                        <span>{columnLabel(col)}</span>
                        {isSorted ? (
                          sortDir === 'ascending' ? (
                            <ArrowUp className="size-3.5 shrink-0 text-accent" aria-hidden="true" />
                          ) : (
                            <ArrowDown className="size-3.5 shrink-0 text-accent" aria-hidden="true" />
                          )
                        ) : (
                          <ArrowUpDown className="size-3 shrink-0 opacity-40" aria-hidden="true" />
                        )}
                      </button>
                    ) : (
                      columnLabel(col)
                    )}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-line bg-surface">
            {visibleRows.map((row, rowIdx) => (
              <tr key={rowIdx} className="transition-colors hover:bg-surface-2/60">
                {columns.map((col) => {
                  const kind = kinds[col]
                  const raw = row[col]
                  const numeric = isNumericKind(kind)
                  if (kind === 'url' && typeof raw === 'string' && /^https?:\/\//.test(raw)) {
                    return (
                      <td key={col} className="px-3.5 py-2.5 whitespace-nowrap">
                        <a
                          href={raw}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:text-accent-strong"
                        >
                          SECOP II <ExternalLink className="size-3" aria-hidden="true" />
                        </a>
                      </td>
                    )
                  }
                  const formatted = formatCell(raw, kind)
                  return (
                    <td
                      key={col}
                      className={`px-3.5 py-2.5 align-top ${
                        numeric
                          ? 'num text-right whitespace-nowrap text-ink'
                          : kind === 'date'
                            ? 'num whitespace-nowrap text-ink-2'
                            : 'max-w-[26rem] text-ink-2'
                      }`}
                    >
                      <span className={kind === 'text' ? 'line-clamp-3' : undefined} title={typeof raw === 'string' ? raw : undefined}>
                        {formatted}
                      </span>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
