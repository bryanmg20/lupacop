import {
  Brain,
  CheckCircle2,
  Cloud,
  Database,
  Globe,
  Layers,
  Lock,
  Scale,
  Server,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { useState } from 'react'
import { useHealth } from '../hooks/useHealth'
import { PROJECT_FACTS } from '../lib/content'
import { formatInt } from '../lib/format'

interface PipelineNode {
  id: string
  step: string
  title: string
  subtitle: string
  icon: typeof Cloud
  metrics: { label: string; value: string }[]
  summary: string
  details: string[]
}

const NODES: PipelineNode[] = [
  {
    id: 'secop',
    step: '01',
    title: 'SECOP II (Socrata)',
    subtitle: 'Fuente oficial abierta',
    icon: Globe,
    metrics: [
      { label: 'API', value: 'Socrata Open Data' },
      { label: 'Ingesta', value: 'Paginada + incremental' },
      { label: 'Lookback', value: '3 días' },
    ],
    summary:
      'Extracción en Python contra el portal de datos abiertos de Colombia Compra Eficiente, con reintentos y paginación controlada.',
    details: [
      'Checkpoints resumibles en Google Cloud Storage (gs://<bucket>/checkpoints/contracts.json).',
      'Registro de auditoría de cada corrida en raw.ingestion_runs.',
      'Modo inicial (backfill) y modo incremental calculando watermark sobre raw.contracts.',
    ],
  },
  {
    id: 'raw',
    step: '02',
    title: 'BigQuery raw',
    subtitle: 'Append-only JSON',
    icon: Cloud,
    metrics: [
      { label: 'Filas raw', value: formatInt(PROJECT_FACTS.rawRows) },
      { label: 'Almacenamiento', value: '519,7 MiB' },
      { label: 'Región', value: 'us-central1' },
    ],
    summary:
      'Capa inmutable de aterrizaje que preserva las columnas originales de SECOP II sin pérdida de información para reprocesamiento seguro.',
    details: [
      'Tabla raw.contracts con escritura append-only y trazabilidad por run_id e ingested_at.',
      'Permite reconstruir toda la capa analítica si cambian las reglas de negocio en dbt.',
    ],
  },
  {
    id: 'clean',
    step: '03',
    title: 'dbt clean',
    subtitle: 'Vista tipada y deduplicada',
    icon: Layers,
    metrics: [
      { label: 'Filas únicas', value: formatInt(PROJECT_FACTS.contracts) },
      { label: 'Columnas', value: '99 tipadas' },
      { label: 'Costo vista', value: '0 MiB' },
    ],
    summary:
      'clean.stg_contracts normaliza fechas, montos COP, departamentos y elimina duplicados mediante macros reutilizables de dbt-bigquery.',
    details: [
      '0 duplicados tras deduplicación determinista por record_id.',
      'Pruebas de esquema y pruebas unitarias ejecutadas en cada cambio del repositorio.',
    ],
  },
  {
    id: 'gold',
    step: '04',
    title: 'BigQuery gold',
    subtitle: 'OBT incremental',
    icon: Database,
    metrics: [
      { label: 'Filas', value: formatInt(PROJECT_FACTS.contracts) },
      { label: 'Columnas', value: String(PROJECT_FACTS.goldColumns) },
      { label: 'Peso lógico', value: `${PROJECT_FACTS.goldMiB} MiB` },
    ],
    summary:
      'gold.contracts es el mart analítico incremental particionado mensualmente por signing_date y clusterizado por departamento, entidad y proveedor.',
    details: [
      'Re-ejecución incremental MERGE procesa solo ~5,2 MiB (~99% menos escaneo).',
      `${PROJECT_FACTS.dbtTests} pruebas dbt automatizadas (22 PASS, 5 WARN documentando anomalías reales de SECOP II, 0 ERROR).`,
      'Almacenamiento total del proyecto: 0,983 GiB dentro del nivel gratuito de 10 GiB.',
    ],
  },
  {
    id: 'vectors',
    step: '05',
    title: 'Embeddings + Vector Index',
    subtitle: 'Búsqueda semántica CPU',
    icon: Brain,
    metrics: [
      { label: 'Modelo', value: 'multilingual-e5-small' },
      { label: 'Dimensiones', value: `${PROJECT_FACTS.embeddingDims}d` },
      { label: 'Costo inferencia', value: '$0 (ONNX CPU)' },
    ],
    summary:
      'Pipeline incremental con fastembed que vectoriza el objeto y contexto de cada contrato en gold.contract_embeddings con índice IVF / COSINE.',
    details: [
      'BigQuery VECTOR_SEARCH con pushdown de filtros por department y signing_date.',
      'Permite encontrar contratos por significado (ej. "alimentación escolar PAE" o "mantenimiento vial") sin depender de palabras exactas.',
    ],
  },
  {
    id: 'router',
    step: '06',
    title: 'Router Gemini + sqlglot',
    subtitle: 'Híbrido RAG + Text-to-SQL',
    icon: Sparkles,
    metrics: [
      { label: 'Evaluación', value: `${PROJECT_FACTS.evalPass}/${PROJECT_FACTS.evalTotal} (100%)` },
      { label: 'SQL analítico', value: `${PROJECT_FACTS.analyticalMiB} MiB` },
      { label: 'Mediana', value: `${PROJECT_FACTS.medianLatencyS} s` },
    ],
    summary:
      'Gemini Flash decide dinámicamente si invocar search_contracts_semantic, run_analytics_sql o ambas en un mismo turno, y deduce el gráfico.',
    details: [
      'RAG vectorial puro falla en sumas y rankings porque solo lee top_k; por eso agregaciones y series de tiempo van por Text-to-SQL exacto.',
      'sqlglot valida el AST de cada query antes de tocar BigQuery.',
    ],
  },
  {
    id: 'api',
    step: '07',
    title: 'FastAPI + LupaCop Web',
    subtitle: 'Expediente auditable',
    icon: Server,
    metrics: [
      { label: 'Endpoints', value: 'GET /health · POST /ask' },
      { label: 'Empaquetado', value: 'Docker (Cloud Run)' },
      { label: 'Frontend', value: 'React + Vite + Recharts' },
    ],
    summary:
      'API en FastAPI con rate-limiting, pesos ONNX precargados en la imagen Docker y esta interfaz web enfocada en evidencia verificable.',
    details: [
      'Cada respuesta entrega narrativa en Markdown, datos tabulares, especificación de gráfico, fuentes SECOP II y metadatos de ejecución.',
      'Historial local en el navegador, deep links (?q=), exportación a CSV, PNG y Markdown.',
    ],
  },
]

export default function HowItWorks() {
  const { health } = useHealth()
  const [activeId, setActiveId] = useState<string>('router')
  const contractsCount =
    (health.status === 'ok' || health.status === 'degraded') && health.data.contracts_count
      ? health.data.contracts_count
      : PROJECT_FACTS.contracts
  const baseActive = NODES.find((n) => n.id === activeId) ?? NODES[0]
  const active =
    baseActive.id === 'clean' || baseActive.id === 'gold'
      ? {
          ...baseActive,
          metrics: baseActive.metrics.map((m, idx) =>
            idx === 0 ? { ...m, value: formatInt(contractsCount) } : m,
          ),
        }
      : baseActive
  const ActiveIcon = active.icon

  return (
    <div className="mx-auto max-w-6xl space-y-16 px-5 py-10 sm:py-14">
      {/* Header */}
      <header className="max-w-3xl space-y-3">
        <p className="eyebrow">Arquitectura e ingeniería de datos</p>
        <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
          Cómo LupaCop convierte SECOP II en respuestas auditables
        </h1>
        <p className="text-base leading-relaxed text-muted">
          Desde la API abierta de Socrata hasta el expediente en pantalla: un pipeline ELT en Google Cloud (BigQuery +
          GCS + dbt) combinado con búsqueda vectorial y Text-to-SQL protegido.
        </p>
      </header>

      {/* Interactive pipeline diagram */}
      <section aria-labelledby="pipeline-heading" className="space-y-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="pipeline-heading" className="eyebrow">
            Pipeline interactivo · haz clic en cada etapa
          </h2>
          <span className="text-xs text-subtle">Métricas medidas en el proyecto lupacop-data</span>
        </div>

        <ol className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-7">
          {NODES.map((node) => {
            const Icon = node.icon
            const selected = node.id === active.id
            return (
              <li key={node.id}>
                <button
                  type="button"
                  onClick={() => setActiveId(node.id)}
                  aria-pressed={selected}
                  className={`flex h-full w-full flex-col justify-between gap-3 rounded-xl border p-3.5 text-left transition-all ${
                    selected
                      ? 'border-accent bg-accent-soft shadow-sm'
                      : 'border-line bg-surface hover:border-line-strong hover:bg-surface-2/60'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="num text-[11px] font-semibold text-subtle">{node.step}</span>
                    <Icon
                      className={`size-4 ${selected ? 'text-accent' : 'text-muted'}`}
                      aria-hidden="true"
                    />
                  </div>
                  <div>
                    <p className="text-xs font-semibold text-ink">{node.title}</p>
                    <p className="mt-0.5 text-[11px] text-subtle">{node.subtitle}</p>
                  </div>
                </button>
              </li>
            )
          })}
        </ol>

        {/* Active stage detail panel */}
        <article className="card p-6 sm:p-8">
          <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <div className="grid size-10 place-items-center rounded-xl border border-accent/40 bg-accent-soft text-accent">
                  <ActiveIcon className="size-5" aria-hidden="true" />
                </div>
                <div>
                  <p className="eyebrow">Etapa {active.step}</p>
                  <h3 className="text-xl font-semibold text-ink">{active.title}</h3>
                </div>
              </div>
              <p className="text-sm leading-relaxed text-ink-2">{active.summary}</p>
              <ul className="space-y-2 text-sm text-muted">
                {active.details.map((item) => (
                  <li key={item} className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" aria-hidden="true" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <dl className="grid content-start gap-3 sm:grid-cols-3 lg:grid-cols-1">
              {active.metrics.map((m) => (
                <div key={m.label} className="rounded-xl border border-line bg-surface-2/70 px-4 py-3">
                  <dt className="eyebrow">{m.label}</dt>
                  <dd className="num mt-1 text-base font-semibold text-ink">{m.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        </article>
      </section>

      {/* 3 Security Guardrails */}
      <section aria-labelledby="guardrails-heading" className="space-y-6">
        <div>
          <p className="eyebrow mb-1.5">Defensa en profundidad</p>
          <h2 id="guardrails-heading" className="text-2xl font-semibold tracking-tight text-ink">
            Las 3 barreras contra costos desbocados y alucinaciones
          </h2>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          <article className="card space-y-3 p-6">
            <div className="grid size-10 place-items-center rounded-xl border border-line bg-surface-2 text-accent">
              <Lock className="size-5" aria-hidden="true" />
            </div>
            <h3 className="text-base font-semibold text-ink">1. Guardrails AST con sqlglot</h3>
            <p className="text-sm leading-relaxed text-muted">
              Cada consulta generada se parsea con <code className="font-mono text-xs text-ink-2">sqlglot</code>{' '}
              (dialecto BigQuery): se rechazan múltiples sentencias y cualquier DDL/DML (<code className="font-mono text-xs">DROP</code>,{' '}
              <code className="font-mono text-xs">DELETE</code>, <code className="font-mono text-xs">MERGE</code>).
              Solo se permite leer <code className="font-mono text-xs text-ink-2">gold.contracts</code> con{' '}
              <code className="font-mono text-xs">LIMIT &lt;= {PROJECT_FACTS.sqlRowLimit}</code>.
            </p>
          </article>

          <article className="card space-y-3 p-6">
            <div className="grid size-10 place-items-center rounded-xl border border-line bg-surface-2 text-accent">
              <Scale className="size-5" aria-hidden="true" />
            </div>
            <h3 className="text-base font-semibold text-ink">2. Tope de costo en BigQuery</h3>
            <p className="text-sm leading-relaxed text-muted">
              Tanto <code className="font-mono text-xs text-ink-2">VECTOR_SEARCH</code> como Text-to-SQL imponen{' '}
              <code className="font-mono text-xs text-ink-2">maximum_bytes_billed = {PROJECT_FACTS.bytesCapMiB} MiB</code>.
              Gracias al particionamiento mensual por <code className="font-mono text-xs">signing_date</code>, las
              consultas analíticas facturan exactamente <span className="num text-ink-2">10,0 MiB</span>.
            </p>
          </article>

          <article className="card space-y-3 p-6">
            <div className="grid size-10 place-items-center rounded-xl border border-line bg-surface-2 text-accent">
              <ShieldCheck className="size-5" aria-hidden="true" />
            </div>
            <h3 className="text-base font-semibold text-ink">3. Respuestas fundamentadas</h3>
            <p className="text-sm leading-relaxed text-muted">
              El prompt prohíbe inventar montos, fechas o URLs fuera de las salidas reales de BigQuery. Cada respuesta
              adjunta los datos tabulares y los enlaces oficiales <code className="font-mono text-xs">process_url</code>{' '}
              al portal SECOP II.
            </p>
          </article>
        </div>
      </section>
    </div>
  )
}
