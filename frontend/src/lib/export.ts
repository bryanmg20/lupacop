import { columnLabel, formatCell, formatCOP, formatBytes, formatMs, inferColumnKind } from './format'
import type { AskResponse, TableRow } from './types'

export const EXPORT_SOURCE_ATTRIBUTION = 'Fuente: SECOP II — Colombia Compra Eficiente'
export const EXPORT_NEUTRAL_DISCLAIMER = 'Datos públicos oficiales; no constituye acusación ni juicio de valor.'

export function formatExportDate(date: Date = new Date()): string {
  return new Intl.DateTimeFormat('es-CO', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    timeZone: 'America/Bogota',
  }).format(date)
}

export function buildExportAttribution(date: Date = new Date()): {
  sourceLine: string
  disclaimerLine: string
} {
  return {
    sourceLine: `${EXPORT_SOURCE_ATTRIBUTION} · Fecha: ${formatExportDate(date)}`,
    disclaimerLine: EXPORT_NEUTRAL_DISCLAIMER,
  }
}

function csvEscape(value: unknown): string {
  if (value === null || value === undefined) return ''
  const s = typeof value === 'object' ? JSON.stringify(value) : String(value)
  return /[",\n\r;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

/** Raw-value CSV (machine readable), UTF-8 BOM so Excel opens accents correctly. */
export function rowsToCsv(rows: TableRow[], columns: string[]): string {
  const header = columns.map(csvEscape).join(',')
  const body = rows.map((r) => columns.map((c) => csvEscape(r[c])).join(',')).join('\r\n')
  return `\uFEFF${header}\r\n${body}`
}

export function downloadText(content: string, filename: string, mime: string) {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function slugify(text: string, max = 48): string {
  return (
    text
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, max) || 'lupacop'
  )
}

const ROUTE_LABEL: Record<string, string> = {
  semantic: 'Búsqueda semántica (VECTOR_SEARCH)',
  sql: 'Text-to-SQL seguro',
  hybrid: 'Híbrida (semántica + SQL)',
  general: 'Conocimiento general',
}

/** Full "expediente" as a portable Markdown dossier. */
export function responseToMarkdown(res: AskResponse, url?: string, date: Date = new Date()): string {
  const lines: string[] = []
  lines.push(`# Consulta LupaCop`, '')
  lines.push(`> **Pregunta:** ${res.question}`, '')
  if (url) lines.push(`Enlace: ${url}`, '')
  lines.push(`## Respuesta`, '', res.answer.trim(), '')

  if (res.table.length) {
    const cols = Object.keys(res.table[0])
    const kinds = Object.fromEntries(cols.map((c) => [c, inferColumnKind(c, res.table)]))
    lines.push(`## Datos (${res.table.length} filas)`, '')
    lines.push(`| ${cols.map((c) => columnLabel(c)).join(' | ')} |`)
    lines.push(`| ${cols.map(() => '---').join(' | ')} |`)
    for (const row of res.table) {
      lines.push(`| ${cols.map((c) => formatCell(row[c], kinds[c]).replace(/\|/g, '\\|')).join(' | ')} |`)
    }
    lines.push('')
  }

  if (res.sources.length) {
    lines.push(`## Fuentes verificables SECOP II (${res.sources.length})`, '')
    for (const s of res.sources) {
      const title = s.contract_object?.slice(0, 140) ?? s.record_id
      const value = s.contract_value != null ? ` · ${formatCOP(s.contract_value)}` : ''
      const link = s.process_url ? ` — [Ver en SECOP II](${s.process_url})` : ''
      lines.push(`- **${s.entity_name ?? 'Entidad'}** → ${s.provider_name ?? 'Proveedor'}${value}: ${title}${link}`)
    }
    lines.push('')
  }

  const m = res.metadata
  lines.push(`## Cómo se obtuvo`, '')
  lines.push(`- Ruta: ${ROUTE_LABEL[m.route] ?? m.route}`)
  if (m.tool_calls.length) lines.push(`- Herramientas: ${m.tool_calls.join(', ')}`)
  lines.push(`- BigQuery facturado: ${formatBytes(m.bytes_billed)}`)
  lines.push(`- Latencia: ${formatMs(m.latency_ms)}`)
  for (const sql of m.sql_queries) {
    lines.push('', '```sql', sql.trim(), '```')
  }
  const attribution = buildExportAttribution(date)
  lines.push('', `---`, attribution.sourceLine, attribution.disclaimerLine)
  return lines.join('\n')
}
