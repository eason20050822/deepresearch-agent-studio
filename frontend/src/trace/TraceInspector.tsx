import { useState } from 'react'
import { Activity, Check, ChevronRight, Copy, MessageSquareText, SquareTerminal } from 'lucide-react'
import type { Hit, Review, Run, TraceEvent } from '../types'
import { count, kindNames, ms, spanColor, statusNames, type Span } from './snapshot'

export function UsagePanel({ run }: { run: Run }) {
  const usage = run.usage
  const ratio = usage.context_tokens / Math.max(1, usage.context_budget)
  return (
    <section className="panel tr-budget">
      <div className="tr-between">
        <h2><Activity size={16} />Token 用量</h2>
        <strong>{count(usage.prompt_tokens + usage.completion_tokens)}</strong>
      </div>
      <p className="tr-meter-label">
        <span>输入 <b>{count(usage.prompt_tokens)}</b></span>
        <span>输出 <b>{count(usage.completion_tokens)}</b></span>
        <span title={run.mode === 'offline' ? '离线模式无费用' : '预估费用，未配置单价时为 0'}>
          {run.mode === 'offline' ? '离线估算' : '$' + usage.cost_usd.toFixed(6)}
        </span>
      </p>
      <div className="tr-between tr-quota">
        <span>观察窗口 · 压缩 {usage.compressions} 次</span>
        <span>{count(usage.context_tokens)} / {count(usage.context_budget)}</span>
      </div>
      <div role="progressbar" className="tr-meter" aria-label="观察窗口占用" aria-valuemin={0}
        aria-valuemax={usage.context_budget} aria-valuenow={usage.context_tokens}>
        <div style={{ width: Math.min(100, ratio * 100) + '%', background: ratio > .9 ? 'var(--amber)' : 'var(--accent)' }} />
      </div>
    </section>
  )
}

function JsonSection({ name, value }: { name: string; value: unknown }) {
  const json = JSON.stringify(value, null, 2)
  const [copyLabel, setCopyLabel] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(json)
      setCopyLabel('已复制')
    } catch {
      setCopyLabel('请手动复制')
    }
  }
  return (
    <div className="tr-json">
      <details open={json.length <= 460}>
        <summary><ChevronRight size={14} />{name}</summary>
        <pre>{json}</pre>
      </details>
      <button className="tr-copy" onClick={copy} title={'复制' + name} aria-label={'复制' + name}
        onBlur={() => setCopyLabel('')}>
        {copyLabel === '已复制' ? <Check size={13} /> : <Copy size={13} />}{copyLabel}
      </button>
    </div>
  )
}

function actionText({ data, kind }: TraceEvent) {
  switch (kind) {
    case 'thought': return data.summary
    case 'observation': return '命中 ' + (Array.isArray(data.chunk_ids) ? data.chunk_ids.length : 0)
      + ' 个片段，本分支新增 ' + data.new_count + ' 段'
    case 'retry': return '第 ' + data.attempt + ' 次调用，退避 ' + data.delay_ms + ' ms'
    case 'circuit': return '熔断器 ' + data.state
    case 'calculation': return data.expression + ' = ' + data.result
    default: return String(data.error ?? '工具调用失败')
  }
}

function OutputPreview({ span }: { span: Span }) {
  const value = span.data.output
  if (!value || typeof value !== 'object') return null
  if (span.kind === 'agent' && span.agent === 'Critic'
    && 'accepted' in value && Array.isArray(value.accepted)
    && 'feedback' in value && Array.isArray(value.feedback)) {
    const review = value as Review
    return (
      <div className="tr-preview">
        <b>已核查 {review.accepted.length} 条论点</b>
        {review.feedback.map((f, i) => <p key={i} className="tr-review">{f.reason}</p>)}
      </div>
    )
  }
  if (span.kind === 'tool' && 'hits' in value && Array.isArray(value.hits)) {
    const { hits, via } = value as { hits: Hit[]; via: string }
    return (
      <div className="tr-preview">
        <b>返回 {hits.length} 个片段 · {via === 'local_fallback' ? '本地回退' : via}</b>
        {hits.map(hit => (
          <details key={hit.chunk_id} className="tr-hit">
            <summary><ChevronRight size={13} />{hit.title}</summary>
            <div>{hit.text}</div>
            <p>{hit.chunk_id} · {hit.source}</p>
          </details>
        ))}
      </div>
    )
  }
  return null
}

export function Inspector({ span, parent }: { span: Span; parent?: Span }) {
  const { data } = span
  const status = data.status ?? 'running'
  return (
    <section className="panel tr-inspect" aria-label="调用详情">
      <header className="tr-head">
        <h2><SquareTerminal size={16} />调用详情</h2>
        <span data-status={status} className="tr-status">
          <i className="dot" />{statusNames[status] ?? status}
        </span>
      </header>
      <div className="tr-detail">
        <p className="tr-path"><span style={{ color: spanColor(span) }}>{span.agent}</span>
          {' / '}{kindNames[span.kind] ?? span.kind}
          {parent && <> · 上级 {parent.name}</>}
        </p>
        <h3>{span.name}</h3>
        <div className="tr-stats">
          <span>起点<b>{ms(span.start)}</b></span>
          <span>耗时<b>{ms(span.duration)}</b></span>
          <span title="含子调用">Token<b>{count(span.tokens)}</b></span>
          <span title="含子调用">重试<b>{span.retries}</b></span>
        </div>
        {(data.error || typeof data.error_type === 'string') && <p className="tr-failure">{String(data.error ?? data.error_type)}</p>}
        {span.actions.length > 0 && (
          <div className="tr-actions">
            <b><MessageSquareText size={13} />动作与观察</b>
            {span.actions.map(event => <p key={event.seq}>
              <time>{ms(event.elapsed_ms)}</time>{actionText(event)}
            </p>)}
          </div>
        )}
        <OutputPreview span={span} />
        <JsonSection name="输入参数" value={data.inputs ?? {}} />
        {data.output !== undefined && <JsonSection name="输出结果" value={data.output} />}
        <p className="tr-id" title={span.id}>Span ID · {span.id}</p>
      </div>
    </section>
  )
}
