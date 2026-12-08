import type { TableRow } from './types'

const LOCALE = 'es-CO'

const copFull = new Intl.NumberFormat(LOCALE, {
  style: 'currency',
  currency: 'COP',
  maximumFractionDigits: 0,
})
const intFmt = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 })
const decFmt = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 2 })
const oneDec = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 })

export const formatCOP = (n: number) => copFull.format(n)
export const formatInt = (n: number) => intFmt.format(n)
export const formatNumber = (n: number) => (Number.isInteger(n) ? intFmt.format(n) : decFmt.format(n))

/** Colombian long-scale abbreviations: billón = 10^12, mil millones = 10^9. */
export function formatCOPCompact(n: number): string {
  const abs = Math.abs(n)
  const sign = n < 0 ? '-' : ''
  if (abs >= 1e12) return `${sign}$${oneDec.format(abs / 1e12)} bill.`
  if (abs >= 1e9) return `${sign}$${oneDec.format(abs / 1e9)} mil M`
  if (abs >= 1e6) return `${sign}$${oneDec.format(abs / 1e6)} M`
  if (abs >= 1e3) return `${sign}$${oneDec.format(abs / 1e3)} mil`
  return `${sign}$${intFmt.format(abs)}`
}

export function formatNumberCompact(n: number): string {
  const abs = Math.abs(n)
  if (abs >= 1e6) return `${oneDec.format(n / 1e6)} M`
  if (abs >= 1e3) return `${oneDec.format(n / 1e3)} mil`
  return formatNumber(n)
}

export function formatBytes(bytes: number): string {
  if (bytes <= 0) return '0 B'
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB']
  const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)))
  return `${oneDec.format(bytes / 1024 ** i)} ${units[i]}`
}

export function formatMs(ms: number): string {
  if (ms < 1000) return `${intFmt.format(ms)} ms`
  return `${oneDec.format(ms / 1000)} s`
}

const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
const ISO_DATE = /^(\d{4})-(\d{2})(?:-(\d{2}))?(?:[T ].*)?$/

export function isDateLike(v: unknown): v is string {
  return typeof v === 'string' && ISO_DATE.test(v)
}

/** Formats ISO dates without timezone shifts (SECOP dates are calendar dates). */
export function formatDate(v: string, opts: { short?: boolean } = {}): string {
  const m = ISO_DATE.exec(v)
  if (!m) return v
  const [, y, mo, d] = m
  const month = MONTHS[Number(mo) - 1] ?? mo
  if (!d || opts.short) return `${month} ${y}`
  return `${Number(d)} ${month} ${y}`
}

export function relativeTime(ts: number): string {
  const rtf = new Intl.RelativeTimeFormat(LOCALE, { numeric: 'auto' })
  const diff = (ts - Date.now()) / 1000
  const abs = Math.abs(diff)
  if (abs < 60) return rtf.format(Math.round(diff), 'second')
  if (abs < 3600) return rtf.format(Math.round(diff / 60), 'minute')
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), 'hour')
  return rtf.format(Math.round(diff / 86400), 'day')
}

/* ---------- Column semantics ---------- */

const LABELS: Record<string, string> = {
  record_id: 'ID registro',
  contract_id: 'ID contrato',
  process_id: 'ID proceso',
  contract_reference: 'Referencia',
  process_url: 'Enlace SECOP II',
  entity_name: 'Entidad',
  entity_nit: 'NIT entidad',
  entity_order: 'Orden',
  entity_sector: 'Sector',
  department: 'Departamento',
  city: 'Municipio',
  provider_name: 'Proveedor',
  provider_document: 'Documento proveedor',
  is_pyme: 'PYME',
  contract_state: 'Estado',
  contract_type: 'Tipo de contrato',
  contracting_modality: 'Modalidad',
  contract_object: 'Objeto',
  process_description: 'Descripción',
  signing_date: 'Fecha de firma',
  start_date: 'Inicio',
  end_date: 'Fin',
  contract_value: 'Valor del contrato',
  paid_value: 'Valor pagado',
  signing_year: 'Año',
  signing_month: 'Mes',
  month: 'Mes',
  year: 'Año',
  contract_duration_days: 'Duración (días)',
  payment_progress_pct: 'Avance de pago (%)',
  total_value: 'Valor total',
  total_contract_value: 'Valor total',
  total_amount: 'Monto total',
  contract_count: 'N.º de contratos',
  num_contracts: 'N.º de contratos',
  n_contracts: 'N.º de contratos',
  total_contracts: 'N.º de contratos',
  avg_value: 'Valor promedio',
  avg_contract_value: 'Valor promedio',
  distance: 'Distancia',
  similarity: 'Similitud',
}

export function columnLabel(key: string, fallback?: string): string {
  if (LABELS[key]) return LABELS[key]
  const lower = key.toLowerCase()
  if (LABELS[lower]) return LABELS[lower]
  if (fallback && fallback !== key) return fallback
  const human = key.replace(/_/g, ' ').trim()
  return human.charAt(0).toUpperCase() + human.slice(1)
}

export type ColumnKind = 'currency' | 'count' | 'percent' | 'number' | 'date' | 'url' | 'bool' | 'text'

const CURRENCY_HINT = /(value|valor|monto|amount|_cop|cop_|budget|presupuesto|paid|pagado)/i
const COUNT_HINT = /(count|cantidad|num_|n_|numero|número|contracts|contratos|total_contracts|^n$)/i
const PERCENT_HINT = /(pct|percent|porcentaje|share|ratio)/i
const YEAR_HINT = /(year|año|anio)$/i

export function inferColumnKind(key: string, rows: TableRow[]): ColumnKind {
  const sample = rows.map((r) => r[key]).filter((v) => v !== null && v !== undefined)
  if (sample.length === 0) return 'text'
  if (/url/i.test(key) || sample.every((v) => typeof v === 'string' && /^https?:\/\//.test(v))) return 'url'
  if (sample.every((v) => typeof v === 'boolean')) return 'bool'
  if (sample.every((v) => typeof v === 'number')) {
    if (YEAR_HINT.test(key)) return 'text'
    if (PERCENT_HINT.test(key)) return 'percent'
    if (CURRENCY_HINT.test(key)) return 'currency'
    if (COUNT_HINT.test(key)) return 'count'
    return 'number'
  }
  if (sample.every((v) => isDateLike(v))) return 'date'
  return 'text'
}

export function formatCell(value: unknown, kind: ColumnKind): string {
  if (value === null || value === undefined || value === '') return '—'
  switch (kind) {
    case 'currency':
      return typeof value === 'number' ? formatCOP(value) : String(value)
    case 'count':
      return typeof value === 'number' ? formatInt(value) : String(value)
    case 'percent':
      return typeof value === 'number' ? `${decFmt.format(value)} %` : String(value)
    case 'number':
      return typeof value === 'number' ? formatNumber(value) : String(value)
    case 'date':
      return typeof value === 'string' ? formatDate(value) : String(value)
    case 'bool':
      return value ? 'Sí' : 'No'
    default:
      return String(value)
  }
}

export function formatAxisValue(value: number, kind: ColumnKind): string {
  if (kind === 'currency') return formatCOPCompact(value)
  if (kind === 'percent') return `${oneDec.format(value)} %`
  return formatNumberCompact(value)
}

export function formatTooltipValue(value: number, kind: ColumnKind): string {
  if (kind === 'currency') return `${formatCOPCompact(value)} · ${formatCOP(value)}`
  return formatCell(value, kind)
}
