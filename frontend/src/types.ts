/** 与 backend/models.py 和已录制的 JSON 共用同一套字段名。 */
export type Topic = 'agents' | 'rag' | 'chips' | 'ev' | 'quantum'
export type SearchMode = 'bm25' | 'vector' | 'rrf' | 'hybrid'
export type State = 'IDLE' | 'PLANNING' | 'RESEARCHING' | 'CRITIC_REVIEW' | 'REFINING' | 'SYNTHESIZING' | 'COMPLETED' | 'FAILED'
export type Mode = 'replay' | 'offline' | 'real'
export type Outcome = 'answered' | 'partial' | 'conflict' | 'abstained' | 'failed'

export interface Measurement {
  subject?: string
  metric: string
  scope: string
  value: number
  unit: string
  paragraph: number
}
interface Source {
  topic: string
  title: string
  source: string
  published_at: string
  url: string
  authority: number
  synthetic: boolean
  measurements: Measurement[]
}
export interface Document extends Source {
  id: string
  keywords: string[]
  paragraphs: string[]
}
export interface Hit extends Source {
  chunk_id: string
  doc_id: string
  text: string
  paragraph: number
  bm25: number
  vector: number
  rrf: number
  score: number
  ranks: Record<string, number>
  matched_terms: string[]
}
export interface Citation extends Hit { number: number }
export interface Corpus {
  documents: Document[]
  chunks: number
  stop_words: string[]
  concepts: string[][]
}
export interface Tool {
  name: string
  description: string
  inputSchema: Record<string, unknown>
}
export interface Example { id: Topic; title: string; question: string }
export interface Manifest { examples: Example[]; documents: number; chunks: number }
export interface Subtask { id: string; question: string; priority: number; depends_on: string[] }
export interface Plan { tasks: Subtask[] }
export interface Claim { text: string; chunk_id: string; task_id: string }
export interface Feedback {
  issue: 'gap' | 'unsupported' | 'conflict' | 'tool_failure'
  reason: string
  query: string
  task_id: string
  chunk_ids: string[]
}
export interface Review { accepted: Claim[]; feedback: Feedback[]; calculation_verified?: boolean }
export interface Usage {
  prompt_tokens: number
  completion_tokens: number
  cost_usd: number
  context_tokens: number
  context_budget: number
  compressions: number
}
export interface Run {
  trace_id: string
  question: string
  mode: 'offline' | 'real'
  state: State
  created_at: string
  updated_at: string
  hitl: boolean
  awaiting_approval: boolean
  plan: Plan | null
  reflections: number
  review: Review | null
  report: string
  citations: Citation[]
  usage: Usage
  outcome: Outcome | null
  error: string | null
  duration_ms: number
}
export type RunSummary = Pick<Run, 'trace_id' | 'question' | 'mode' | 'created_at' | 'state' | 'outcome' | 'awaiting_approval'>
export interface EventData extends Partial<Usage> {
  [key: string]: unknown
  state?: State
  plan?: Plan
  awaiting_approval?: boolean
  citations?: Citation[]
  usage?: Usage
  feedback?: Feedback[]
  accepted?: Claim[]
  passed?: boolean
  calculation_verified?: boolean
  error?: string | null
  message?: string
  outcome?: Outcome | null
  after_tokens?: number
  count?: number
  text?: string
  agent?: string
  status?: string
  summary?: string
  kind?: string
  span_id?: string
  parent_id?: string | null
  name?: string
  duration_ms?: number
  started_ms?: number
  retries?: number
  inputs?: Record<string, unknown>
  output?: unknown
  reflections?: number
}
export interface TraceEvent {
  trace_id: string
  seq: number
  at: string
  elapsed_ms: number
  kind: string
  data: EventData
}
export interface Recording { run: Run; events: TraceEvent[] }
export interface ModelSettings { base_url: string; model: string; api_key: string; web: boolean }
export interface MetricSummary {
  completion: number
  recall: number
  citation: number | null
  guard: number
  recovery: number | null
  latency_ms: number
  tokens: number
  passed: number
  total: number
  fact_hits: number
  fact_total: number
  citations_valid: number
  citations_total: number
  guard_hits: number
  guard_total: number
  recovery_hits: number
  recovery_total: number
}
export interface CaseResult {
  id: string
  tier: 'basic' | 'multi' | 'adversarial'
  topic: Topic
  question: string
  expected: 'answer' | 'abstain' | 'conflict'
  failures: number
  facts: { label: string; doc_id: string; paragraph: number; terms: string[] }[]
  passed: boolean
  fact_hits: number
  fact_total: number
  missed: string[]
  citations_valid: number
  citations_total: number
  citation_precision: number | null
  guarded: boolean | null
  recovered: boolean | null
  reason: string
  category: string
  fix: string
  outcome: Outcome
  latency_ms: number
  tokens: number
  report: string
  sources: string[]
  reflections: number
  tool_calls: number
  retries: number
  degraded: number
}
export interface Architecture {
  id: 'direct' | 'react' | 'multi'
  name: string
  summary: MetricSummary
  cases: CaseResult[]
}
export interface PairedScore { passed: number; tokens: number; tools: number }
export interface EvidenceOrder {
  targets: number
  first_two: number
  found: number
  cited: number
  misses: { id: string; target: string; position: number | null }[]
}
export interface Benchmark {
  generated_at: string
  dataset_sha256: string
  corpus_sha256: string
  environment: string
  architectures: Architecture[]
  evidence: Record<'react' | 'multi', EvidenceOrder>
  retrieval: {
    questions: number
    targets: number
    ranking: {
      mode: SearchMode
      hits: Record<1 | 3 | 5, number>
      misses: { id: string; missing: string[]; returned: string[] }[]
    }[]
  }
  refinement: {
    total: number
    default: PairedScore
    disabled: PairedScore
    gained: string[]
    lost: string[]
  }
}
