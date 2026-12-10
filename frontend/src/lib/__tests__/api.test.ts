import { afterEach, describe, expect, it, vi } from 'vitest'
import { QUESTION_MAX, ask, normalizeQuestion, validateQuestion } from '../api'

describe('api validation helpers', () => {
  afterEach(() => {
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
})
