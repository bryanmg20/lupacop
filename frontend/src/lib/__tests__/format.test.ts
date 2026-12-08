import { describe, expect, it } from 'vitest'
import {
  columnLabel,
  formatBytes,
  formatCOPCompact,
  formatCell,
  formatDate,
  formatMs,
  inferColumnKind,
} from '../format'

describe('format helpers', () => {
  it('formats Colombian COP compact units (long scale)', () => {
    expect(formatCOPCompact(1_500_000_000_000)).toContain('bill.')
    expect(formatCOPCompact(2_400_000_000)).toContain('mil M')
    expect(formatCOPCompact(45_000_000)).toContain('M')
    expect(formatCOPCompact(500)).toBe('$500')
  })

  it('formats ISO dates without timezone drift', () => {
    expect(formatDate('2026-03-15')).toBe('15 mar 2026')
    expect(formatDate('2026-03')).toBe('mar 2026')
    expect(formatDate('2026-03-15', { short: true })).toBe('mar 2026')
  })

  it('formats bytes and milliseconds cleanly', () => {
    expect(formatBytes(0)).toBe('0 B')
    expect(formatBytes(10 * 1024 * 1024)).toMatch(/10.*MiB/)
    expect(formatMs(450)).toBe('450 ms')
    expect(formatMs(4600)).toMatch(/4[,.]6 s/)
  })

  it('infers column kinds accurately from SECOP II rows', () => {
    const rows = [
      {
        department: 'ANTIOQUIA',
        total_contracts: 120,
        total_value_cop: 450_000_000,
        is_pyme: true,
        signing_date: '2026-02-01',
        process_url: 'https://community.secop.gov.co/Public/Tendering/OpportunityDetail/Index?noticeUID=1',
      },
    ]
    expect(inferColumnKind('department', rows)).toBe('text')
    expect(inferColumnKind('total_contracts', rows)).toBe('count')
    expect(inferColumnKind('total_value_cop', rows)).toBe('currency')
    expect(inferColumnKind('is_pyme', rows)).toBe('bool')
    expect(inferColumnKind('signing_date', rows)).toBe('date')
    expect(inferColumnKind('process_url', rows)).toBe('url')
  })

  it('formats boolean and empty cells in Spanish', () => {
    expect(formatCell(true, 'bool')).toBe('Sí')
    expect(formatCell(false, 'bool')).toBe('No')
    expect(formatCell(null, 'text')).toBe('—')
    expect(columnLabel('department')).toBe('Departamento')
  })
})
