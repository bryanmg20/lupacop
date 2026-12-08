import type { Route } from './types'

export type ExampleCategory = 'contratos' | 'cifras' | 'combinadas'

export interface ExamplePrompt {
  question: string
  category: ExampleCategory
  label: string
  hint: string
}

/** Curated from the Phase 4 live benchmark (scripts/eval_mvp.py). */
export const EXAMPLES: ExamplePrompt[] = [
  {
    category: 'contratos',
    label: 'Alimentación escolar PAE',
    hint: 'Contratos con enlace oficial',
    question: 'Encuentra contratos de alimentación escolar PAE en SECOP II con sus enlaces.',
  },
  {
    category: 'contratos',
    label: 'Vías en Antioquia',
    hint: 'Mantenimiento vial y pavimentación',
    question: 'Busca contratos relacionados con mantenimiento vial o pavimentación en Antioquia.',
  },
  {
    category: 'cifras',
    label: 'Top 5 departamentos',
    hint: 'Ranking por valor contratado',
    question: '¿Cuáles son los 5 departamentos con mayor valor total contratado en 2026?',
  },
  {
    category: 'cifras',
    label: 'Evolución mensual 2026',
    hint: 'Tendencia mes a mes',
    question: 'Muestra la evolución mensual del número de contratos y el valor contratado durante 2026.',
  },
  {
    category: 'cifras',
    label: 'PYME vs no-PYME',
    hint: 'Comparación de montos',
    question: 'Compara cuántos contratos y cuánto monto en COP han ganado proveedores PYME vs no-PYME en 2026.',
  },
  {
    category: 'cifras',
    label: 'Modalidades de contratación',
    hint: 'Distribución por modalidad',
    question: '¿Cuál es la distribución de número de contratos y valor total por modalidad de contratación en 2026?',
  },
  {
    category: 'combinadas',
    label: 'PAE + conteo Valle',
    hint: 'Ejemplos y cifras en una consulta',
    question:
      'Busca ejemplos de contratos de alimentación escolar PAE en 2026 y también dime cuántos contratos en total hay en Valle del Cauca en 2026.',
  },
  {
    category: 'contratos',
    label: 'Gobernación de Antioquia',
    hint: 'Contratos de mayor valor',
    question: 'Muéstrame los 5 contratos de mayor valor firmados por la Gobernación de Antioquia en 2026 con su enlace.',
  },
]

export const EXAMPLE_GROUPS: { id: ExampleCategory; label: string }[] = [
  { id: 'contratos', label: 'Buscar contratos' },
  { id: 'cifras', label: 'Cifras y rankings' },
  { id: 'combinadas', label: 'Las dos cosas' },
]

export const ROUTE_META: Record<Route, { label: string; short: string; description: string; color: string }> = {
  semantic: {
    label: 'Búsqueda semántica',
    short: 'Semántica',
    description: 'Embeddings multilingual-e5 + BigQuery VECTOR_SEARCH sobre el objeto de los contratos.',
    color: 'var(--color-route-semantic)',
  },
  sql: {
    label: 'Text-to-SQL seguro',
    short: 'SQL',
    description: 'Gemini genera SQL validado por sqlglot y ejecutado sobre gold.contracts con tope de costo.',
    color: 'var(--color-route-sql)',
  },
  hybrid: {
    label: 'Híbrida',
    short: 'Híbrida',
    description: 'Combina búsqueda semántica y agregaciones SQL exactas en la misma respuesta.',
    color: 'var(--color-route-hybrid)',
  },
  general: {
    label: 'Conocimiento general',
    short: 'General',
    description: 'Respuesta conversacional sin consultar BigQuery.',
    color: 'var(--color-route-general)',
  },
}

/** Measured project facts (README / docs/eval_mvp.md). */
export const PROJECT_FACTS = {
  contracts: 275_100,
  rawRows: 276_100,
  goldMiB: 486.7,
  goldColumns: 66,
  dbtTests: 27,
  medianLatencyS: 11.2,
  bytesCapMiB: 500,
  sqlRowLimit: 100,
  embeddingDims: 384,
}
