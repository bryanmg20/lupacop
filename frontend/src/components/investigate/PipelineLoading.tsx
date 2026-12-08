import { Check } from 'lucide-react'
import { useEffect, useState } from 'react'

/**
 * Plain-language progress while /ask runs. The backend doesn't stream stages
 * yet, so steps advance on a timer; they're worded generally enough to stay
 * true whichever path the engine takes. The last step waits for the answer.
 */
const STAGES = [
  { atMs: 0, title: 'Entendiendo tu pregunta' },
  { atMs: 2000, title: 'Buscando en los contratos de SECOP II' },
  { atMs: 5000, title: 'Revisando las cifras' },
  { atMs: 8500, title: 'Redactando la respuesta' },
]

export function PipelineLoading({ question }: { question: string }) {
  const [elapsedMs, setElapsedMs] = useState(0)

  useEffect(() => {
    const start = Date.now()
    const id = window.setInterval(() => {
      setElapsedMs(Date.now() - start)
    }, 250)
    return () => window.clearInterval(id)
  }, [])

  const activeIdx = STAGES.reduce((acc, s, i) => (elapsedMs >= s.atMs ? i : acc), 0)
  const seconds = Math.floor(elapsedMs / 1000)

  return (
    <section aria-live="polite" aria-busy="true" className="border-t-2 border-ink pt-6">
      <h1 className="text-2xl font-medium text-ink sm:text-3xl">{question}</h1>

      <ol className="mt-6 space-y-2.5">
        {STAGES.map((stage, idx) => {
          const done = idx < activeIdx
          const active = idx === activeIdx
          if (idx > activeIdx) return null
          return (
            <li
              key={stage.title}
              className={`flex items-center gap-3 text-[0.975rem] ${active ? 'text-ink' : 'text-muted'}`}
            >
              <span className="grid size-4 shrink-0 place-items-center" aria-hidden="true">
                {done ? (
                  <Check className="size-4 text-ok" />
                ) : (
                  <span className="size-2 animate-pulse rounded-full bg-accent" />
                )}
              </span>
              <span>
                {stage.title}
                {active && <span className="loading-dots" aria-hidden="true" />}
              </span>
            </li>
          )
        })}
      </ol>

      <p className="mt-6 text-sm text-subtle">
        {seconds < 15
          ? 'Suele tardar entre 5 y 15 segundos.'
          : `Llevamos ${seconds} s. Las preguntas con varios filtros pueden tardar un poco más.`}
      </p>
    </section>
  )
}
