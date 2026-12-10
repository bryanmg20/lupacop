import { AlertTriangle, Check, Clock, Copy, RefreshCw, Terminal, WifiOff } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useHealth } from '../../hooks/useHealth'
import { API_DISPLAY, describeRateLimitError, type ApiError } from '../../lib/api'

const DOCKER_CMD = `docker compose up -d`

export function ErrorCard({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const { health, refresh } = useHealth()
  const isBurstLimit = error.kind === 'rate_limit' && (error.rateLimitScope ?? 'burst') === 'burst'
  const [countdown, setCountdown] = useState(() => (isBurstLimit ? (error.retryAfter ?? 30) : 0))
  const [prevError, setPrevError] = useState(error)
  if (prevError !== error) {
    setPrevError(error)
    setCountdown(isBurstLimit ? (error.retryAfter ?? 30) : 0)
  }
  const [copiedCmd, setCopiedCmd] = useState(false)

  // Countdown for temporary burst 429 rate limit
  useEffect(() => {
    if (!isBurstLimit) return
    const id = window.setInterval(() => {
      setCountdown((c) => (c > 0 ? c - 1 : 0))
    }, 1000)
    return () => window.clearInterval(id)
  }, [isBurstLimit, error])

  // On 503, refresh /health and auto-retry once the router comes back online.
  useEffect(() => {
    if (error.kind !== 'unavailable') return
    refresh()
  }, [error, refresh])

  useEffect(() => {
    if (error.kind === 'unavailable' && health.status === 'ok') {
      onRetry()
    }
  }, [error.kind, health.status, onRetry])

  const copyDocker = async () => {
    try {
      await navigator.clipboard.writeText(DOCKER_CMD)
      setCopiedCmd(true)
      window.setTimeout(() => setCopiedCmd(false), 1800)
    } catch {
      /* ignore */
    }
  }

  const rateLimitCopy = describeRateLimitError(error, countdown)

  const meta = {
    validation: {
      icon: AlertTriangle,
      tone: 'text-warn border-warn/30 bg-warn-soft',
      title: 'Revisa el texto de tu pregunta',
      body: 'La pregunta debe tener entre 3 y 1.000 caracteres. Ajústala en el buscador superior y vuelve a intentarlo.',
    },
    rate_limit: {
      icon: Clock,
      tone: 'text-warn border-warn/30 bg-warn-soft',
      title: rateLimitCopy.title,
      body: rateLimitCopy.body,
    },
    unavailable: {
      icon: RefreshCw,
      tone: 'text-warn border-warn/30 bg-warn-soft',
      title: 'El servicio está arrancando',
      body: 'Todavía se está preparando. Lo reintentamos automáticamente en cuanto esté listo.',
    },
    network: {
      icon: WifiOff,
      tone: 'text-danger border-danger/30 bg-danger-soft',
      title: 'No hay conexión con el servidor',
      body: `No pudimos conectar con ${API_DISPLAY}. Asegúrate de que el contenedor Docker o uvicorn de FastAPI esté encendido.`,
    },
    timeout: {
      icon: Clock,
      tone: 'text-warn border-warn/30 bg-warn-soft',
      title: 'La consulta tardó demasiado',
      body: 'Intenta acotar la pregunta a un año o a un departamento.',
    },
    bad_request: {
      icon: AlertTriangle,
      tone: 'text-danger border-danger/30 bg-danger-soft',
      title: 'No pudimos procesar esa pregunta',
      body: 'Intenta reformularla, por ejemplo acotándola a un año, una entidad o un departamento.',
    },
    server: {
      icon: AlertTriangle,
      tone: 'text-danger border-danger/30 bg-danger-soft',
      title: 'Algo salió mal',
      body: 'Ocurrió un problema inesperado. Vuelve a intentarlo en unos segundos.',
    },
  }[error.kind]

  const Icon = meta.icon

  return (
    <section role="alert" className="card p-6 sm:p-8">
      <div className="flex items-start gap-4">
        <div className={`grid size-11 shrink-0 place-items-center rounded-md border ${meta.tone}`}>
          <Icon className={`size-5 ${error.kind === 'unavailable' ? 'animate-spin' : ''}`} aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1 space-y-3">
          <div>
            <h2 className="text-lg font-semibold text-ink">{meta.title}</h2>
            <p className="mt-1 text-sm leading-relaxed text-muted">{meta.body}</p>
          </div>

          {error.detail && (
            <p className="rounded-lg border border-line bg-surface-2 px-3 py-2 font-mono text-xs text-ink-2">
              {error.detail}
            </p>
          )}

          {error.kind === 'network' && (
            <div className="overflow-hidden rounded-md border border-line bg-surface-2">
              <div className="flex items-center justify-between border-b border-line px-3.5 py-2 text-xs text-muted">
                <span className="inline-flex items-center gap-1.5 font-mono">
                  <Terminal className="size-3.5" aria-hidden="true" /> Levantar FastAPI en Docker
                </span>
                <button
                  type="button"
                  onClick={copyDocker}
                  className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium hover:bg-surface-3 hover:text-ink"
                >
                  {copiedCmd ? (
                    <>
                      <Check className="size-3 text-ok" aria-hidden="true" /> Copiado
                    </>
                  ) : (
                    <>
                      <Copy className="size-3" aria-hidden="true" /> Copiar
                    </>
                  )}
                </button>
              </div>
              <pre className="overflow-x-auto p-3.5 font-mono text-xs leading-relaxed text-ink-2">
                <code>{DOCKER_CMD}</code>
              </pre>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 pt-1">
            {error.kind !== 'validation' && (
              <button
                type="button"
                onClick={onRetry}
                disabled={error.kind === 'rate_limit' && rateLimitCopy.showCountdown && countdown > 0}
                className="inline-flex items-center gap-2 rounded-md bg-ink px-4 py-2 text-xs font-medium text-canvas transition-colors hover:bg-accent hover:text-accent-ink disabled:cursor-not-allowed disabled:opacity-45"
              >
                <RefreshCw className="size-3.5" aria-hidden="true" />
                {error.kind === 'rate_limit' && rateLimitCopy.showCountdown && countdown > 0
                  ? `Reintentar en ${countdown} s`
                  : 'Reintentar'}
              </button>
            )}
            {error.kind === 'network' && (
              <button
                type="button"
                onClick={refresh}
                className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface px-3.5 py-2 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
              >
                Comprobar conexión
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
