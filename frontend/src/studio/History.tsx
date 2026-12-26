import { ArrowUpRight, History, LoaderCircle, PlayCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../lib/transport'
import { readableError, type Research } from '../lib/useResearch'
import type { RunSummary } from '../types'
import Dialog from '../ui/Dialog'
import { stateLabels } from './AgentGraph'

export default function HistoryPanel({research:s, onClose}:{research:Research; onClose:()=>void}) {
  const [rows, setRows] = useState<RunSummary[] | null>(null)
  const [error, setError] = useState('')
  const replay = s.mode === 'replay'
  useEffect(() => {
    if (replay) return
    let live = true
    api<RunSummary[]>('/runs').then(list => { if (live) setRows(list) })
      .catch(e => { if (live) setError(readableError(e)) })
    return () => { live = false }
  }, [replay])
  return <Dialog title={replay ? '历史记录 · 静态回放' : '本机研究历史'} onClose={onClose} width={610}>
    <div className="past-list">
      {replay ?
        <>
          <p className="subtle">选择一份已录制的研究，回看完整执行过程。</p>
          {s.manifest?.examples.map(e => <button key={e.id} onClick={() => {s.chooseExample(e); onClose()}}>
            <PlayCircle size={17}/><span><b>{e.title}</b>{e.question}</span><ArrowUpRight size={15}/>
          </button>)}
        </> :
        error ? <p role="alert">{error}</p> :
        !rows ? <LoaderCircle className="spin"/> :
        !rows.length ? <p>本机暂无历史记录。发起研究后可在这里查看报告或继续审批。</p> :
        rows.map(row => <button key={row.trace_id} onClick={() => {void s.openHistory(row.trace_id); onClose()}}>
          <History size={17}/>
          <span><b>{row.question}</b>
            {row.awaiting_approval ? '等待审批' : stateLabels[row.state]} · {row.mode === 'real' ? '真实 API' : '离线'} · {new Date(row.created_at).toLocaleString('zh-CN')}
          </span>
          <ArrowUpRight size={15}/>
        </button>)}
    </div>
  </Dialog>
}
