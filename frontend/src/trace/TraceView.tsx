import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ChartGantt, Check, ChevronRight, CircleCheck, Cpu, FilePenLine, GitFork,
  History, ListTree, Network, RotateCcw, ScanSearch, ShieldCheck, Shrink,
  UserRoundCheck, Wrench, Zap,
} from 'lucide-react'
import type { Run, TraceEvent } from '../types'
import { kindNames, ms, snapshot, spanColor, statusNames, type Span } from './snapshot'
import { Inspector, UsagePanel } from './TraceInspector'
import './trace.css'

const scopes = [
  { id: 'tree', label: '调用树', Icon: ListTree },
  { id: 'tool', label: '工具', Icon: Wrench },
  { id: 'llm', label: '模型', Icon: Cpu },
] as const
type Scope = typeof scopes[number]['id']

function spanIcon(span: Span) {
  if (span.kind === 'tool') return Wrench
  if (span.kind === 'llm') return Cpu
  switch (span.agent) {
    case 'Planner': return GitFork
    case 'Researcher': return ScanSearch
    case 'Critic': return ShieldCheck
    case 'Writer': return FilePenLine
    case 'Human': return UserRoundCheck
    default: return Network
  }
}

function WaterfallRow({ span, axis, depth, owner, open, expandable, active, toggle, select }: {
  span: Span; axis: number; depth: number; open: boolean; expandable: boolean; active: boolean
  owner?: string
  toggle: () => void; select: () => void
}) {
  const Icon = spanIcon(span)
  const color = spanColor(span)
  const status = span.data.status ?? 'running'
  const title = [span.agent, kindNames[span.kind], owner, span.name, span.data.inputs?.query,
    statusNames[status], '起点 ' + ms(span.start), '耗时 ' + ms(span.duration)].filter(Boolean).join(' · ')
  return (
    <div className="tr-row" data-active={active} data-status={status}>
      {expandable && (
        <button className="tr-disclose" aria-label={(open ? '折叠' : '展开') + span.name}
          aria-expanded={open} onClick={toggle} style={{ left: 9 + depth * 12 }}>
          <ChevronRight size={14} />
        </button>
      )}
      <button className="tr-gridrow tr-pick" title={title} aria-label={title} aria-pressed={active}
        onClick={select}>
        <span className="tr-name" style={{ paddingLeft: depth < 0 ? 14 : 33 + depth * 12 }}>
          <Icon color={color} size={15} />
          {owner && <small>{owner}</small>}
          <span>{span.name}</span>
          {status === 'review' && <em>打回</em>}
          {status === 'degraded' && <em>降级</em>}
          {status === 'error' && <em>失败</em>}
        </span>
        <span className="tr-line">
          <span className="tr-bar" style={{
            left: span.start / axis * 100 + '%',
            width: span.duration / axis * 100 + '%',
            color,
          }} />
        </span>
        <span className="tr-time">{ms(span.duration)}</span>
      </button>
    </div>
  )
}

function logInfo({ kind, data }: TraceEvent) {
  switch (kind) {
    case 'compression': return {
      Icon: Shrink, label: '上下文压缩', color: 'var(--purple)',
      detail: '新增 ' + data.added + ' 段 · 压缩后 ' + data.after_tokens + ' / ' + data.budget + ' tokens',
    }
    case 'review': return {
      Icon: data.passed ? CircleCheck : ShieldCheck,
      label: data.passed ? '核查通过' : '核查反馈',
      color: data.passed ? 'var(--accent)' : 'var(--amber)',
      detail: data.feedback?.map(f => f.reason).join(' ') ||
        (data.calculation_verified ? '算式通过复核' : '已核查 ' + (data.accepted?.length ?? 0) + ' 条论点'),
    }
    case 'refine': return {
      Icon: RotateCcw, label: '第 ' + data.round + ' 轮补查', color: 'var(--blue)',
      detail: Array.isArray(data.queries) ? data.queries.join('、') : '重新检索',
    }
    case 'retry': return {
      Icon: RotateCcw, label: '工具重试', color: 'var(--amber)',
      detail: data.tool + ' · 第 ' + data.attempt + ' 次调用 · 退避 ' + data.delay_ms + ' ms',
    }
    case 'circuit': return {
      Icon: Zap, label: '熔断器', color: 'var(--amber)',
      detail: data.tool + ' · ' + data.state,
    }
    case 'stop_refining': return {
      Icon: Check, label: '结束补查', color: 'var(--muted)', detail: String(data.reason),
    }
    default: return { Icon: Zap, label: '执行失败', color: 'var(--danger)', detail: data.message }
  }
}

