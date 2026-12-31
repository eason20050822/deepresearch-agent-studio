import type { Call } from '../experiments'

export const arms = ['A', 'B', 'C', 'D'] as const
export type Arm = typeof arms[number]
export const armNames = { A: '单轮闭卷', B: '原流程', C: '宿主直发', D: '直发 + 反证' }
export const families = { bibliography: '追溯书目', update: '年份更新', scope: '口径与分母', exception: '反例与拒答' }
export const labels = {
  VERIFIED: '已核验', CONTESTED: '有争议', SCOPE_LIMITED: '限定范围', INSUFFICIENT: '证据不足',
}
export const relations = {
  SUPPORTS: '支持', CONTRADICTS: '反驳', SCOPE_MISMATCH: '口径不符', OUTDATED: '早期记录',
}
export const directions = { opposite: '反向核实', latest: '年份核实', exception: '例外条件' }
export const reference = (id: string) => id.split(':')[0]
export type Label = keyof typeof labels
export type Relation = keyof typeof relations
export type Family = keyof typeof families
export type View = 'audit' | 'pairs' | 'calls'

export type Atom = {
  subject: string; period: string; metric: string; value: string; unit: string; scope: string
}
export interface Sentence {
  id: string; atom: Atom | null; before: string[]; label: Label; reason: string
  text: string; refs: string[]; number?: number; target?: string
}
export interface Edge {
  claim: string; evidence: string; relation: Relation; quote: string; reading: Atom; reason: string
}
export interface Proof {
  id: string; doc_id: string; source: string; title: string; text: string; url: string
  paragraph: number; published_at: string; initial: boolean; hunted: boolean
}
export interface Obligation {
  id: string; candidates: string[]; selected: string[]; source_groups: number; fragile: boolean
}
export interface Graph {
  draft: string
  drafts: {
    id: string; atom: Atom; quote: string; ref: string; writer_refs: string[]
    restored: boolean; label: Label; reason: string
  }[]
  sentences: Sentence[]
  edges: Edge[]
  draft_edges: Edge[]
  evidence: Proof[]
  cut: {
    size: number; selected: string[]; redundant: string[]; essential: string[]
    fragile: string[]; in_every_minimum: string[]; removed_citations: string[]
    obligations: Obligation[]
  }
  precision: {asserted: number; grounded: number; claim_grounding_precision: number | null}
  queries: {
    drafts: string[]; direction: keyof typeof directions; query: string
    hits: string[]; new: string[]; mode: string; top_k: number; ok: boolean; degraded: boolean
  }[]
}
export interface Card {
  id: string; title: string; source: string; published_at: string
  paragraphs: string[]; url: string
  citation: { locator: string; anchor: string; source_sha256: string; accessed: string }
  supplement?: {stage: 'post_hoc'; publication: string; locator: string; url: string; accessed: string; sha256: string}
}
export interface Score {
  passed: boolean; reason: string; hallucination: boolean; false_positive: boolean
  asserted: number; grounded: number; claim_grounding_precision: number | null
  counter_total: number; counter_seen: number; counter_caught: number
  counter_seen_before_hunt: number; counter_new_caught: number
  facts: {
    label: string; expressed: boolean; anywhere: boolean; seen: boolean
    seen_before_hunt: boolean; matching_chunks: string[]; cited: boolean; counter: boolean
  }[]
}
export type Review = {
  failed: boolean; outcome: string; report: string; refs: string[]; score: Score
  searches: {agent: string; round?: number; ok: boolean; hits: string[]; mode: string; query: string; top_k: number}[]
}
export const firstStage = (search: Review['searches'][number]) =>
  search.agent === 'Falsifier' ? 2 : search.round ? 1 : 0

