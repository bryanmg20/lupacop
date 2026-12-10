import type { AskResponse, HealthResponse } from './types'
import { getVisitorId } from './visitor'

const RAW_BASE = (import.meta.env.VITE_API_URL as string | undefined)?.trim()
/** Absolute FastAPI URL in production, Vite dev proxy (`/api`) locally. */
export const API_BASE = RAW_BASE ? RAW_BASE.replace(/\/+$/, '') : '/api'
export const API_DISPLAY = RAW_BASE || 'http://127.0.0.1:8080 (proxy /api)'

export const QUESTION_MIN = 3
export const QUESTION_MAX = 1000
const ASK_TIMEOUT_MS = 90_000
const HEALTH_TIMEOUT_MS = 6_000

export type ApiErrorKind =
  | 'validation'
  | 'rate_limit'
  | 'unavailable'
  | 'bad_request'
  | 'server'
  | 'network'
  | 'timeout'

export type RateLimitScope = 'burst' | 'daily_ip' | 'daily_global' | 'daily_bytes'

const RATE_LIMIT_SCOPES: ReadonlySet<RateLimitScope> = new Set([
  'burst',
  'daily_ip',
  'daily_global',
  'daily_bytes',
])

function parseOptionalNumber(raw: string | null): number | undefined {
  if (raw === null || raw.trim() === '') return undefined
  const parsed = Number(raw)
  return Number.isFinite(parsed) ? parsed : undefined
}

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly status?: number
  readonly retryAfter?: number
  readonly rateLimitScope?: RateLimitScope
  readonly rateLimitRemaining?: number
  readonly rateLimitReset?: number
  readonly detail?: string

  constructor(
    kind: ApiErrorKind,
    message: string,
    opts: {
      status?: number
      retryAfter?: number
      rateLimitScope?: RateLimitScope
      rateLimitRemaining?: number
      rateLimitReset?: number
      detail?: string
    } = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.kind = kind
    this.status = opts.status
    this.retryAfter = opts.retryAfter
    this.rateLimitScope = opts.rateLimitScope
    this.rateLimitRemaining = opts.rateLimitRemaining
    this.rateLimitReset = opts.rateLimitReset
    this.detail = opts.detail
  }
}

export function describeRateLimitError(
  error: ApiError,
  countdown: number,
): { title: string; body: string; showCountdown: boolean } {
  const scope = error.rateLimitScope ?? 'burst'
  if (scope === 'daily_ip') {
    return {
      title: 'Alcanzaste tu límite diario',
      body: 'Llegaste al límite diario de consultas nuevas desde tu conexión. Las preguntas ya guardadas en caché siguen disponibles; tu cupo se renueva mañana (00:00 hora Colombia).',
      showCountdown: false,
    }
  }
  if (scope === 'daily_global' || scope === 'daily_bytes') {
    return {
      title: 'Se agotaron los cupos gratuitos de hoy',
      body: 'Se agotaron los cupos gratuitos de hoy, vuelve mañana (00:00 hora Colombia). Las preguntas frecuentes ya guardadas en caché siguen disponibles.',
      showCountdown: false,
    }
  }
  return {
    title: 'Vas muy rápido',
    body:
      countdown > 0
        ? `Alcanzaste el límite temporal de consultas por minuto. Podrás reintentar en ${countdown} s.`
        : 'Ya puedes volver a ejecutar tu consulta.',
    showCountdown: true,
  }
}

async function readDetail(res: Response): Promise<string | undefined> {
  try {
    const body = (await res.json()) as { detail?: unknown }
    const detail = body?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d)))
        .join(' · ')
    }
  } catch {
    /* non-JSON body */
  }
  return undefined
}

