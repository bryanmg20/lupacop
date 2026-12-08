import { Check, LoaderCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Lens } from '../Brand'

const STAGES = [
  {
    atMs: 0,
    title: 'Interpretando tu pregunta',
    detail: 'Normalizando intención, entidades y rango temporal en español.',
  },
  {
    atMs: 1800,
    title: 'Router Gemini seleccionando estrategia',
    detail: 'Decidiendo entre búsqueda semántica (VECTOR_SEARCH), Text-to-SQL o ambas.',
  },
  {
    atMs: 4500,
    title: 'Consultando BigQuery (gold.contracts)',
    detail: 'Ejecutando búsqueda vectorial o SQL validado por sqlglot con tope de 500 MiB.',
  },
  {
    atMs: 8500,
    title: 'Verificando cifras y enlaces SECOP II',
    detail: 'Consolidando tablas, gráficos y referencias verificables para el expediente.',
  },
]

export function PipelineLoading({ question }: { question: string }) {
  const [elapsedMs, setElapsedMs] = useState(0)

  useEffect(() => {
    const start = Date.now()
    const id = window.setInterval(() => {
      setElapsedMs(Date.now() - start)
    }, 200)
    return () => window.clearInterval(id)
  }, [])

  const activeIdx = STAGES.reduce((acc, s, i) => (elapsedMs >= s.atMs ? i : acc), 0)

  return (
    <section
      aria-live="polite"
      aria-busy="true"
      className="card relative overflow-hidden p-6 sm:p-8"
    >
      <div className="flex flex-col gap-6 sm:flex-row sm:items-start">
        <div className="relative grid size-20 shrink-0 place-items-center rounded-2xl border border-line bg-surface-2">
          <Lens scanning className="size-16" />
        </div>

        <div className="min-w-0 flex-1 space-y-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <p className="eyebrow">Armando expediente</p>
              <h2 className="mt-1 text-lg font-semibold text-ink">{question}</h2>
            </div>
            <span className="num rounded-full border border-line bg-surface-2 px-2.5 py-1 text-xs text-muted">
              {(elapsedMs / 1000).toFixed(1)} s
            </span>
          </div>

          <ol className="space-y-3">
            {STAGES.map((stage, idx) => {
              const done = idx < activeIdx
              const active = idx === activeIdx
              return (
                <li
                  key={stage.title}
                  className={`flex items-start gap-3 transition-opacity duration-300 ${
                    done || active ? 'opacity-100' : 'opacity-40'
                  }`}
                >
                  <span
                    className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border text-[11px] ${
                      done
                        ? 'border-ok/40 bg-ok-soft text-ok'
                        : active
                          ? 'border-accent/50 bg-accent-soft text-accent'
                          : 'border-line bg-surface-2 text-subtle'
                    }`}
                    aria-hidden="true"
                  >
                    {done ? (
                      <Check className="size-3" />
                    ) : active ? (
                      <LoaderCircle className="size-3 animate-spin" />
                    ) : (
                      idx + 1
                    )}
                  </span>
                  <div className="min-w-0">
                    <p className={`text-sm font-medium ${active ? 'text-ink' : 'text-ink-2'}`}>{stage.title}</p>
                    <p className="text-xs text-subtle">{stage.detail}</p>
                  </div>
                </li>
              )
            })}
          </ol>

          <p className="border-t border-line pt-3 text-xs text-subtle">
            Etapas ilustrativas mientras el motor consulta los datos oficiales de SECOP II.
          </p>
        </div>
      </div>
    </section>
  )
}
