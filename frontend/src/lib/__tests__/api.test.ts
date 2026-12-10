import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  QUESTION_MAX,
  ask,
  describeRateLimitError,
  normalizeQuestion,
  sendFeedback,
  validateQuestion,
} from '../api'
import { VISITOR_STORAGE_KEY, getVisitorId, resetVisitorIdCacheForTest } from '../visitor'

describe('api validation helpers', () => {
  afterEach(() => {
    resetVisitorIdCacheForTest()
    vi.unstubAllGlobals()
  })

  it('normalizes whitespace around and inside questions', () => {
    expect(normalizeQuestion('  contratos   PAE \n 2026  ')).toBe('contratos PAE 2026')
  })

  it('validates question length boundaries (3..1000)', () => {
    expect(validateQuestion('')).toBeNull()
    expect(validateQuestion('ab')).toMatch(/al menos 3/)
    expect(validateQuestion('PAE')).toBeNull()
    expect(validateQuestion('a'.repeat(QUESTION_MAX + 1))).toMatch(/Máximo 1000/)
  })

  it('omits bypass_cache by default and includes it when requested', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        question: 'contratos PAE',
        answer: 'ok',
        sources: [],
        follow_ups: [],
        metadata: {
          route: 'sql',
          sql_queries: [],
          bytes_billed: 0,
          tool_calls: [],
          latency_ms: 5,
          cached: false,
          cached_at: null,
        },
      }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await ask('  contratos   PAE  ')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(JSON.parse(fetchMock.mock.calls[0][1].body as string)).toEqual({
      question: 'contratos PAE',
    })

    await ask('contratos PAE', { bypassCache: true })
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(JSON.parse(fetchMock.mock.calls[1][1].body as string)).toEqual({
      question: 'contratos PAE',
      bypass_cache: true,
    })
  })

  it('parses 429 quota headers and selects Spanish copy per limit scope', async () => {
    const scopes = ['burst', 'daily_ip', 'daily_global', 'daily_bytes'] as const
    for (const scope of scopes) {
      const fetchMock = vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: `Blocked by ${scope}` }), {
          status: 429,
          headers: {
            'Content-Type': 'application/json',
            'Retry-After': '42',
            'X-RateLimit-Scope': scope,
            'X-RateLimit-Remaining': '0',
            'X-RateLimit-Reset': '1765429200',
          },
        }),
      )
      vi.stubGlobal('fetch', fetchMock)

      let caught: unknown
      try {
        await ask(`pregunta ${scope}`)
      } catch (err) {
        caught = err
      }

      expect(caught).toBeInstanceOf(ApiError)
      const apiErr = caught as ApiError
      expect(apiErr.kind).toBe('rate_limit')
      expect(apiErr.rateLimitScope).toBe(scope)
      expect(apiErr.retryAfter).toBe(42)
      expect(apiErr.rateLimitRemaining).toBe(0)
      expect(apiErr.rateLimitReset).toBe(1765429200)

      const copy = describeRateLimitError(apiErr, 42)
      if (scope === 'burst') {
        expect(copy.showCountdown).toBe(true)
        expect(copy.title).toBe('Vas muy rápido')
      } else if (scope === 'daily_ip') {
        expect(copy.showCountdown).toBe(false)
        expect(copy.title).toBe('Alcanzaste tu límite diario')
      } else {
        expect(copy.showCountdown).toBe(false)
        expect(copy.body).toContain('Se agotaron los cupos gratuitos de hoy, vuelve mañana')
      }
    }
  })

  it('persists an anonymous visitor id in localStorage and sends X-Visitor-Id on ask()', async () => {
    const store = new Map<string, string>()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, val: string) => {
        store.set(key, val)
      },
      removeItem: (key: string) => {
        store.delete(key)
      },
    })

    const firstId = getVisitorId()
    expect(firstId).toMatch(/^[0-9a-f-]{36}$/i)
    expect(store.get(VISITOR_STORAGE_KEY)).toBe(firstId)

    resetVisitorIdCacheForTest()
    expect(getVisitorId()).toBe(firstId)

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          question: 'contratos salud',
          answer: 'ok',
          sources: [],
          table: [],
          metadata: {
            route: 'sql',
            sql_queries: [],
            bytes_billed: 0,
            tool_calls: [],
            latency_ms: 5,
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    await ask('contratos salud')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const headers = fetchMock.mock.calls[0][1].headers as Record<string, string>
    expect(headers['X-Visitor-Id']).toBe(firstId)
  })

  it('sendFeedback sends per-answer votes and general feedback with trimmed comments', async () => {
    const fetchMock = vi.fn().mockImplementation(async () =>
      new Response(
        JSON.stringify({
          status: 'recorded',
          feedback_id: 'fb-1',
          query_id: 'q-1',
          vote: 'down',
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    await sendFeedback({ query_id: 'q-1', vote: 'down', comment: '  faltaron datos de 2026  ' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/feedback')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body as string)).toEqual({
      query_id: 'q-1',
      vote: 'down',
      comment: 'faltaron datos de 2026',
    })

    await sendFeedback({ vote: 'general', comment: '  Excelente buscador   ' })
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(JSON.parse(fetchMock.mock.calls[1][1].body as string)).toEqual({
      vote: 'general',
      comment: 'Excelente buscador',
    })
  })
})
