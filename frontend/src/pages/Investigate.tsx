import {
  BarChart3,
  Check,
  FileDown,
  FileText,
  History as HistoryIcon,
  Link2,
  RefreshCw,
  Table2,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { HistoryList } from '../components/History'
import { RouteBadge } from '../components/RouteBadge'
import { SearchBar } from '../components/SearchBar'
import { AnswerCard } from '../components/investigate/AnswerCard'
import { ChartView } from '../components/investigate/ChartView'
import { DataTable } from '../components/investigate/DataTable'
import { ErrorCard } from '../components/investigate/ErrorCard'
import { PipelineLoading } from '../components/investigate/PipelineLoading'
import { SourcesView } from '../components/investigate/SourcesView'
import { useAsk } from '../hooks/useAsk'
import { EXAMPLES } from '../lib/content'
import { formatBytes, formatMs, relativeTime } from '../lib/format'
import { investigateHref, withViewTransition } from '../lib/routes'
import type { AskResponse } from '../lib/types'

type EvidenceTab = 'chart' | 'table' | 'sources'

function EvidenceSection({
  response,
  activeTab,
  onTabChange,
}: {
  response: AskResponse
  activeTab: EvidenceTab
  onTabChange: (tab: EvidenceTab) => void
}) {
  const hasChart =
    Boolean(response.chart) &&
    (response.chart?.type === 'bar' || response.chart?.type === 'line') &&
    response.table.length >= 2
  const hasTable = response.table.length > 0
  const hasSources = response.sources.length > 0

  const tabs: { id: EvidenceTab; label: string; count?: number; icon: typeof BarChart3 }[] = []
  if (hasChart) tabs.push({ id: 'chart', label: 'Gráfico', icon: BarChart3 })
  if (hasTable) tabs.push({ id: 'table', label: 'Tabla', count: response.table.length, icon: Table2 })
  if (hasSources) tabs.push({ id: 'sources', label: 'Contratos SECOP II', count: response.sources.length, icon: FileText })

  if (tabs.length === 0) return null

  const resolvedTab = tabs.some((t) => t.id === activeTab) ? activeTab : tabs[0].id

  return (
    <section
      aria-label="Evidencia del expediente"
      className={`card overflow-hidden ${hasChart ? '' : 'no-print'}`}
    >
      <div
        role="tablist"
        aria-label="Vistas de evidencia"
        className="no-print flex flex-wrap items-center gap-1 border-b border-line bg-surface-2/60 px-4 pt-3"
      >
        {tabs.map((t) => {
          const Icon = t.icon
          const selected = resolvedTab === t.id
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => onTabChange(t.id)}
              className={`inline-flex items-center gap-2 border-b-2 px-3.5 py-2.5 text-sm font-medium transition-colors ${selected
                ? 'border-accent text-ink'
                : 'border-transparent text-muted hover:border-line-strong hover:text-ink'
                }`}
            >
              <Icon className="size-4" aria-hidden="true" />
              <span>{t.label}</span>
              {t.count !== undefined && (
                <span className="num rounded-full bg-surface-3 px-1.5 py-0.5 text-[11px] text-ink-2">
                  {t.count}
                </span>
              )}
            </button>
          )
        })}
      </div>

      <div role="tabpanel" className="p-5 sm:p-6">
        {resolvedTab === 'chart' && response.chart && (
          <ChartView spec={response.chart} rows={response.table} question={response.question} />
        )}
        {resolvedTab === 'table' && (
          <div className="no-print">
            <DataTable rows={response.table} question={response.question} />
          </div>
        )}
        {resolvedTab === 'sources' && (
          <div className="no-print">
            <SourcesView sources={response.sources} />
          </div>
        )}
      </div>
    </section>
  )
}

