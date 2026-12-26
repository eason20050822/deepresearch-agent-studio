import type { EventData, TraceEvent } from '../types'

export const roleColors: Record<string, string> = {
  Planner: 'var(--purple)', Researcher: 'var(--blue)', Critic: 'var(--amber)',
  Writer: 'var(--accent)', Human: '#fa9bbc', Runtime: '#9aadc7',
}

export const statusNames: Record<string, string> = {
  running: '运行中', ok: '完成', error: '失败', cancelled: '已取消',
  review: '待复核', degraded: '已降级',
}

export const kindNames: Record<string, string> = {
  run: '任务', agent: '智能体', tool: '工具调用', llm: '模型调用', approval: '人工审批',
}

export interface Span {
  id: string
  parent: string | null
  name: string
  agent: string
  kind: string
  data: EventData
  children: Span[]
  actions: TraceEvent[]
  start: number
  duration: number
  tokens: number
  retries: number
  depth: number
}

/** start 和 end 都含输入元数据。用 span_id 合并，避免把交错回包当作串行调用。 */
export function snapshot(events: TraceEvent[], duration: number) {
  const byId = new Map<string, Span>()
  const logs: TraceEvent[] = []
  const last = events[events.length - 1]
  let axis = Math.max(duration, last?.elapsed_ms ?? 0, 0.001)
  for (const event of events) {
    const { data, kind } = event
    const id = data.span_id
    if (['compression', 'review', 'refine', 'retry', 'circuit', 'error', 'stop_refining'].includes(kind)) {
      logs.push(event)
    }
    if (!id) continue
    if (kind === 'span_start' || kind === 'span_end') {
      const start = data.started_ms ?? event.elapsed_ms
      const span: Span = {
        id, data, start, parent: data.parent_id ?? null, agent: data.agent ?? 'Runtime',
        name: data.name ?? '调用', kind: data.kind ?? 'agent', children: [], depth: 0,
        duration: data.duration_ms ?? Math.max(0, axis - start),
        tokens: (data.prompt_tokens ?? 0) + (data.completion_tokens ?? 0),
        retries: data.retries ?? 0, actions: byId.get(id)?.actions ?? [],
      }
      axis = Math.max(axis, start + span.duration)
      byId.set(id, span)
    } else if (['thought', 'observation', 'retry', 'circuit', 'tool_error', 'calculation'].includes(kind)) {
      byId.get(id)?.actions.push(event)
    }
  }
  // 先合并，再挂子树。并行分支按各自的起始时间排列，始终使用同一全局时间轴。
  const roots: Span[] = []
  for (const span of byId.values()) {
    const parent = span.parent && byId.get(span.parent)
    if (parent) parent.children.push(span)
    else roots.push(span)
  }
  const rows: Span[] = []
  function walk(span: Span, depth: number) {
    rows.push(span)
    span.depth = depth
    for (const child of span.children) {
      walk(child, depth + 1)
      span.tokens += child.tokens
      span.retries += child.retries
    }
  }
  for (const root of roots) walk(root, 0)
  return { rows, byId, logs, axis }
}

export function ms(value: number) {
  if (value >= 1000) return (value / 1000).toFixed(2) + ' s'
  return Number(value.toFixed(value < 1 ? 3 : 2)) + ' ms'
}

export function count(value: number) {
  return value.toLocaleString('en-US')
}

export function spanColor(span: Span) {
  if (span.data.status === 'error') return 'var(--danger)'
  if (span.kind === 'tool') return 'var(--accent)'
  if (span.kind === 'llm') return 'var(--purple)'
  return roleColors[span.agent] ?? 'var(--muted)'
}
