import {
  ArrowRight, Check, CircleAlert, Clock3, FilePenLine, GitFork, Layers,
  Pause, Play, RotateCcw, ScanSearch, ShieldCheck, SkipForward, Workflow, Wrench,
} from 'lucide-react'
import type { CSSProperties } from 'react'
import type { Research } from '../lib/useResearch'
import type { State, TraceEvent } from '../types'
import './graph.css'

const roles = [
  { name: 'Planner', title: '任务规划', icon: GitFork, x: 10, color: '#b19afe' },
  { name: 'Researcher', title: '并行检索', icon: ScanSearch, x: 35, color: '#71b5ff' },
  { name: 'Critic', title: '证据核查', icon: ShieldCheck, x: 65, color: '#ffc16b' },
  { name: 'Writer', title: '报告撰写', icon: FilePenLine, x: 90, color: '#60e5c9' },
]
const stages: Record<State, number> = {
  IDLE: -1, PLANNING: 0, RESEARCHING: 1, REFINING: 1,
  CRITIC_REVIEW: 2, SYNTHESIZING: 3, COMPLETED: 4, FAILED: -1,
}
export const stateLabels: Record<State, string> = {
  IDLE: '等待执行', PLANNING: '拆解问题', RESEARCHING: '检索中', REFINING: '补查中',
  CRITIC_REVIEW: '核查中', SYNTHESIZING: '撰写中', COMPLETED: '已完成', FAILED: '已停止',
}
export const formatNumber = (n: number) => n.toLocaleString('en-US')
export const formatTime = (ms: number) => ms >= 1000 ? (ms / 1000).toFixed(2) + ' s' : ms.toFixed(1) + ' ms'

function countParallel(events: TraceEvent[]) {
  const batches = events.filter(e => e.kind === 'batch')
  return Math.max(0, ...batches.map(e => Array.isArray(e.data.tasks) ? e.data.tasks.length : 0))
}

/** 横向轨道的分叉数量直接取自调度器实际发出的 batch。 */
function Connections({ step, parallel, reflections }: { step: number; parallel: number; reflections: number }) {
  const lanes = Math.max(1, parallel)
  return (
    <svg className="flow-lines" viewBox="0 0 1000 180" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient gradientUnits="userSpaceOnUse" x1="100" x2="350" id="incoming"><stop stopColor="#ab8fea"/><stop offset="1" stopColor="#68aeff"/></linearGradient>
        <linearGradient gradientUnits="userSpaceOnUse" x1="350" x2="650" id="branches"><stop stopColor="#70acff"/><stop offset="1" stopColor="#efbe79"/></linearGradient>
        <linearGradient gradientUnits="userSpaceOnUse" x1="650" x2="900" id="outgoing"><stop stopColor="#f5b65d"/><stop offset="1" stopColor="#60e5c9"/></linearGradient>
      </defs>
      <g className={step < 1 ? 'waiting' : step === 1 ? 'flowing' : ''}>
        <path d="M100 82 H350" stroke="url(#incoming)" />
        <path d="M218 78 l6 4 -6 4" stroke="#89aaf9" strokeLinecap="round" />
      </g>
      <g className={step < 1 ? 'waiting' : step === 1 ? 'flowing' : ''}>
        {Array.from({ length: lanes }, (_, i) => {
          const y = 82 + (i - (lanes-1)/2) * Math.min(20, 68 / Math.max(1, lanes - 1))
          return <g key={i}>
            <path stroke="url(#branches)" d={`M350 82 H402 C437 82 430 ${y} 464 ${y} H536 C570 ${y} 563 82 598 82 H650`} />
            <circle cx={500} cy={y} r={3} stroke="#87bdfc" fill="#14293d" />
          </g>
        })}
      </g>
      <g className={step < 3 ? 'waiting' : step === 3 ? 'flowing' : ''}>
        <path d="M650 82 H900" stroke="url(#outgoing)" />
        <path d="M772 78 l6 4 -6 4" stroke="#b1d9a3" strokeLinecap="round" />
      </g>
      {reflections > 0 && <g className="feedback-line">
        <path d="M650 52 V40 Q650 18 624 18 H376 Q350 18 350 40 V48" />
        <path d="M345 39 l5 6 5-6" strokeDasharray="none" />
      </g>}
    </svg>
  )
}