function EventLog({ logs }: { logs: TraceEvent[] }) {
  const [filter, setFilter] = useState('all')
  const items = logs.filter(e => filter === 'all' || (filter === 'compression'
    ? e.kind === 'compression' : ['review', 'refine', 'stop_refining'].includes(e.kind)))
  return (
    <section className="panel tr-log">
      <header className="tr-head">
        <h2><History size={17} />关键事件</h2>
        <select value={filter} onChange={e => setFilter(e.target.value)} aria-label="关键事件筛选">
          <option value="all">全部事件</option>
          <option value="review">核查与补查</option>
          <option value="compression">上下文压缩</option>
        </select>
      </header>
      <div className="tr-log-list">
        {items.map(event => {
          const { Icon, label, color, detail } = logInfo(event)
          return (
            <details key={event.seq} className="tr-event">
              <summary>
                <time>{ms(event.elapsed_ms)}</time>
                <b style={{ color }}><Icon size={14} />{label}</b>
                <span>{detail}</span>
                <ChevronRight size={14} />
              </summary>
              <pre>{JSON.stringify(event.data, null, 2)}</pre>
            </details>
          )
        })}
        {!items.length && <p className="tr-empty">当前没有对应事件</p>}
      </div>
    </section>
  )
}

export default function TraceView({ run, events, focus }: {
  run: Run; events: TraceEvent[]; focus: string
}) {
  const [scope, setScope] = useState<Scope>('tree')
  const [role, setRole] = useState(focus)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [choice, setChoice] = useState('')
  const inspector = useRef<HTMLDivElement>(null)
  const { rows, logs, axis, byId } = useMemo(
    () => snapshot(events, run.duration_ms), [events, run.duration_ms],
  )
  useEffect(() => {
    setRole(focus)
    setChoice('')
    setScope('tree')
    setExpanded(new Set())
  }, [focus, run.trace_id])

  const matching = rows.filter(row => !role || row.agent === role)
  const visible = matching.filter(row => {
    if (scope !== 'tree') return row.kind === scope
    const parent = row.parent ? byId.get(row.parent) : undefined
    return !parent || parent.kind === 'run' || expanded.has(parent.id)
  })
  const selected = visible.find(row => row.id === choice)
    ?? visible.find(row => row.data.status === 'running' && row.kind !== 'run')
    ?? visible.find(row => row.data.status === 'review')
    ?? visible.find(row => row.kind === 'tool' && row.data.inputs?.query)
    ?? visible.find(row => row.kind !== 'run') ?? visible[0]

  function toggle(id: string) {
    setExpanded(previous => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  function select(id: string) {
    setChoice(id)
    if (window.matchMedia('(max-width: 960px)').matches) {
      requestAnimationFrame(() => inspector.current?.scrollIntoView({ block: 'start' }))
    }
  }

  return (
    <div className="tr-layout">
      <section className="panel tr-waterfall">
        <header className="tr-head">
          <h2><ChartGantt size={18} />调用瀑布图<small>{scope === 'tree' ? matching.length : visible.length} spans</small></h2>
          <div className="tr-controls">
            <div className="tr-scopes" role="group" aria-label="调用类型">
              {scopes.map(({ id, label, Icon }) => (
                <button key={id} aria-pressed={scope === id} onClick={() => { setScope(id); setChoice('') }}>
                  <Icon size={13} />{label}
                </button>
              ))}
            </div>
            <select value={role} aria-label="智能体筛选"
              onChange={e => { setRole(e.target.value); setChoice('') }}>
              <option value="">全部角色</option>
              {['Planner', 'Researcher', 'Critic', 'Writer', 'Human'].map(agent =>
                (agent !== 'Human' || rows.some(r => r.agent === agent)) &&
                <option key={agent} value={agent}>{agent}</option>
              )}
            </select>
          </div>
        </header>
        <div className="tr-scroll" key={role + scope + run.trace_id}>
          <div className="tr-gridrow tr-ruler">
            <span>调用节点</span>
            <div className="tr-scale">
              {[0, 1, 2, 3, 4].map(i =>
                <span key={i} style={{ left: i * 25 + '%' }}>{i === 0 ? '0' : ms(axis * i / 4)}</span>
              )}
            </div>
            <span>耗时</span>
          </div>
          {visible.map(row => (
            <WaterfallRow key={row.id} span={row} axis={axis}
              depth={scope !== 'tree' ? -1 : role ? Math.max(0, row.depth - 1) : row.depth}
              owner={scope !== 'tree' && row.parent
                ? String(byId.get(row.parent)?.data.inputs?.id ?? '') : undefined}
              active={selected?.id === row.id} open={expanded.has(row.id)}
              expandable={scope === 'tree' && row.kind !== 'run'
                && row.children.some(c => !role || c.agent === role)}
              select={() => select(row.id)} toggle={() => toggle(row.id)} />
          ))}
          {!visible.length && <p className="tr-empty">当前筛选下暂无调用记录</p>}
        </div>
      </section>
      <aside className="tr-side">
        <UsagePanel run={run} />
        <div ref={inspector} className="tr-anchor">
          {selected && <Inspector key={selected.id} span={selected}
            parent={selected.parent ? byId.get(selected.parent) : undefined} />}
        </div>
      </aside>
      <EventLog key={run.trace_id} logs={logs} />
    </div>
  )
}
