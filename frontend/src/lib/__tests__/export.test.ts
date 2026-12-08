import { describe, expect, it } from 'vitest'
import { rowsToCsv, slugify } from '../export'

describe('export helpers', () => {
  it('generates UTF-8 BOM CSV and escapes commas and quotes', () => {
    const csv = rowsToCsv(
      [
        { entity: 'Alcaldía, "Centro"', value: 1200000 },
        { entity: 'Gobernación', value: null },
      ],
      ['entity', 'value'],
    )
    expect(csv.startsWith('\uFEFF')).toBe(true)
    const lines = csv.slice(1).split('\r\n')
    expect(lines[0]).toBe('entity,value')
    expect(lines[1]).toBe('"Alcaldía, ""Centro""",1200000')
    expect(lines[2]).toBe('Gobernación,')
  })

  it('slugifies Spanish questions cleanly for filenames', () => {
    expect(slugify('¿Cuáles son los 5 departamentos en 2026?')).toBe('cuales-son-los-5-departamentos-en-2026')
    expect(slugify('   ')).toBe('lupacop')
  })
})
