import { ArrowRight } from 'lucide-react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { RecentGrid } from '../components/History'
import { MagnifierField } from '../components/MagnifierField'
import { SearchBar } from '../components/SearchBar'
import { useHealth } from '../hooks/useHealth'
import { EXAMPLES, EXAMPLE_GROUPS, PROJECT_FACTS } from '../lib/content'
import { formatInt } from '../lib/format'
import { investigateHref, parseInitialQueryRedirect, withViewTransition } from '../lib/routes'

/** Short, hand-picked prompts for data journalists and citizen oversight (*veedurías*). */
const QUICK_PROMPTS = [EXAMPLES[3], EXAMPLES[4], EXAMPLES[0]]

export function Home() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { health } = useHealth()

  const redirectTarget = parseInitialQueryRedirect(params.toString())
  if (redirectTarget) {
    return <Navigate to={redirectTarget} replace />
  }

  const contractsCount =
    (health.status === 'ok' || health.status === 'degraded') && health.data.contracts_count
      ? health.data.contracts_count
      : PROJECT_FACTS.contracts

  const goInvestigate = (question: string) => {
    withViewTransition(() => {
      navigate(investigateHref(question))
    })
  }

  return (
    <div className="space-y-20 pb-8">
      {/* Hero */}
      <section className="relative overflow-hidden border-b border-line">
        <div className="paper-grid pointer-events-none absolute inset-0 opacity-70" aria-hidden="true" />
        <MagnifierField />
        {/* Soft radial veil behind the foreground column so text and search stay crisp over the field */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              'radial-gradient(ellipse 62% 64% at 50% 50%, color-mix(in oklab, var(--color-canvas) 88%, transparent) 0%, color-mix(in oklab, var(--color-canvas) 52%, transparent) 58%, transparent 100%)',
          }}
        />

        <div className="relative mx-auto flex max-w-4xl flex-col items-center px-5 pt-14 pb-14 text-center sm:pt-20 sm:pb-16">
          <p className="text-sm font-medium text-muted">
            Para periodistas de datos, veedurías ciudadanas e investigadores · SECOP II
          </p>

          <h1 className="mt-4 max-w-3xl text-[2.6rem] leading-[1.05] font-medium text-ink sm:text-6xl">
            Investiga la contratación pública con cifras verificables
          </h1>

          <p className="mt-5 max-w-2xl text-lg leading-relaxed text-ink-2">
            Haz preguntas en español sobre{' '}
            <span className="num font-medium text-ink">{formatInt(contractsCount)}</span>{' '}
            <strong className="font-medium text-ink">contratos electrónicos firmados en SECOP II</strong>. LupaCop
            responde con cifras trazables, gráficos exportables y el enlace oficial a cada proceso (no incluye procesos
            sin firma ni SECOP I).
          </p>

          <div className="mt-9 w-full max-w-3xl text-left">
            <SearchBar onSubmit={goInvestigate} size="hero" autoFocus disabled={false} />
            {health.status === 'offline' && (
              <p className="mt-1 px-1 text-sm text-warn">
                El servidor no responde en este momento. Puedes abrir una consulta guardada en tu historial.
              </p>
            )}
          </div>

          <div className="mt-6 w-full max-w-3xl text-left">
            <p className="text-sm text-muted">Prueba con:</p>
            <ul className="mt-2 space-y-1.5">
              {QUICK_PROMPTS.map((ex) => (
                <li key={ex.question}>
                  <button
                    type="button"
                    onClick={() => goInvestigate(ex.question)}
                    className="group inline-flex items-baseline gap-2 text-left text-[0.975rem] text-ink-2 transition-colors hover:text-accent"
                  >
                    <ArrowRight
                      className="size-3.5 shrink-0 translate-y-0.5 text-subtle transition-colors group-hover:text-accent"
                      aria-hidden="true"
                    />
                    <span className="underline decoration-line-strong underline-offset-4 group-hover:decoration-current">
                      {ex.question}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* More examples, grouped */}
      <section aria-labelledby="examples-title" className="mx-auto w-full max-w-5xl px-5">
        <h2 id="examples-title" className="text-2xl font-medium text-ink sm:text-3xl">
          Más preguntas para empezar
        </h2>
        <p className="mt-2 max-w-2xl text-muted">
          Puedes buscar contratos concretos, pedir cifras y rankings, o combinar las dos cosas en una sola pregunta.
        </p>

        <div className="mt-8 grid gap-10 md:grid-cols-3 md:gap-8">
          {EXAMPLE_GROUPS.map((group) => (
            <div key={group.id}>
              <h3 className="border-b border-ink pb-2 text-sm font-semibold text-ink">{group.label}</h3>
              <ul className="divide-y divide-line">
                {EXAMPLES.filter((e) => e.category === group.id).map((ex) => (
                  <li key={ex.question}>
                    <button
                      type="button"
                      onClick={() => goInvestigate(ex.question)}
                      className="group block w-full py-3.5 text-left"
                    >
                      <span className="block text-[0.95rem] leading-snug text-ink-2 transition-colors group-hover:text-accent">
                        {ex.question}
                      </span>
                      <span className="mt-1 block text-xs text-subtle">{ex.hint}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      {/* Local history */}
      <RecentGrid />

      {/* Trust note */}
      <section aria-labelledby="trust-title" className="mx-auto w-full max-w-5xl px-5">
        <div className="grid gap-6 border-t border-line pt-10 md:grid-cols-[1fr_2fr] md:gap-12">
          <h2 id="trust-title" className="text-2xl font-medium text-ink">
            ¿Cómo sé que la respuesta es cierta?
          </h2>
          <div className="space-y-4 text-ink-2">
            <p className="leading-relaxed">
              Las respuestas se redactan con IA, pero las cifras salen directamente de los datos oficiales. Cada
              respuesta trae los contratos en los que se basa, con el enlace al proceso en SECOP II, y la tabla que
              puedes descargar y revisar por tu cuenta.
            </p>
            <p className="leading-relaxed">
              Si quieres ir más a fondo, cada consulta guarda también los detalles técnicos de cómo se obtuvo.
            </p>
            <Link to="/como-funciona" viewTransition className="link inline-flex items-center gap-1 text-sm font-medium">
              Ver cómo funciona
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </section>
    </div>
  )
}
