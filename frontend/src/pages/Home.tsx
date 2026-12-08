import { ArrowRight, ArrowUpRight, ShieldCheck } from 'lucide-react'
import { motion } from 'motion/react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { RecentGrid } from '../components/History'
import { MagnifierField } from '../components/MagnifierField'
import { SearchBar } from '../components/SearchBar'
import { useCountUp } from '../hooks/useCountUp'
import { useHealth } from '../hooks/useHealth'
import { EXAMPLES, PROJECT_FACTS, type ExampleCategory } from '../lib/content'
import { formatInt } from '../lib/format'
import { investigateHref, withViewTransition } from '../lib/routes'

type FilterCategory = 'all' | ExampleCategory

const FILTERS: { id: FilterCategory; label: string }[] = [
  { id: 'all', label: 'Todas' },
  { id: 'contratos', label: 'Contratos' },
  { id: 'cifras', label: 'Cifras y rankings' },
  { id: 'combinadas', label: 'Combinadas' },
]

function MetricTile({
  value,
  suffix = '',
  prefix = '',
  label,
  sublabel,
}: {
  value: number
  suffix?: string
  prefix?: string
  label: string
  sublabel: string
}) {
  const { ref, value: current } = useCountUp(value)
  return (
    <div className="flex flex-col gap-1 border-t border-line pt-4 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-6 sm:first:border-l-0 sm:first:pl-0">
      <span
        ref={ref}
        className="num text-2xl font-semibold tracking-tight text-ink sm:text-[1.7rem]"
      >
        {prefix}
        {formatInt(Math.round(current))}
        {suffix}
      </span>
      <span className="text-sm font-medium text-ink-2">{label}</span>
      <span className="text-xs text-subtle">{sublabel}</span>
    </div>
  )
}