async function toApiError(res: Response): Promise<ApiError> {
  const detail = await readDetail(res)
  switch (res.status) {
    case 422:
      return new ApiError('validation', 'La pregunta no es válida.', { status: 422, detail })
    case 429: {
      const rawScope = res.headers?.get('X-RateLimit-Scope')?.trim()
      const rateLimitScope: RateLimitScope =
        rawScope && RATE_LIMIT_SCOPES.has(rawScope as RateLimitScope)
          ? (rawScope as RateLimitScope)
          : 'burst'
      const retryHeader = parseOptionalNumber(res.headers?.get('Retry-After') ?? null)
      const retryAfter =
        retryHeader !== undefined && retryHeader > 0
          ? retryHeader
          : rateLimitScope === 'burst'
            ? 30
            : undefined
      const rateLimitRemaining = parseOptionalNumber(res.headers?.get('X-RateLimit-Remaining') ?? null)
      const rateLimitReset = parseOptionalNumber(res.headers?.get('X-RateLimit-Reset') ?? null)
      const message =
        rateLimitScope === 'daily_ip'
          ? 'Alcanzaste tu límite diario de consultas.'
          : rateLimitScope === 'daily_global' || rateLimitScope === 'daily_bytes'
            ? 'Se agotaron los cupos gratuitos de hoy, vuelve mañana.'
            : 'Demasiadas consultas seguidas.'
      return new ApiError('rate_limit', message, {
        status: 429,
        retryAfter,
        rateLimitScope,
        rateLimitRemaining,
        rateLimitReset,
        detail,
      })
    }
    case 503:
      return new ApiError('unavailable', 'El motor de consultas no está listo.', { status: 503, detail })
    case 400:
      return new ApiError('bad_request', 'No pudimos procesar esa pregunta.', { status: 400, detail })
    default:
      if (res.status >= 500) {
        return new ApiError('server', 'El servidor tuvo un problema procesando la consulta.', {
          status: res.status,
          detail,
        })
      }
      return new ApiError('bad_request', `Respuesta inesperada (${res.status}).`, { status: res.status, detail })
  }
}

async function request<T>(path: string, init: RequestInit, timeoutMs: number, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(timeoutMs)
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout
  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, signal: combined })
  } catch (err) {
    if (signal?.aborted) throw err
    if (timeout.aborted) {
      throw new ApiError('timeout', 'La consulta tardó demasiado en responder.')
    }
    throw new ApiError('network', 'No hay conexión con la API de LupaCop.')
  }
  // Vite proxy returns 502/504 with an empty body when the backend is down.
  if ((res.status === 502 || res.status === 504) && API_BASE === '/api') {
    throw new ApiError('network', 'No hay conexión con la API de LupaCop.', { status: res.status })
  }
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as T
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>('/health', { method: 'GET' }, HEALTH_TIMEOUT_MS, signal)
}

/**
 * In-flight de-duplication: the same question asked twice concurrently
 * (e.g. React StrictMode double effects) shares one backend call, so we never
 * burn rate limit or BigQuery bytes twice.
 */
const inflight = new Map<string, Promise<AskResponse>>()

export function normalizeQuestion(q: string): string {
  return q.trim().replace(/\s+/g, ' ')
}

export function ask(
  question: string,
  opts: { bypassCache?: boolean } = {},
): Promise<AskResponse> {
  const q = normalizeQuestion(question)
  const bypass = Boolean(opts.bypassCache)
  const inflightKey = `${q}|${bypass ? '1' : '0'}`
  const existing = inflight.get(inflightKey)
  if (existing) return existing
  const body: { question: string; bypass_cache?: boolean } = { question: q }
  if (bypass) {
    body.bypass_cache = true
  }
  const p = request<AskResponse>(
    '/ask',
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Visitor-Id': getVisitorId(),
      },
      body: JSON.stringify(body),
    },
    ASK_TIMEOUT_MS,
  ).finally(() => inflight.delete(inflightKey))
  inflight.set(inflightKey, p)
  return p
}

export function validateQuestion(q: string): string | null {
  const len = normalizeQuestion(q).length
  if (len === 0) return null
  if (len < QUESTION_MIN) return `Escribe al menos ${QUESTION_MIN} caracteres.`
  if (len > QUESTION_MAX) return `Máximo ${QUESTION_MAX} caracteres (${len}).`
  return null
}

export const FEEDBACK_COMMENT_MAX = 500
const FEEDBACK_TIMEOUT_MS = 10_000

export type FeedbackVote = 'up' | 'down' | 'general'

export interface FeedbackPayload {
  query_id?: string | null
  vote: FeedbackVote
  comment?: string
}

export interface FeedbackResponse {
  status: 'recorded'
  feedback_id: string
  query_id?: string | null
  vote: FeedbackVote
}

export function sendFeedback(payload: FeedbackPayload): Promise<FeedbackResponse> {
  const trimmedComment = payload.comment?.trim()
  const body: { query_id?: string; vote: FeedbackVote; comment?: string } = {
    vote: payload.vote,
  }
  if (payload.query_id) {
    body.query_id = payload.query_id
  }
  if (trimmedComment) {
    body.comment = trimmedComment
  }

  return request<FeedbackResponse>(
    '/feedback',
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Visitor-Id': getVisitorId(),
      },
      body: JSON.stringify(body),
    },
    FEEDBACK_TIMEOUT_MS,
  )
}