export default function Investigate() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const question = params.get('q')
  const fresh = params.get('fresh') === '1'
  const [copiedLink, setCopiedLink] = useState(false)
  const [evidenceTab, setEvidenceTab] = useState<EvidenceTab>('chart')

  const { state, retry } = useAsk(question, {
    force: fresh,
    onSuccess: () => {
      if (fresh && question) {
        setParams({ q: question }, { replace: true })
      }
    },
  })

  // Reset active evidence tab whenever the loaded response changes.
  const responseKey =
    state.phase === 'success' ? `${state.question}|${state.askedAt}` : ''
  const [prevResponseKey, setPrevResponseKey] = useState(responseKey)
  if (prevResponseKey !== responseKey) {
    setPrevResponseKey(responseKey)
    if (state.phase === 'success') {
      const r = state.response
      const hasChart =
        Boolean(r.chart) && (r.chart?.type === 'bar' || r.chart?.type === 'line') && r.table.length >= 2
      setEvidenceTab(hasChart ? 'chart' : r.sources.length > 0 ? 'sources' : 'table')
    }
  }

  useEffect(() => {
    document.title = question ? `${question.slice(0, 60)} · LupaCop` : 'Investigar · LupaCop'
    return () => {
      document.title = 'LupaCop · Lupa sobre la contratación pública'
    }
  }, [question])

  const submitQuestion = (nextQ: string) => {
    const same = question && nextQ.trim().toLowerCase() === question.trim().toLowerCase()
    if (same) {
      retry()
      return
    }
    withViewTransition(() => {
      navigate(investigateHref(nextQ))
    })
  }

  const copyShareLink = async () => {
    if (!question) return
    const url = `${window.location.origin}${investigateHref(question)}`
    try {
      await navigator.clipboard.writeText(url)
      setCopiedLink(true)
      window.setTimeout(() => setCopiedLink(false), 1800)
    } catch {
      /* ignore */
    }
  }

  const exportPdf = () => {
    if (state.phase !== 'success') return
    const r = state.response
    const hasChart =
      Boolean(r.chart) && (r.chart?.type === 'bar' || r.chart?.type === 'line') && r.table.length >= 2
    if (hasChart && evidenceTab !== 'chart') {
      setEvidenceTab('chart')
      window.setTimeout(() => window.print(), 150)
      return
    }
    window.print()
  }

  return (
    <div className="mx-auto max-w-7xl px-5 py-6 lg:py-8">
      <div className="grid gap-8 lg:grid-cols-[260px_minmax(0,1fr)] print:block">
        {/* Desktop local history sidebar */}
        <aside aria-label="Historial de expedientes" className="no-print hidden lg:block">
          <div className="sticky top-20 space-y-3">
            <div className="flex items-center gap-2 px-1">
              <HistoryIcon className="size-3.5 text-subtle" aria-hidden="true" />
              <h2 className="eyebrow">Expedientes guardados</h2>
            </div>
            <div className="max-h-[calc(100dvh-9rem)] overflow-y-auto pr-1">
              <HistoryList activeQuestion={question ?? undefined} />
            </div>
          </div>
        </aside>

        {/* Main workspace */}
        <div className="min-w-0 space-y-6">
          <div className="no-print">
            <SearchBar
              initialValue={question ?? ''}
              onSubmit={submitQuestion}
              loading={state.phase === 'loading'}
              size="compact"
            />
          </div>

          <div className="hidden border-b border-line pb-3 print:block">
            <p className="eyebrow">LupaCop · Expediente de contratación pública (SECOP II)</p>
          </div>

          {state.phase === 'idle' && (
            <section className="card space-y-5 p-6 sm:p-8">
              <div>
                <p className="eyebrow mb-1.5">Mesa de investigación</p>
                <h1 className="text-xl font-semibold text-ink">¿Qué quieres investigar en SECOP II?</h1>
                <p className="mt-1 text-sm text-muted">
                  Escribe una pregunta arriba o selecciona uno de estos casos rápidos:
                </p>
              </div>
              <ul className="grid gap-2.5 sm:grid-cols-2">
                {EXAMPLES.slice(0, 4).map((ex) => (
                  <li key={ex.question}>
                    <button
                      type="button"
                      onClick={() => submitQuestion(ex.question)}
                      className="flex h-full w-full flex-col justify-between gap-2 rounded-xl border border-line bg-surface-2/60 p-3.5 text-left transition-colors hover:border-accent/50 hover:bg-surface-2"
                    >
                      <span className="eyebrow text-ink-2">{ex.label}</span>
                      <span className="text-sm text-ink-2">{ex.question}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {state.phase === 'loading' && (
            <PipelineLoading key={state.requestKey} question={state.question} />
          )}

          {state.phase === 'error' && <ErrorCard error={state.error} onRetry={retry} />}

          {state.phase === 'success' && (
            <div className="space-y-5">
              {/* Expediente header & actions */}
              <header className="flex flex-col gap-4 border-b border-line pb-5 sm:flex-row sm:items-end sm:justify-between">
                <div className="min-w-0 space-y-2">
                  <div className="no-print flex flex-wrap items-center gap-2">
                    <RouteBadge route={state.response.metadata.route} />
                    <span className="num text-xs text-subtle">
                      {formatMs(state.response.metadata.latency_ms)} ·{' '}
                      {formatBytes(state.response.metadata.bytes_billed)}
                    </span>
                    {state.fromHistory && (
                      <span className="rounded-full border border-line bg-surface-2 px-2 py-0.5 text-[11px] text-muted">
                        Guardado {relativeTime(state.askedAt)}
                      </span>
                    )}
                  </div>
                  <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
                    {state.question}
                  </h1>
                </div>

                <div className="no-print flex shrink-0 flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={copyShareLink}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
                  >
                    {copiedLink ? (
                      <>
                        <Check className="size-3.5 text-ok" aria-hidden="true" /> Enlace copiado
                      </>
                    ) : (
                      <>
                        <Link2 className="size-3.5" aria-hidden="true" /> Compartir
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={exportPdf}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
                  >
                    <FileDown className="size-3.5" aria-hidden="true" /> Exportar PDF
                  </button>
                  <button
                    type="button"
                    onClick={retry}
                    title="Volver a consultar al backend sin usar el historial local"
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
                  >
                    <RefreshCw className="size-3.5" aria-hidden="true" /> Actualizar
                  </button>
                </div>
              </header>

              {/* Grounded Markdown answer */}
              <AnswerCard answer={state.response.answer} />

              {/* Chart / Table / SECOP II Sources */}
              <EvidenceSection
                response={state.response}
                activeTab={evidenceTab}
                onTabChange={setEvidenceTab}
              />
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
