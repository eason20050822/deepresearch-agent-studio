interface Pair {
  wins: number
  losses: number
  ties: number
  percentage_points: number
}

interface Evidence {
  report: string
  tokens: number
  outcome: 'answered' | 'failed' | 'partial' | 'conflict' | 'abstained'
  refinements: string[][]
  reviews: { passed: boolean; feedback: { issue: string; reason: string; query: string }[] }[]
  searches: { round: number; mode: string; query: string; hits: string[] }[]
}

export const hopArms = ['react', 'no_refine', 'full', 'repeat'] as const
export type HopArm = typeof hopArms[number]
export interface HopData {
  corpus_size: number
  timing_repeats: number
  recorded_at: string
  summary: {
    groups: Record<HopArm, {
      name: string; passed: number; total: number; tokens: number; latency_ms: number; searches: number
    }>
    delta: Pair & { tokens: number; latency_ms: number }
  }
  cases: {
    id: string
    question: string
    anchor: string
    sources: { source: string; text: string; url: string }[]
    routes: Record<string, { candidates: number; source_rank: number; target_rank: number | null; followup_rank: number }>
    arms: Record<HopArm, Evidence & { passed: boolean; reason: string; fact_hits: number; timings_ms: number[] }>
  }[]
}

export type Arm = 'direct' | 'harness' | 'pinned'
type Records<T> = {direct: T; harness: T; pinned?: T}
interface Usage {
  requests: number
  tokens: number
  wall_ms: number
  fences: number
  retries: number
  format_retries: number
  blocks: number
  block_types: Record<string, number>
  chain_supported: boolean | number | null
}

export interface Call {
  role: string
  attempt: number
  request: { messages: { role: string; content: string }[] }
  response: {
    id: string
    usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
    choices: { message: { content: string } }[]
  }
  wall_ms: number
  blocks: { code: string; detail: string }[]
  repairs: string[]
  accepted?: unknown
}

export interface RunRecord extends Usage, Evidence {
  host_queries?: string[]
  score: { passed: boolean; category: string; reason: string; fact_hits: number; fact_total: number; citations_valid: number; citations_total: number }
  calls: Call[]
  states: string[]
  error: string | null
}

export interface RealData {
  schema_version: 1 | 2
  started_at: string
  model: { alias: string; sha256: string }
  server: { device: string; version: string }
  summary: Pair & Records<Usage & {
    passed: number; total: number; strata: Record<string, number>; mean_ms: number; mean_tokens: number; refinements: number
  }>
  cases: ({ id: string; question: string } & Records<RunRecord>)[]
}

export const num = (value: number) => value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
export const signed = (value: number) => (value > 0 ? '+' : '') + num(value)
export const seconds = (ms: number) => (ms / 1000).toFixed(2) + ' s'