export type Trial = Review & {
  error: string | null; requests: number; tokens: number; blocks: number; retries: number
  wall_ms: number; states: string[]; host_queries: string[]; reviews: unknown[]; refinements: string[][]
}
type Step = 'observations' | 'chosen' | 'history' | 'claims' | 'evidence' | 'order' | 'summary' | 'conclusion'
export type Visibility = {
  roles: Partial<Record<'Direct' | 'Researcher' | 'Critic' | 'Writer' | 'Planner', number[]>>
  refs: Record<string, Partial<Record<Step, number[]>>>
}
export interface BlindCase {
  visibility: Record<Arm, Visibility>
  id: string; family: Family; question: string; order: Arm[]
  arms: Record<Arm, Trial>; shadow: Review; repeat: Review; graph: Graph | null
  gold: {
    expected: 'answer' | 'refuse' | 'conflict'; rationale: string
    facts: {label: string; documents: string[]; counter: boolean; terms: string[]}[]
  }
  raw_sha256: string
}
export type Interval = {estimate: number | null; low: number | null; high: number | null; valid_draws: number}
export type Measurement = Interval & {total: number; count: number; wilson?: number[]}
export type Study = {
  metrics: Record<string, Measurement>
  totals: {
    requests: number; prompt_tokens: number; completion_tokens: number; tokens: number
    blocks: number; retries: number; hunter_queries: number; searches: number; median_ms: number
  }
}
export interface Contrast {
  paired: {wins: number; losses: number; ties: number; exact_p: number; holm_p?: number}
  metrics: Record<string, Interval>
}
export interface AuditResult { question: string; report: string; graph: Graph; outcome: string }
type Packet = { question: string; draft: string; sources: {source: string; text: string}[] }
export interface Tutorial {
  packet: Packet
  scenarios: (AuditResult & {id: string; title: string; omitted: number[]})[]
  exercise: AuditResult & {id: string; title: string; packet: Packet}
}
export interface BlindData {
  schema: number; tasks: number; requests: number; records_sha256: string
  started_at: string; finished_at: string; model: {sha256: string; alias: string}
  server: {device: string; version: string; stopped: boolean; shutdown: string}
  validated: {questions: number; documents: number; counter_opportunities: number; refusals: number}
  lineage: {freeze: string; seal: string; manifest: string; tag: string}
  summary: {
    arms: Record<Arm, Study>; contrasts: Record<string, Contrast>
    shadow: Pick<Study, 'metrics'>; repeat: Pick<Study, 'metrics'>
    bootstrap: {draws: number; seed: number}
    families: Record<Family, Record<Arm, Measurement>>
  }
  cards: Record<string, Card>; cases: BlindCase[]
  visibility_rates: Record<Arm, Record<Exclude<Step, 'summary' | 'conclusion'> | 'cited' | 'prose', Measurement>>
}
export interface Logs { records_sha256: string; calls: Record<string, Record<Arm, Call[]>> }

export const labLink = (id: string, view: View = 'audit', claim = '', proof = '') => {
  const params = new URLSearchParams({lab: 'blind'})
  if (id) params.set('case', id)
  if (view !== 'audit') params.set('view', view)
  if (claim && view === 'audit') params.set('claim', claim)
  if (claim && proof && view === 'audit') params.set('proof', reference(proof))
  return '#/eval?' + params.toString()
}
export const lessonLink = (example: string, claim = '') =>
  labLink('demo', 'audit', claim) + (example && example !== 'all' ? '&example=' + encodeURIComponent(example) : '')

export type Origin = {claim: string; proof: string}
export function originFor(row: BlindCase, params: URLSearchParams): Origin | undefined {
  const claim = params.get('claim')
  const proof = params.get('proof')
  // 只允许来自这道题真实连边的编号，禁止把其他题或任意文本带入回包。
  const edge = row.graph?.edges.find(e => e.claim === claim && reference(e.evidence) === proof)
  if (edge) return {claim: edge.claim, proof: edge.evidence}
}

export const callLink = (id: string, arm: Arm, number: number, origin?: Origin) =>
  labLink(id, 'calls') + '&arm=' + arm + '&call=' + number +
    (origin ? '&claim=' + origin.claim + '&proof=' + reference(origin.proof) : '')

export function pairLink(id: string, metric: string, filter: string) {
  return labLink(id, 'pairs') + (metric === 'accuracy' ? '' : '&metric=' + encodeURIComponent(metric)) +
    (filter ? '&filter=' + encodeURIComponent(filter) : '')
}

export const ratio = (hits: number, total: number) => total ? hits + '/' + total : '不适用'
export const codeURL = 'https://github.com/eason20050822/deepresearch-agent-studio'
export const titleFor = (id: string) => id.replace(/^card/, 'C').replace(/^source/, 'E')
export const quantity = (a: Atom) => (a.value + (a.unit === '%' ? '' : ' ') + a.unit).trim()
