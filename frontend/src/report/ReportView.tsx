import { useEffect, useId, useRef, useState } from 'react'
import { BookOpen, Check, Copy, Download, FileText, ListTree, X } from 'lucide-react'
import type { Run, TraceEvent } from '../types'
import { LiveProgress, PlanList, ReportBody } from './ReportBody'
import { SourceDialog, SourceList } from './Sources'
import './report.css'

interface Props {
  run: Run
  events: TraceEvent[]
  onApprove: () => void
}

function download(run: Run) {
  const file = new Blob([run.report], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(file)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = 'DeepResearch-' + run.trace_id.slice(0, 12) + '.md'
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
}

export default function ReportView(props: Props) {
  // 同一例题可以从头回放，新研究不继承旧弹窗、页签和复制提示。
  return <Reader key={props.run.trace_id + (props.run.state === 'IDLE' ? '-initial' : '')} {...props}/>
}

function Reader({ run, events, onApprove }: Props) {
  const [active, setActive] = useState(0)
  const [current, setCurrent] = useState<number | null>(null)
  const [copyStatus, setCopyStatus] = useState<'idle' | 'copied' | 'manual'>('idle')
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const id = useId()
  const ready = run.state === 'COMPLETED' && !!run.report
  const sections = [
    { label: '研究报告', icon: FileText },
    { label: '引用来源', icon: BookOpen, count: run.citations.length },
    { label: '研究大纲', icon: ListTree, count: run.plan?.tasks.length || 0 },
  ]

  useEffect(() => {
    if (copyStatus !== 'copied') return
    const timer = window.setTimeout(() => setCopyStatus('idle'), 1800)
    return () => window.clearTimeout(timer)
  }, [copyStatus])

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(run.report)
      setCopyStatus('copied')
    } catch {
      // 浏览器策略可能禁用 Clipboard API，保留全选后的手动复制路径。
      setCopyStatus('manual')
    }
  }

  function changeTab(index: number, key: string) {
    const length = sections.length
    if (key === 'Home') index = 0
    else if (key === 'End') index = length - 1
    else index = (index + (key === 'ArrowRight' ? 1 : -1) + length) % length
    setActive(index)
    tabs.current[index]?.focus()
  }

  return <section className="panel rp-reader" aria-label="研究成果">
    <div className="rp-toolbar">
      <div className="rp-tabs" role="tablist" aria-label="报告视图">
        {sections.map(({ label, icon: Icon, count }, index) =>
          <button key={label} role="tab" ref={node => { tabs.current[index] = node }}
            id={id + '-tab-' + index} aria-controls={id + '-panel-' + index}
            aria-selected={active === index} tabIndex={active === index ? 0 : -1}
            onKeyDown={e => {
              if (!['Home', 'End', 'ArrowRight', 'ArrowLeft'].includes(e.key)) return
              e.preventDefault()
              changeTab(index, e.key)
            }} onClick={() => setActive(index)}>
            <Icon size={16}/>{label}
            {count !== undefined && <span aria-hidden="true">{count}</span>}
          </button>
        )}
      </div>
      <div className="rp-actions">
        <button className="icon-btn" onClick={copy} disabled={!ready} aria-label="复制 Markdown" title="复制 Markdown">
          {copyStatus === 'copied' ? <Check size={16} color="var(--accent)"/> : <Copy size={16}/>}
        </button>
        {copyStatus === 'copied' && <span className="rp-copied" role="status">已复制</span>}
        <button className="btn rp-export" onClick={() => download(run)} disabled={!ready} aria-label="导出 Markdown" title="导出 Markdown">
          <Download size={15}/><span>导出 Markdown</span>
        </button>
      </div>
    </div>
    {copyStatus === 'manual' && <div className="rp-manual">
      <div>浏览器限制了自动复制，请手动复制下方内容。
        <button className="icon-btn" onClick={() => setCopyStatus('idle')} aria-label="关闭手动复制"><X size={15}/></button>
      </div>
      <textarea readOnly aria-label="完整 Markdown" ref={el => { if (el) el.select() }} value={run.report}/>
    </div>}
    {sections.map(({ label }, index) =>
      <div key={label} role="tabpanel" id={id + '-panel-' + index} hidden={active !== index}
        aria-labelledby={id + '-tab-' + index}>
        {index === active && index === 0 && (run.report
          ? <ReportBody run={run} onSelect={setCurrent}/>
          : <LiveProgress run={run} events={events} onApprove={onApprove}/>)}
        {index === active && index === 1 && (run.citations.length
          ? <SourceList citations={run.citations} onSelect={setCurrent}/>
          : <p className="rp-notice">{ready ? '本次回答没有引用文献。' : '完成核查后，可在此查看引用片段。'}</p>)}
        {index === active && index === 2 && <PlanList run={run}/>}
      </div>
    )}
    {current !== null && run.citations.some(c => c.number === current) &&
      <SourceDialog citations={run.citations} current={current} onSelect={setCurrent} onClose={() => setCurrent(null)}/>}
  </section>
}