export function Home() {
  const navigate = useNavigate()
  const { health } = useHealth()
  const [filter, setFilter] = useState<FilterCategory>('all')

  const contractsCount =
    (health.status === 'ok' || health.status === 'degraded') && health.data.contracts_count
      ? health.data.contracts_count
      : PROJECT_FACTS.contracts

  const goInvestigate = (question: string) => {
    withViewTransition(() => {
      navigate(investigateHref(question))
    })
  }

  const visibleExamples = filter === 'all' ? EXAMPLES : EXAMPLES.filter((e) => e.category === filter)

  return (
    <div className="space-y-20 pb-8">
      {/* Hero */}
      <section className="relative overflow-hidden border-b border-line/80">
        <div className="paper-grid pointer-events-none absolute inset-0 opacity-70" aria-hidden="true" />
        <MagnifierField />
        {/* Soft radial veil behind the central column so foreground text and search integrate into the field */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              'radial-gradient(ellipse 56% 58% at 50% 50%, color-mix(in oklab, var(--color-canvas) 84%, transparent) 0%, color-mix(in oklab, var(--color-canvas) 45%, transparent) 55%, transparent 100%)',
          }}
        />

        <div className="relative mx-auto flex max-w-4xl flex-col items-center px-5 pt-16 pb-20 text-center sm:pt-24 sm:pb-24">
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4 }}
            className="mb-6 flex items-center gap-3 font-mono text-[11px] tracking-[0.18em] text-muted uppercase"
          >
            <span className="h-px w-6 bg-accent/70" aria-hidden="true" />
            <span>SECOP II · Contratación pública de Colombia</span>
            <span className="h-px w-6 bg-accent/70" aria-hidden="true" />
          </motion.div>

          <motion.h1
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, delay: 0.05 }}
            className="max-w-3xl text-4xl font-semibold tracking-tight text-ink sm:text-5xl lg:text-[3.5rem] lg:leading-[1.08]"
          >
            Pregúntale a la{' '}
            <span className="relative inline-block">
              <span className="relative z-10">contratación pública</span>
              <span
                aria-hidden="true"
                className="absolute inset-x-0 bottom-1 -z-0 h-3 rounded-sm bg-highlight/80 sm:bottom-1.5 sm:h-3.5"
              />
            </span>
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, delay: 0.1 }}
            className="mt-5 max-w-2xl text-base leading-relaxed text-muted sm:text-lg"
          >
            Haz una pregunta en español sobre{' '}
            <span className="num font-medium text-ink">{formatInt(contractsCount)}</span> contratos de SECOP II
            y recibe un expediente verificable con gráficos, tablas exportables, SQL auditado y enlaces oficiales.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, delay: 0.15 }}
            className="mt-9 w-full max-w-3xl text-left"
          >
            <SearchBar
              onSubmit={goInvestigate}
              size="hero"
              autoFocus
              disabled={false}
            />
            {health.status === 'offline' && (
              <p className="mt-2 px-2 text-xs text-warn">
                El backend local no responde ahora mismo. Igual puedes abrir un expediente guardado en tu historial o
                iniciar la API en <code className="font-mono">127.0.0.1:8080</code>.
              </p>
            )}
          </motion.div>
        </div>
      </section>

      {/* Measured project metrics strip */}
      <section aria-label="Métricas del proyecto" className="mx-auto w-full max-w-5xl px-5">
        <div className="card grid gap-6 p-6 sm:grid-cols-2 lg:grid-cols-4">
          <MetricTile
            value={contractsCount}
            label="Contratos en BigQuery"
            sublabel="Capa gold.contracts particionada"
          />
          <MetricTile
            value={PROJECT_FACTS.evalPass}
            suffix={` / ${PROJECT_FACTS.evalTotal}`}
            label="Evaluación MVP"
            sublabel="100% precisión de ruta y grounding"
          />
          <MetricTile
            value={PROJECT_FACTS.analyticalMiB}
            suffix=" MiB"
            label="Por consulta analítica"
            sublabel={`Tope duro de ${PROJECT_FACTS.bytesCapMiB} MiB`}
          />
          <MetricTile
            value={PROJECT_FACTS.verifiableUrls}
            label="Enlaces verificables"
            sublabel="Directos al proceso en SECOP II"
          />
        </div>
      </section>

      {/* Example prompts */}
      <section aria-labelledby="examples-title" className="mx-auto w-full max-w-5xl px-5">
        <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="eyebrow mb-1.5">Preguntas de ejemplo</p>
            <h2 id="examples-title" className="text-2xl font-semibold tracking-tight text-ink">
              Abre un expediente de ejemplo
            </h2>
          </div>
          <div
            role="group"
            aria-label="Filtrar ejemplos por tipo de pregunta"
            className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-line bg-surface p-1"
          >
            {FILTERS.map((f) => {
              const active = filter === f.id
              return (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setFilter(f.id)}
                  aria-pressed={active}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                    active ? 'bg-ink text-canvas' : 'text-muted hover:bg-surface-2 hover:text-ink'
                  }`}
                >
                  {f.label}
                </button>
              )
            })}
          </div>
        </div>

        <ul className="grid gap-3.5 sm:grid-cols-2">
          {visibleExamples.map((ex) => (
            <li key={ex.question}>
              <button
                type="button"
                onClick={() => goInvestigate(ex.question)}
                className="card group flex h-full w-full flex-col justify-between gap-4 p-5 text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-line-strong hover:bg-surface-2/40"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-3">
                    <span className="eyebrow text-ink-2">{ex.label}</span>
                    <span className="text-xs text-subtle">{ex.hint}</span>
                  </div>
                  <p className="text-[0.975rem] leading-snug font-medium text-ink">
                    {ex.question}
                  </p>
                </div>

                <div className="flex items-center justify-end border-t border-line/70 pt-3 text-xs">
                  <span className="inline-flex items-center gap-1 font-medium text-accent transition-transform group-hover:translate-x-0.5">
                    Investigar <ArrowRight className="size-3.5" aria-hidden="true" />
                  </span>
                </div>
              </button>
            </li>
          ))}
        </ul>
      </section>

      {/* Local history */}
      <RecentGrid />

      {/* Transparency / Architecture teaser */}
      <section aria-labelledby="transparency-title" className="mx-auto w-full max-w-5xl px-5">
        <div className="card relative overflow-hidden p-6 sm:p-8">
          <div className="flex flex-col gap-6 md:flex-row md:items-center md:justify-between">
            <div className="max-w-2xl space-y-2.5">
              <div className="inline-flex items-center gap-2 text-xs font-medium text-accent">
                <ShieldCheck className="size-4" aria-hidden="true" />
                <span>Transparencia auditable</span>
              </div>
              <h2 id="transparency-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
                Cada cifra viene con su SQL, su costo en BigQuery y sus contratos originales
              </h2>
              <p className="text-sm leading-relaxed text-muted">
                A diferencia de un chat genérico, LupaCop valida el AST de cada consulta con{' '}
                <code className="font-mono text-xs text-ink-2">sqlglot</code>, limita el escaneo a{' '}
                <span className="num text-ink-2">{PROJECT_FACTS.bytesCapMiB} MiB</span> y muestra la ruta exacta que
                tomó el router de Gemini.
              </p>
            </div>
            <Link
              to="/como-funciona"
              viewTransition
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-line-strong bg-surface-2 px-4 py-2.5 text-sm font-medium text-ink transition-colors hover:border-accent/60 hover:bg-accent-soft"
            >
              Ver arquitectura
              <ArrowUpRight className="size-4 text-subtle" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </section>
    </div>
  )
}
