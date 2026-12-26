import { BookOpenCheck, LoaderCircle, ScanText } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Run, TraceEvent } from '../types'

interface BodyProps {
  run: Run
  onSelect: (number: number) => void
}

export function ReportBody({ run, onSelect }: BodyProps) {
  // 原始 Markdown 完整用于导出。视图中题名独立展示，参考文献改由来源页签承载。
  const content = run.report.replace(/^# [^\n]*/, '').split(/^## 参考来源\s*$/m, 1)[0]
  const body = content.replace(/(?<!\\)\[(\d{1,6})\]/g, '[$1](#citation-$1)')
  const streaming = run.state === 'SYNTHESIZING'

  return <article className="rp-body" aria-busy={streaming}>
    <h1>{run.question}</h1>
    <Markdown remarkPlugins={[remarkGfm]} skipHtml components={{
      img: () => null,
      a: ({ href, children }) => {
        const id = href?.match(/^#citation-(\d+)$/)
        if (!id) return <>{children}</>
        const citation = run.citations.find(c => c.number === Number(id[1]))
        if (!citation) return <>[{children}]</>
        return <button type="button" className="rp-ref" title={citation.title}
          aria-label={'查看引用 [' + citation.number + ']'} onClick={() => onSelect(citation.number)}>
          [{citation.number}]
        </button>
      },
      h2: ({ children }) => children === '执行摘要'
        ? <h2 className="rp-summary-title"><ScanText size={17}/>{children}</h2>
        : <h2>{children}</h2>,
      table: ({ children }) => <div className="rp-table"><table>{children}</table></div>,
    }}>{body}</Markdown>
    {streaming && <span className="rp-writing" role="status"><LoaderCircle className="spin" size={15}/>正在撰写报告</span>}
  </article>
}

export function PlanList({ run }: { run: Run }) {
  if (!run.plan) return <p className="rp-notice">尚未生成研究大纲。</p>
  return <ol className="rp-plan">
    {run.plan.tasks.map(t => (
      <li key={t.id}>
        <code>{t.id}</code>
        <div>{t.question}
          <p>优先级 {t.priority} · {t.depends_on.length ? '依赖 ' + t.depends_on.join('、') : '可独立检索'}</p>
        </div>
      </li>
    ))}
  </ol>
}

interface LiveProps {
  run: Run
  events: TraceEvent[]
  onApprove: () => void
}

export function LiveProgress({ run, events, onApprove }: LiveProps) {
  if (run.state === 'FAILED') return <p className="rp-notice">研究已停止，尚未生成完整报告。</p>
  const latest = events.filter(e => e.kind === 'thought' || e.kind === 'review').at(-1)
  const status = {
    IDLE: '准备研究环境',
    PLANNING: '正在拆解研究问题',
    RESEARCHING: latest?.data.summary || '正在收集各条线索的证据',
    CRITIC_REVIEW: '正在复核论点与引用',
    REFINING: run.review?.feedback[0]?.reason || '正在补查证据',
    SYNTHESIZING: '正在根据已核验的证据组织报告',
    COMPLETED: '研究完成',
  }[run.state]
  return <div className="rp-live">
    <h2>{run.question}</h2>
    <div className="rp-live-status" role="status">
      {run.awaiting_approval ? <>
        <BookOpenCheck size={16}/>大纲已生成
        <button className="btn primary" onClick={onApprove}>查看并批准</button>
      </> : <><LoaderCircle size={16} className="spin"/>{status}</>}
    </div>
    {run.plan ? <PlanList run={run}/> : <div className="rp-skeleton" aria-hidden="true"><i/><i/><i/></div>}
  </div>
}
