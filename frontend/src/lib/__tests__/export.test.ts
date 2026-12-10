import { describe, expect, it } from 'vitest'
import {
  EXPORT_NEUTRAL_DISCLAIMER,
  EXPORT_SOURCE_ATTRIBUTION,
  buildExportAttribution,
  responseToMarkdown,
  rowsToCsv,
  slugify,
} from '../export'
import { buildShareUrl, parseInitialQueryRedirect } from '../routes'
import type { AskResponse } from '../types'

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

  it('builds neutral SECOP II export attribution and includes it in Markdown export', () => {
    const fixedDate = new Date('2026-12-10T15:00:00Z')
    const attr = buildExportAttribution(fixedDate)
    expect(attr.sourceLine).toContain(EXPORT_SOURCE_ATTRIBUTION)
    expect(attr.sourceLine).toContain('2026')
    expect(attr.disclaimerLine).toBe(EXPORT_NEUTRAL_DISCLAIMER)

    const sample: AskResponse = {
      question: 'Contratos PAE',
      answer: 'Se encontraron 10 contratos.',
      sources: [],
      table: [],
      metadata: {
        route: 'sql',
        sql_queries: [],
        bytes_billed: 0,
        tool_calls: [],
        latency_ms: 120,
      },
    }
    const md = responseToMarkdown(sample, 'https://lupacop.com/investigar?q=Contratos+PAE', fixedDate)
    expect(md).toContain(EXPORT_SOURCE_ATTRIBUTION)
    expect(md).toContain(EXPORT_NEUTRAL_DISCLAIMER)
    expect(md).toContain('Enlace: https://lupacop.com/investigar?q=Contratos+PAE')
  })
})

describe('permalink route helpers', () => {
  it('redirects root ?q= URLs to /investigar cleanly', () => {
    expect(parseInitialQueryRedirect('')).toBeNull()
    expect(parseInitialQueryRedirect('?q=   ')).toBeNull()
    expect(parseInitialQueryRedirect('?q=contratos+PAE')).toBe('/investigar?q=contratos+PAE')
    expect(parseInitialQueryRedirect('?q=PAE&fresh=1')).toBe('/investigar?q=PAE&fresh=1')
  })

  it('builds canonical share URLs', () => {
    expect(buildShareUrl('https://lupacop.com/', '  contratos PAE  ')).toBe(
      'https://lupacop.com/investigar?q=contratos+PAE',
    )
  })
})
