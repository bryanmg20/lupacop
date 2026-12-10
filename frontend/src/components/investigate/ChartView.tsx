import { BarChart3, Download, TrendingUp } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  EXPORT_NEUTRAL_DISCLAIMER,
  EXPORT_SOURCE_ATTRIBUTION,
  buildExportAttribution,
  slugify,
} from '../../lib/export'
import {
  columnLabel,
  formatAxisValue,
  formatDate,
  formatTooltipValue,
  inferColumnKind,
  isDateLike,
  type ColumnKind,
} from '../../lib/format'
import type { ChartSpec, TableRow } from '../../lib/types'

const SERIES_COLORS = [
  'var(--color-chart-1)',
  'var(--color-chart-2)',
  'var(--color-chart-3)',
  'var(--color-chart-4)',
  'var(--color-chart-5)',
]

function shortenLabel(value: unknown, max = 22): string {
  if (value === null || value === undefined) return '—'
  if (isDateLike(value)) return formatDate(value, { short: true })
  const s = String(value)
  return s.length > max ? `${s.slice(0, max - 1)}…` : s
}

export function ChartView({
  spec,
  rows,
  question,
}: {
  spec: ChartSpec
  rows: TableRow[]
  question: string
}) {
  const initialMode: 'bar' | 'line' = spec.type === 'line' ? 'line' : 'bar'
  const [mode, setMode] = useState<'bar' | 'line'>(initialMode)
  const containerRef = useRef<HTMLDivElement>(null)

  const xKey = spec.x_axis ?? Object.keys(rows[0] ?? {})[0]

  // Normalize x-axis values (e.g. boolean `is_pyme` -> "PYME" / "No PYME", null -> "Sin dato")
  // because Recharts category scales skip boolean/null keys when positioning bars and lines.
  const chartData = useMemo(() => {
    if (!xKey) return rows
    return rows.map((row) => {
      const rawX = row[xKey]
      let normalizedX: string | number
      if (typeof rawX === 'boolean') {
        normalizedX = xKey.toLowerCase() === 'is_pyme' ? (rawX ? 'PYME' : 'No PYME') : rawX ? 'Sí' : 'No'
      } else if (rawX === null || rawX === undefined || rawX === '') {
        normalizedX = 'Sin dato'
      } else if (typeof rawX === 'number' || typeof rawX === 'string') {
        normalizedX = rawX
      } else {
        normalizedX = String(rawX)
      }
      return { ...row, [xKey]: normalizedX }
    })
  }, [rows, xKey])

  const seriesMeta = useMemo(() => {
    const base =
      spec.series.length > 0
        ? spec.series
        : spec.y_axis
          ? [{ key: spec.y_axis, label: columnLabel(spec.y_axis) }]
          : []
    return base.map((s, idx) => ({
      key: s.key,
      label: columnLabel(s.key, s.label),
      kind: inferColumnKind(s.key, rows),
      color: SERIES_COLORS[idx % SERIES_COLORS.length],
    }))
  }, [spec.series, spec.y_axis, rows])

  // If multiple series mix incompatible units (e.g. count + COP billions),
  // default to showing one at a time so neither scale gets flattened to zero.
  const mixedScales = useMemo(() => {
    if (seriesMeta.length < 2) return false
    const kinds = new Set(seriesMeta.map((s) => s.kind))
    return kinds.size > 1
  }, [seriesMeta])

  const [selectedKey, setSelectedKey] = useState<string>(() => seriesMeta[0]?.key ?? '')
  const activeSeries = useMemo(() => {
    if (!mixedScales) return seriesMeta
    const found = seriesMeta.find((s) => s.key === selectedKey) ?? seriesMeta[0]
    return found ? [found] : []
  }, [mixedScales, seriesMeta, selectedKey])

  const primaryKind: ColumnKind = activeSeries[0]?.kind ?? 'number'

  const exportPng = () => {
    const svg = containerRef.current?.querySelector('svg')
    if (!svg) return
    const rect = svg.getBoundingClientRect()
    const clone = svg.cloneNode(true) as SVGSVGElement
    clone.setAttribute('width', String(rect.width))
    clone.setAttribute('height', String(rect.height))

    // Inline computed CSS vars so standalone SVG renders properly on canvas.
    const rootStyle = getComputedStyle(document.documentElement)
    const bg = rootStyle.getPropertyValue('--color-surface').trim() || '#ffffff'
    const ink = rootStyle.getPropertyValue('--color-ink').trim() || '#18181b'
    const muted = rootStyle.getPropertyValue('--color-muted').trim() || '#52525b'
    const subtle = rootStyle.getPropertyValue('--color-subtle').trim() || '#71717a'
    const line = rootStyle.getPropertyValue('--color-line').trim() || '#e4e4e7'
    const rawSvg = new XMLSerializer()
      .serializeToString(clone)
      .replace(/var\((--[a-z0-9-]+)\)/gi, (_, name: string) => rootStyle.getPropertyValue(name).trim() || '#71717a')

    const img = new Image()
    const blob = new Blob([rawSvg], { type: 'image/svg+xml;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    img.onload = () => {
      const scale = 2
      const padX = 24
      const headerHeight = 44
      const footerHeight = 56
      const totalWidth = Math.max(rect.width + padX * 2, 520)
      const totalHeight = headerHeight + rect.height + footerHeight
      const chartOffsetX = Math.max(padX, (totalWidth - rect.width) / 2)

      const canvas = document.createElement('canvas')
      canvas.width = totalWidth * scale
      canvas.height = totalHeight * scale
      const ctx = canvas.getContext('2d')
      if (ctx) {
        ctx.scale(scale, scale)
        ctx.fillStyle = bg
        ctx.fillRect(0, 0, totalWidth, totalHeight)

        // Header: chart title
        ctx.fillStyle = ink
        ctx.font = '600 14px system-ui, -apple-system, sans-serif'
        const maxTextWidth = totalWidth - padX * 2
        let titleText = spec.title
        while (titleText.length > 3 && ctx.measureText(titleText).width > maxTextWidth) {
          titleText = `${titleText.slice(0, -4).trimEnd()}…`
        }
        ctx.fillText(titleText, padX, 28)

        // Chart SVG
        ctx.drawImage(img, chartOffsetX, headerHeight, rect.width, rect.height)

        // Footer: divider, official source + date, and neutral disclaimer
        const dividerY = headerHeight + rect.height + 10
        ctx.strokeStyle = line
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.moveTo(padX, dividerY)
        ctx.lineTo(totalWidth - padX, dividerY)
        ctx.stroke()

        const { sourceLine, disclaimerLine } = buildExportAttribution()
        ctx.fillStyle = muted
        ctx.font = '500 11px system-ui, -apple-system, sans-serif'
        ctx.fillText(sourceLine, padX, dividerY + 18, maxTextWidth)

        ctx.fillStyle = subtle
        ctx.font = '400 10.5px system-ui, -apple-system, sans-serif'
        ctx.fillText(disclaimerLine, padX, dividerY + 34, maxTextWidth)

        const a = document.createElement('a')
        a.download = `lupacop-${slugify(question)}.png`
        a.href = canvas.toDataURL('image/png')
        a.click()
      }
      URL.revokeObjectURL(url)
    }
    img.src = url
  }

  if (!xKey || activeSeries.length === 0) return null

  const kindByKey = Object.fromEntries(seriesMeta.map((s) => [s.key, s.kind]))
  const labelByKey = Object.fromEntries(seriesMeta.map((s) => [s.key, s.label]))

  const renderChart = (fixedSize?: { width: number; height: number }) => {
    const animate = !fixedSize
    const sizeProps = fixedSize ? { width: fixedSize.width, height: fixedSize.height } : {}
    return mode === 'bar' ? (
      <BarChart {...sizeProps} data={chartData} margin={{ top: 10, right: 16, left: 8, bottom: 28 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-line)" vertical={false} />
        <XAxis
          dataKey={xKey}
          tickFormatter={(v) => shortenLabel(v, rows.length > 8 ? 14 : 22)}
          tick={{ fill: 'var(--color-muted)', fontSize: 11 }}
          axisLine={{ stroke: 'var(--color-line-strong)' }}
          tickLine={false}
          interval={0}
          angle={rows.length > 5 ? -20 : 0}
          textAnchor={rows.length > 5 ? 'end' : 'middle'}
          height={rows.length > 5 ? 56 : 32}
        />
        <YAxis
          tickFormatter={(v: number) => formatAxisValue(v, primaryKind)}
          tick={{ fill: 'var(--color-muted)', fontSize: 11 }}
          axisLine={false}
          tickLine={false}
          width={82}
        />
        {!fixedSize && (
          <Tooltip
            cursor={{ fill: 'var(--color-surface-2)', stroke: 'none', opacity: 0.6 }}
            contentStyle={{
              background: 'var(--color-surface)',
              border: '1px solid var(--color-line-strong)',
              borderRadius: '0.375rem',
              fontSize: '12px',
              color: 'var(--color-ink)',
            }}
            labelFormatter={(label) => (isDateLike(label) ? formatDate(label) : String(label))}
            formatter={(value, name) => {
              const key = String(name)
              const num = typeof value === 'number' ? value : Number(value)
              return [
                Number.isFinite(num) ? formatTooltipValue(num, kindByKey[key] ?? 'number') : String(value),
                labelByKey[key] ?? key,
              ]
            }}
          />
        )}
        {activeSeries.length > 1 && <Legend wrapperStyle={{ fontSize: '12px' }} />}
        {activeSeries.map((s) => (
          <Bar
            key={s.key}
            dataKey={s.key}
            name={s.key}
            fill={s.color}
            radius={[3, 3, 0, 0]}
            maxBarSize={56}
            isAnimationActive={animate}
          />
        ))}
      </BarChart>
    ) : (
      <LineChart {...sizeProps} data={chartData} margin={{ top: 10, right: 16, left: 8, bottom: 28 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-line)" vertical={false} />
        <XAxis
          dataKey={xKey}
          tickFormatter={(v) => shortenLabel(v, 16)}
          tick={{ fill: 'var(--color-muted)', fontSize: 11 }}
          axisLine={{ stroke: 'var(--color-line-strong)' }}
          tickLine={false}
        />
        <YAxis
          tickFormatter={(v: number) => formatAxisValue(v, primaryKind)}
          tick={{ fill: 'var(--color-muted)', fontSize: 11 }}
          axisLine={false}
          tickLine={false}
          width={82}
        />
        {!fixedSize && (
          <Tooltip
            contentStyle={{
              background: 'var(--color-surface)',
              border: '1px solid var(--color-line-strong)',
              borderRadius: '0.375rem',
              fontSize: '12px',
              color: 'var(--color-ink)',
            }}
            labelFormatter={(label) => (isDateLike(label) ? formatDate(label) : String(label))}
            formatter={(value, name) => {
              const key = String(name)
              const num = typeof value === 'number' ? value : Number(value)
              return [
                Number.isFinite(num) ? formatTooltipValue(num, kindByKey[key] ?? 'number') : String(value),
                labelByKey[key] ?? key,
              ]
            }}
          />
        )}
        {activeSeries.length > 1 && <Legend wrapperStyle={{ fontSize: '12px' }} />}
        {activeSeries.map((s) => (
          <Line
            key={s.key}
            type="monotone"
            dataKey={s.key}
            name={s.key}
            stroke={s.color}
            strokeWidth={2.5}
            dot={{ r: 3.5, strokeWidth: 2 }}
            activeDot={{ r: 5.5 }}
            isAnimationActive={animate}
          />
        ))}
      </LineChart>
    )
  }

  return (
    <div className="print-keep space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-ink">{spec.title}</h3>
          <p className="text-xs text-subtle">
            {rows.length} puntos · eje X: {columnLabel(xKey)}
          </p>
        </div>

        <div className="no-print flex flex-wrap items-center gap-2">
          {mixedScales && (
            <div
              role="group"
              aria-label="Métrica del gráfico"
              className="inline-flex rounded-lg border border-line bg-surface-2 p-0.5"
            >
              {seriesMeta.map((s) => {
                const active = s.key === activeSeries[0]?.key
                return (
                  <button
                    key={s.key}
                    type="button"
                    onClick={() => setSelectedKey(s.key)}
                    aria-pressed={active}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      active ? 'bg-surface text-ink shadow-xs' : 'text-muted hover:text-ink'
                    }`}
                  >
                    {s.label}
                  </button>
                )
              })}
            </div>
          )}

          <div
            role="group"
            aria-label="Tipo de gráfico"
            className="inline-flex rounded-lg border border-line bg-surface-2 p-0.5"
          >
            <button
              type="button"
              onClick={() => setMode('bar')}
              aria-pressed={mode === 'bar'}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                mode === 'bar' ? 'bg-surface text-ink shadow-xs' : 'text-muted hover:text-ink'
              }`}
            >
              <BarChart3 className="size-3.5" aria-hidden="true" /> Barras
            </button>
            <button
              type="button"
              onClick={() => setMode('line')}
              aria-pressed={mode === 'line'}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                mode === 'line' ? 'bg-surface text-ink shadow-xs' : 'text-muted hover:text-ink'
              }`}
            >
              <TrendingUp className="size-3.5" aria-hidden="true" /> Líneas
            </button>
          </div>

          <button
            type="button"
            onClick={exportPng}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
          >
            <Download className="size-3.5" aria-hidden="true" /> PNG
          </button>
        </div>
      </div>

      {/* Screen: responsive interactive chart */}
      <div ref={containerRef} className="no-print h-[340px] w-full min-w-0">
        <ResponsiveContainer width="100%" height={340} minWidth={0}>
          {renderChart()}
        </ResponsiveContainer>
      </div>

      {/* Print / PDF: fixed-width vector chart with animations disabled so it never clips or blanks */}
      <div className="hidden print:block">{renderChart({ width: 640, height: 300 })}</div>

      <p className="border-t border-line pt-2.5 text-xs text-subtle">
        {EXPORT_SOURCE_ATTRIBUTION} · {EXPORT_NEUTRAL_DISCLAIMER}
      </p>
    </div>
  )
}
