/**
 * TypeScript mirrors of the FastAPI contract (api/schemas.py + src/router/schemas.py).
 */

export type Route = 'semantic' | 'sql' | 'hybrid' | 'general'
export type ChartType = 'bar' | 'line' | 'table'

export interface SourceReference {
  record_id: string
  process_url?: string | null
  entity_name?: string | null
  provider_name?: string | null
  department?: string | null
  signing_date?: string | null
  contract_value?: number | null
  contract_object?: string | null
}

export interface ChartSeries {
  key: string
  label: string
}

export interface ChartSpec {
  type: ChartType
  title: string
  x_axis?: string | null
  y_axis?: string | null
  series: ChartSeries[]
}

export interface ExecutionMetadata {
  route: Route
  sql_queries: string[]
  bytes_billed: number
  tool_calls: string[]
  latency_ms: number
  cached?: boolean
  cached_at?: string | null
  query_id?: string | null
}

export type TableRow = Record<string, unknown>

export interface AskResponse {
  question: string
  answer: string
  sources: SourceReference[]
  table: TableRow[]
  chart?: ChartSpec | null
  metadata: ExecutionMetadata
}

export interface HealthResponse {
  status: 'ok' | 'degraded'
  model_loaded: boolean
  embedding_model: string
  router_ready: boolean
  contracts_count?: number | null
  detail?: string | null
}
