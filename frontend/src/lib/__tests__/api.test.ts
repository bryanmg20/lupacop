import { describe, expect, it } from 'vitest'
import { QUESTION_MAX, normalizeQuestion, validateQuestion } from '../api'

describe('api validation helpers', () => {
  it('normalizes whitespace around and inside questions', () => {
    expect(normalizeQuestion('  contratos   PAE \n 2026  ')).toBe('contratos PAE 2026')
  })

  it('validates question length boundaries (3..1000)', () => {
    expect(validateQuestion('')).toBeNull()
    expect(validateQuestion('ab')).toMatch(/al menos 3/)
    expect(validateQuestion('PAE')).toBeNull()
    expect(validateQuestion('a'.repeat(QUESTION_MAX + 1))).toMatch(/Máximo 1000/)
  })
})
