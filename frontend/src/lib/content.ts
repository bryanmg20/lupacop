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
    hint: 'Contratos firmados con enlace oficial a SECOP II',
    question: 'Encuentra contratos de alimentación escolar PAE en SECOP II con sus enlaces.',
  },
  {
    category: 'contratos',
    label: 'Gobernación de Antioquia',
    hint: 'Contratos de mayor valor firmados y su enlace',
    question: 'Muéstrame los 5 contratos de mayor valor firmados por la Gobernación de Antioquia en 2026 con su enlace.',
  },
  {
    category: 'contratos',
    label: 'Vías en Antioquia',
    hint: 'Obras de mantenimiento vial y pavimentación',
    question: 'Busca contratos relacionados con mantenimiento vial o pavimentación en Antioquia.',
  },
  {
    category: 'cifras',
    label: 'Contratación directa regional',
    hint: 'Gasto por modalidad directa en una entidad',
    question: '¿Cuánto suma la contratación directa firmada por la Gobernación de Antioquia en 2026?',
  },
  {
    category: 'cifras',
    label: 'Top contratistas en Bogotá',
    hint: 'Concentración de adjudicaciones por proveedor',
    question: '¿Quiénes son los 10 contratistas con mayor valor contratado en Bogotá en 2026?',
  },
  {
    category: 'cifras',
    label: 'Evolución mensual 2026',
    hint: 'Picos mensuales de gasto y volumen',
    question: 'Muestra la evolución mensual del número de contratos y el valor contratado durante 2026.',
  },
  {
    category: 'cifras',
    label: 'Modalidades y departamentos',
    hint: 'Distribución por modalidad de contratación',
    question: '¿Cuál es la distribución de número de contratos y valor total por modalidad de contratación en 2026?',
  },
  {
    category: 'combinadas',
    label: 'PAE + conteo Valle',
    hint: 'Ejemplos verificables y conteo total en una consulta',
    question:
      'Busca ejemplos de contratos de alimentación escolar PAE en 2026 y también dime cuántos contratos en total hay en Valle del Cauca en 2026.',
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

/** Measured project facts from lupacop-data BigQuery warehouse and evals. */
export const PROJECT_FACTS = {
  contracts: 5_689_339,
  rawRows: 6_066_038,
  rawGiB: 11.15,
  goldGiB: 9.82,
  embeddingsGiB: 16.73,
  goldColumns: 66,
  dbtTests: 22,
  medianLatencyS: 11.2,
  bytesCapMiB: 500,
  sqlRowLimit: 100,
  embeddingDims: 384,
}
