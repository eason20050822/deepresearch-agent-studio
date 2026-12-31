import {
  Atom, BrainCircuit, CarFront, ChartNoAxesCombined, Check, ChevronDown, ChevronRight, Copy, Cpu, Database,
  FilePenLine, Gauge, History, Laptop, MonitorPlay, Network, Play, RotateCcw, ServerCog,
  Settings2, ShieldCheck, Square, X, type LucideIcon,
} from 'lucide-react'
import { useRef, useState } from 'react'
import { isLocalHost, type Research } from '../lib/useResearch'
import type { Mode, Topic } from '../types'
import { formatNumber } from './AgentGraph'
import './controls.css'

const topics: Record<Topic, LucideIcon> = {
  agents: BrainCircuit, rag: Database, chips: Cpu, ev: CarFront, quantum: Atom,
}
const modeList = [
  { id: 'replay', label: '静态回放', hint: '5 份离线研究记录', icon: MonitorPlay },
  { id: 'offline', label: '本机离线', hint: '无需密钥', icon: Laptop },
  { id: 'real', label: '真实 API', hint: 'OpenAI 兼容接口', icon: Network },
] as const

interface Props {
  research: Research
  onSettings: () => void
  onHistory: () => void
  onTrace: () => void
  onMode: (mode: Mode) => void
}

export default function Controls({ research: s, onSettings, onHistory, onTrace, onMode }: Props) {
  const input = useRef<HTMLTextAreaElement>(null)
  const [copied, setCopied] = useState(false)
  const selected = modeList.find(m => m.id === s.mode)!
  const matched = s.manifest?.examples.some(e => e.question === s.question.trim())
  const custom = s.mode === 'replay' && !matched
  const run = s.data?.run
  const usage = run?.usage
  const pct = usage ? Math.round(usage.context_tokens * 100 / usage.context_budget) : 0

  const copyId = async () => {
    try {
      await navigator.clipboard.writeText(run!.trace_id)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1700)
    } catch { s.setError('浏览器未允许写入剪贴板，仍可选中编号手动复制。') }
  }

  function action() {
    if (custom) {
      onMode('offline')
      return
    }
    void s.start()
  }

  return (
    <aside className="studio-controls">
      <section className="panel config">
        <div className="cfg-title">
          <h1><FilePenLine size={18}/>研究课题</h1>
          <button className="cfg-quiet" disabled={s.busy} onClick={onHistory}><History size={15}/>历史记录</button>
        </div>
        <div className="question-input">
          <textarea ref={input} aria-label="研究课题" maxLength={320} rows={4}
            placeholder="输入希望深入研究的问题…"
            value={s.question} disabled={s.busy}
            onChange={e => { s.setQuestion(e.target.value); s.setError('') }}
            onKeyDown={e => {
              if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && s.question.trim().length >= 2) {
                e.preventDefault()
                action()
              }
            }}/>
          <div className="question-foot">
            {s.question && <button className="clear-question" disabled={s.busy}
              onClick={() => { s.setQuestion(''); input.current?.focus() }} title="清空课题"><X size={14}/></button>}
            <span>{s.question.length} / 320</span>
          </div>
        </div>
        <h3>快捷范例</h3>
        <div className="example-options">
          {s.manifest?.examples.map(example => {
            const Icon = topics[example.id]
            return <button key={example.id}
              className="example-chip" disabled={s.busy && !s.replaying}
              aria-pressed={s.question === example.question}
              onClick={() => s.chooseExample(example)}>
              <Icon size={14} />{example.title}
            </button>
          })}
        </div>
        <div className="cfg-rule" />
        <div className="mode-label">
          <h3>运行模式</h3>
          <button className="cfg-quiet" onClick={onSettings} disabled={s.busy}><Settings2 size={14} />API 设置</button>
        </div>
        <div className="mode-picker">
          <selected.icon size={17}/><b>{selected.label}</b>
          <span>{s.mode !== 'replay' && s.settings.web ? '联网补查已开' : selected.hint}</span><ChevronDown size={15}/>
          <select aria-label="运行模式" value={s.mode} disabled={s.busy} onChange={e => onMode(e.target.value as Mode)}>
            {modeList.map(m => <option key={m.id} value={m.id}>{m.label} · {m.hint}</option>)}
          </select>
        </div>
        <div className="approval-option">
          <div>
            <h4><ShieldCheck size={16}/>人工审批大纲</h4>
            <p>{s.mode === 'replay' ? '规划完成后暂停回放' : '批准或修改大纲后继续研究'}</p>
          </div>
          <button className="cfg-switch" role="switch" aria-label="人工审批大纲" aria-checked={s.hitl}
            disabled={s.busy} onClick={() => s.setHitl(!s.hitl)}><span /></button>
        </div>
        {s.busy && s.phase !== 'loading' && s.phase !== 'submitting' ?
          <button className="start-button halt" onClick={() => void s.cancel()}>
            <Square size={14} fill="currentColor"/> {s.isReplay ? '结束回放' : '停止研究'}
          </button> :
          <button type="button" disabled={s.busy || s.question.trim().length < 2} className="start-button" onClick={action}>
            {custom ? <ServerCog size={17}/> : <Play size={16} fill="currentColor"/>}
            {s.phase === 'submitting' ? '正在提交' : custom ? (isLocalHost ? '切换到本机离线' : '查看本机运行方式') :
              s.mode === 'replay' ? '回放研究过程' : '开始研究'}
          </button>}
        {custom && <p className="offline-hint">自定义课题需要本机研究服务，静态回放可选择上方范例。</p>}
        <nav className="cfg-lab" aria-label="v3 实验">
          <span>v3 实验</span>
          <a href="#/eval?lab=blind&case=demo"><Network size={14}/>声明审校示例</a>
          <a href="#/eval?lab=blind&view=pairs"><ChartNoAxesCombined size={14}/>7B 盲测</a>
        </nav>
      </section>

      {run && usage && <section className="panel budget-card">
        <div className="cfg-title"><h2><Gauge size={18}/>上下文预算</h2><span className="mono">{pct}%</span></div>
        <div className="budget-track" role="progressbar" aria-label="上下文使用比例" aria-valuenow={pct}>
          <div style={{width:pct+'%'}}/>
        </div>
        <p><span>{formatNumber(usage.context_tokens)} / {formatNumber(usage.context_budget)} Tokens</span>
          <button onClick={onTrace}><RotateCcw size={13}/>压缩 {usage.compressions} 次<ChevronRight size={12}/></button>
        </p>
        <div className="trace-id">
          <span>Trace ID</span>
          <button title={run.trace_id} onClick={copyId} aria-label="复制轨迹编号">
            <span>{copied ? '已复制' : run.trace_id.slice(0, 12)}</span>
            {copied ? <Check size={13}/> : <Copy size={13}/>}
          </button>
        </div>
      </section>}
    </aside>
  )
}