interface Props {
  research: Research
  onRole: (role: string) => void
  full?: boolean
}
export default function AgentGraph({ research: s, onRole, full = false }: Props) {
  if (!s.data) return null
  const { run, events } = s.data
  const step = stages[run.state]
  const maxBatch = countParallel(events)
  const calls = events.filter(e => e.kind === 'span_end' && e.data.kind === 'tool').length
  const status = s.approval ? '等待审批' : s.phase === 'paused' ? '回放暂停' : stateLabels[run.state]
  const cost = run.usage.cost_usd
  return (
    <section className="panel agent-flow" aria-label="智能体协作图">
      <div className="flow-header">
        <div className="flex items-center gap-2.5">
          <Workflow size={18} className="text-[var(--accent)]"/>
          <h2>智能体协作</h2>
          <span aria-live="polite" className={`flow-status pill ${run.state === 'FAILED' ? 'failed' : s.busy ? 'ongoing' : ''}`}>
            <span className="dot" />{s.isReplay && s.mode !== 'replay' ? '示例报告' : status}
          </span>
        </div>
        {s.replaying ?
          <div className="flex items-center gap-1">
            <button className="icon-btn speed" onClick={() => s.setSpeed(s.speed >= 4 ? 1 : s.speed * 2)} title="切换回放速度">{s.speed}×</button>
            <button className="icon-btn" onClick={s.toggle} title={s.phase === 'playing' ? '暂停回放' : '继续回放'}>
              {s.phase === 'playing' ? <Pause size={16}/> : <Play size={16}/>}
            </button>
            <button className="icon-btn" title="跳到完成" onClick={s.finishReplay}><SkipForward size={16}/></button>
          </div> :
          !full ? <button className="flow-link" onClick={() => onRole('')}>查看轨迹 <ArrowRight size={14}/></button>
          : <span className="flow-id mono">ID {run.trace_id.slice(0, 10)}</span>
        }
      </div>
      <div className="flow-stage">
        <Connections step={step} parallel={maxBatch} reflections={run.reflections}/>
        {run.reflections > 0 &&
          <button className="flow-loop" onClick={() => onRole('Critic')}>
            <RotateCcw size={12} /> 补查 {run.reflections} 轮
          </button>}
        {roles.map(({name, icon: Icon, color, title, x}, i) => {
          const done = step > i || events.some(e => e.kind === 'span_end' && e.data.kind === 'agent' && e.data.agent === name && e.data.status === 'ok')
          const active = step === i
          return <button
            key={name} type="button" title={`查看 ${name} 节点`}
            className={`flow-node ${active ? 'active' : done ? 'done' : 'pending'}`}
            style={{left: x + '%', '--role': color} as CSSProperties}
            onClick={() => onRole(name)}>
            <span className="role-icon">
              <Icon size={25} />
              {done && !active && <span className="check-mark"><Check size={10} strokeWidth={3.25}/></span>}
            </span>
            <strong>{name}</strong>
            <span>{i === 1 && maxBatch ? `${maxBatch} 路并行` : title}</span>
          </button>
        })}
        {s.replaying && <div className="flow-progress" style={{width: (s.progress * 100) + '%'}}/>}
      </div>
      <div className="flow-stats">
        <span title="引擎实际耗时，回放已放慢"><Clock3 size={15}/>运行耗时 <b>{formatTime(run.duration_ms)}</b></span>
        <span title="模型输入与输出用量"><Layers size={15}/>Tokens <b>{formatNumber(run.usage.prompt_tokens + run.usage.completion_tokens)}</b></span>
        <span><Wrench size={15}/>工具调用 <b>{calls} 次</b></span>
        <span title="任务完成时报告的费用估算"><span className="cost-mark">$</span>预估费用 <b>{cost ? '$' + cost.toFixed(5) : run.mode === 'offline' ? '$0.00' : '未计价'}</b></span>
      </div>
      {run.error && <div className="flow-error"><CircleAlert size={16}/>{run.error}</div>}
    </section>
  )
}
