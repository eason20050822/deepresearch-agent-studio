import { ChartColumn, Cpu, Download, GitBranch, Info, Network, RotateCcw, SlidersHorizontal } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import { api, demo } from '../lib/transport'
import type { Benchmark } from '../types'
import Charts from './Charts'
import CaseMatrix from './CaseMatrix'
import Diagnostics from './Diagnostics'
import HopLab from './HopLab'
import RealLab from './RealLab'
import type { HopData, RealData } from './experiments'
import './eval.css'
import './experiments.css'

const BlindLab = lazy(() => import('./blind/BlindLab'))

function download(data: unknown, filename: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.download = filename
  link.href = url
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function Method({data}: {data: Benchmark}) {
  return <section id="ev-method" className="panel ev-method">
    <h2>评分口径</h2>
    <ul>
      <li>直连回答只用内置常识。单智能体调用工具，最多选三段证据。多智能体额外执行规划、并发检索、核查和按需补查。</li>
      <li>任务通过要求行为符合预期、全部标注事实命中且已写出的角标全部有效。没有引用时不计算引用准确率。</li>
      <li>事实召回按正文命中的标注词组统计。每个角标都要能对应工具实际返回的片段，并由原文支持。</li>
      <li>拦截与拒答只统计冲突和无答案题。自愈只统计实际遇到注入故障的任务，须经重试或降级拿到证据并通过该题。</li>
      <li>本轮使用固定语料和确定性策略，结果仅反映这套离线回归测试。每题计时包含模型调用、工具重试及轨迹写入。</li>
    </ul>
    <p>在仓库根目录运行 <code>python -m backend.eval.run_benchmark</code> 可生成新结果。{data.environment}</p>
    <p>题集指纹 <code>{data.dataset_sha256.slice(0, 16)}</code>　语料指纹 <code>{data.corpus_sha256.slice(0, 16)}</code></p>
  </section>
}

interface Props {
  local: boolean; lab: string; caseId: string; arch: string; control: boolean; params: URLSearchParams
}

function Tabs({ active }: { active: string }) {
  return <nav className="ev-tabs" aria-label="评测分组">
    {[
      {id: '', name: '30 题主表', Icon: ChartColumn},
      {id: 'hop', name: '二跳补查消融', Icon: GitBranch},
      {id: 'real', name: '本机真模型实测', Icon: Cpu},
      {id: 'blind', name: '声明审校与盲测', Icon: Network},
    ].map(({id, name, Icon}) => <a key={id} aria-current={active === id ? 'page' : undefined}
      href={'#/eval' + (id ? '?lab=' + id : '')}><Icon size={16}/>{name}</a>)}
  </nav>
}

function Experiment({ lab, caseId, control }: { lab: 'hop' | 'real'; caseId: string; control: boolean }) {
  const name = lab === 'real' && control ? 'control' : lab
  const [data, setData] = useState<HopData | RealData>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let active = true
    setError('')
    demo<HopData | RealData>(name + '.json').then(result => {
      if (!active) return
      if (result.cases?.length !== 12 || !result.summary || (lab === 'real') !== ('model' in result)) {
        throw new Error('实验数据缺少完整的 12 组记录。')
      }
      if ('model' in result && (result.schema_version !== (control ? 2 : 1)
        || (control && (!result.summary.pinned || result.cases.some(row => !row.pinned))))) {
        throw new Error('实测批次与归档不符。')
      }
      setData(result)
    }).catch(e => { if (active) setError(e instanceof Error ? e.message : '实验记录读取失败。') })
    return () => { active = false }
  }, [lab, name, control, revision])

  return <div className="ev-lab">
    <header className="ev-heading">
      <div>
        <h1 className="page-title">评测实验室</h1>
        <p>{lab === 'hop' ? '独立挑战集 · 确定性策略 · 估算 Token' : '本机推理存档 · 原始请求与回包 · 服务端 Token'}</p>
      </div>
      {data && <button className="btn" onClick={() => download(data, name === 'hop' ? 'hop_results.json'
        : name === 'real' ? 'real_llm_results.json' : 'real_refine_control.json')}>
        <Download size={15}/>导出 JSON
      </button>}
    </header>
    <Tabs active={lab}/>
    {lab === 'real' && <nav className="xp-mode" aria-label="推理批次">
      <a aria-current={!control ? 'page' : undefined} href={'#/eval?lab=real&case=' + encodeURIComponent(caseId)}>首批配对</a>
      <a aria-current={control ? 'page' : undefined} href={'#/eval?lab=real&control=1&case=' + encodeURIComponent(caseId)}>补查修复复测</a>
      <span>{control ? '原题重新推理 · 同批三组 · 只改补查词执行方式' : '首批档案 · 保留所有失败和重试'}</span>
    </nav>}
    {error ? <section className="panel ev-empty" role="alert">
      {error}<button onClick={() => setRevision(n => n + 1)}>重试</button>
    </section> : !data ? <div className="panel ev-empty" role="status">正在读取实验档案…</div>
      : 'model' in data ? <RealLab data={data} caseId={caseId}/> : <HopLab data={data} caseId={caseId}/>}
  </div>
}

