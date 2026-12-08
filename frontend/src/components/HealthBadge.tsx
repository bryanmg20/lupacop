import { useHealth } from '../hooks/useHealth'
import { API_DISPLAY } from '../lib/api'

const STYLES = {
  ok: { dot: 'bg-ok', label: 'En línea', text: 'text-muted' },
  degraded: { dot: 'bg-warn', label: 'Con fallas', text: 'text-warn' },
  offline: { dot: 'bg-danger', label: 'Sin conexión', text: 'text-danger' },
  checking: { dot: 'bg-subtle', label: 'Conectando…', text: 'text-subtle' },
} as const

export function HealthBadge({ compact = false }: { compact?: boolean }) {
  const { health, refresh } = useHealth()
  const s = STYLES[health.status]

  let detail = `API: ${API_DISPLAY}`
  if (health.status === 'ok' || health.status === 'degraded') {
    const d = health.data
    detail = [
      `Estado: ${d.status === 'ok' ? 'operativo' : 'degradado'}`,
      `Router: ${d.router_ready ? 'listo' : 'no disponible'}`,
      `Embeddings: ${d.model_loaded ? 'cargado' : 'no cargado'} (${d.embedding_model})`,
      d.detail ? `Detalle: ${d.detail}` : null,
      `API: ${API_DISPLAY}`,
      'Clic para verificar de nuevo',
    ]
      .filter(Boolean)
      .join('\n')
  } else if (health.status === 'offline') {
    detail = `${health.error}\nAPI: ${API_DISPLAY}\nClic para reintentar`
  }

  return (
    <button
      type="button"
      onClick={refresh}
      title={detail}
      aria-label={`Estado del backend: ${s.label}. Clic para verificar de nuevo.`}
      className={`inline-flex h-9 items-center gap-2 rounded-md px-2.5 text-xs transition-colors hover:bg-surface-2 hover:text-ink ${s.text}`}
    >
      <span
        className={`size-1.5 rounded-full ${s.dot} ${health.status === 'checking' ? 'animate-pulse' : ''}`}
        aria-hidden="true"
      />
      {!compact && <span>{s.label}</span>}
      <span role="status" className="sr-only-live">
        {s.label}
      </span>
    </button>
  )
}