export default function EvalView(props: Props) {
  const {lab, caseId} = props
  if (lab === 'blind') return <Suspense fallback={<p role="status">正在加载审校视图…</p>}>
    <BlindLab {...props} download={download}><Tabs active="blind"/></BlindLab>
  </Suspense>
  return lab === 'hop' || lab === 'real'
    ? <Experiment key={lab + props.control} lab={lab} caseId={caseId} control={props.control}/>
    : <BenchmarkView {...props}/>
}

function BenchmarkView({ local, lab, caseId, arch }: Props) {
  const diagnostics = lab === 'diagnostics'
  const [data, setData] = useState<Benchmark | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [method, setMethod] = useState(false)

  useEffect(() => {
    let active = true
    setError('')
    setData(null)
    const task = local ? api<Benchmark>('/eval/results') : demo<Benchmark>('eval.json')
    task.then(result => {
      if (!active) return
      const groups = result.architectures
      const ids = groups[0].cases.map(c => c.id)
      if (groups.length !== 3 || !ids.length || groups.some(a => !a.summary
        || ids.some(id => !a.cases.some(c => c.id === id)))) {
        throw new Error('评测结果缺少完整的对照记录，请重新运行评测。')
      }
      setData(result)
    }).catch(e => {
      if (active) setError(e instanceof Error ? e.message : '评测结果读取失败。')
    })
    return () => { active = false }
  }, [local, revision])

  return <div className="ev-lab">
    <header className="ev-heading">
      <div>
        <h1 className="page-title">评测实验室</h1>
        {data && <p>
          {data.architectures[0].cases.length} 道题 × {data.architectures.length} 种架构
          <span>·</span>{local ? '本机结果' : '离线评测'}
          <span>·</span><time dateTime={data.generated_at}>{new Date(data.generated_at).toLocaleString('zh-CN', {
            year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false,
          })}</time>
        </p>}
      </div>
      {data && <div className="ev-actions">
        {local && <button className="icon-btn" title="重新加载评测结果" aria-label="重新加载评测结果"
          onClick={() => setRevision(n => n + 1)}><RotateCcw size={15} /></button>}
        {data.retrieval && data.refinement && <a className="btn" aria-expanded={diagnostics}
          aria-controls={diagnostics ? 'ev-diagnostics' : undefined}
          href={diagnostics ? '#/eval' : '#/eval?lab=diagnostics'}>
          <SlidersHorizontal size={15}/>检索与消融
        </a>}
        <button className="btn" aria-expanded={method} aria-controls={method ? 'ev-method' : undefined}
          onClick={() => setMethod(!method)}><Info size={15} />评分口径</button>
        <button className="btn" onClick={() => download(data, 'eval-' + data.generated_at.slice(0, 10) + '.json')}><Download size={15} />导出 JSON</button>
      </div>}
    </header>
    <Tabs active=""/>
    {error ? <section className="panel ev-empty" role="alert">
      {error}<button onClick={() => setRevision(n => n + 1)}>重试</button>
    </section> : data ? <>
      {method && <Method data={data} />}
      {diagnostics && data.retrieval && data.refinement && <Diagnostics data={data}/>}
      <Charts architectures={data.architectures} />
      <CaseMatrix key={caseId + '/' + arch} architectures={data.architectures} initialCase={caseId} initialArch={arch}/>
    </> : <div className="panel ev-empty" role="status">正在读取评测结果…</div>}
  </div>
}
