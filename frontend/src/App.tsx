import { lazy, Suspense, useEffect, useState } from 'react'
import {
  BookOpen, ChartNoAxesCombined, CircleAlert, CodeXml, Database, FileText, FlaskConical,
  LoaderCircle, MonitorPlay, Radio, Settings2, Workflow, X,
} from 'lucide-react'
import { isLocalHost, useResearch } from './lib/useResearch'
import { api } from './lib/transport'
import Controls from './studio/Controls'
import AgentGraph from './studio/AgentGraph'
import HistoryPanel from './studio/History'
import Settings from './studio/Settings'
import type { Mode } from './types'
import mark from './mark.svg?inline'
import './app.css'

const ReportView = lazy(() => import('./report/ReportView'))
const TraceView = lazy(() => import('./trace/TraceView'))
const EvalView = lazy(() => import('./eval/EvalView'))
const KnowledgeView = lazy(() => import('./knowledge/KnowledgeView'))
const ApprovalDialog = lazy(() => import('./studio/ApprovalDialog'))

const pages = [
  { id: 'studio', label: '研究工作台', Icon: FlaskConical },
  { id: 'trace', label: '运行轨迹', Icon: Workflow },
  { id: 'eval', label: '评测实验室', Icon: ChartNoAxesCombined },
  { id: 'knowledge', label: '知识库与工具', Icon: Database },
] as const
type Page = typeof pages[number]['id']
const repository = 'https://github.com/eason20050822/deepresearch-agent-studio'
function readRoute() {
  const [path, query] = location.hash.split('?', 2)
  const page: Page = pages.find(p => path === '#/' + p.id)?.id ?? 'studio'
  return {page, params: new URLSearchParams(query)}
}
const Loading = () => <div className="studio-loading" role="status"><LoaderCircle className="spin" size={20}/>加载中</div>

export default function App() {
  const s = useResearch()
  const [{page, params}, setRoute] = useState(readRoute)
  const [role, setRole] = useState('')
  const [dialog, setDialog] = useState<'settings' | 'history' | null>(null)
  const [connected, setConnected] = useState<boolean | null>(null)
  const [recheck, setRecheck] = useState(0)
  const local = s.mode !== 'replay'
  const data = s.data

  useEffect(() => {
    const change = (event: HashChangeEvent) => {
      setRoute(readRoute())
      const lab = (url: string) => new URL(url).hash.match(/^#\/eval\?lab=(hop|real|blind)(?:&|$)/)?.[1]
      if (!lab(event.newURL) || lab(event.oldURL) !== lab(event.newURL)) window.scrollTo({ top: 0 })
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])

  useEffect(() => {
    document.title = pages.find(p => p.id === page)?.label + ' · DeepResearch Studio'
  }, [page])

  useEffect(() => {
    if (!local) return
    let mounted = true
    setConnected(null)
    api<{ok: boolean}>('/health')
      .then(res => { if (mounted) setConnected(res.ok) })
      .catch(() => { if (mounted) setConnected(false) })
    return () => { mounted = false }
  }, [local, recheck])

  const onSettings = () => setDialog('settings')
  const close = () => { setDialog(null); setRecheck(n => n + 1) }
  const goToTrace = (focus = '') => {
    setRole(focus)
    location.hash = '/trace'
  }
  const switchMode = (mode: Mode) => {
    if (!isLocalHost && mode !== 'replay') return onSettings()
    s.switchMode(mode)
    if (mode === 'real' && !s.settings.api_key && !s.settings.base_url) onSettings()
  }
  const approval = s.approval && data?.run.plan
  const resume = s.phase === 'paused' && s.hitl && data?.run.plan && data.run.state === 'PLANNING'
  const waiting = data?.run.awaiting_approval || resume

  return (
    <>
      <a className="skip-content" href="#primary" onClick={e => {
        e.preventDefault()
        document.getElementById('primary')?.focus()
      }}>跳到主内容</a>
      <header className="app-header">
        <div className="header-wrap frame">
          <a className="wordmark" href="#/studio" aria-label="DeepResearch Studio 首页">
            <img src={mark} width={34} height={34} alt=""/>
            <span>DeepResearch <em>Studio</em></span>
          </a>
          <nav aria-label="主导航" className="app-nav">
            {pages.map(({ id, label, Icon }) => <a key={id} href={'#/' + id}
              aria-current={page === id ? 'page' : undefined} onClick={() => setRole('')}>
              <Icon size={17}/><span>{label}</span>
            </a>)}
          </nav>
          <div className="app-actions">
            <button className={`connection-tag ${local && connected === false ? 'down' : ''}`}
              title={local ? '重新检查本机服务连接' : '正在查看离线录制的真实轨迹，点击查看运行说明'}
              onClick={() => local ? setRecheck(c => c+1) : onSettings()}>
              {local ? <Radio size={14}/> : <MonitorPlay size={14}/>}
              {local ? connected == null ? '检查连接' : connected ? '本机已连接' : '服务未连接' : '静态回放'}
            </button>
            <button className="icon-btn" aria-label="设置" title="设置" onClick={onSettings}><Settings2 size={18}/></button>
            <a className="icon-btn" href={repository} target="_blank" rel="noreferrer" aria-label="GitHub 源码" title="GitHub 源码"><CodeXml size={19}/></a>
          </div>
        </div>
      </header>
      <main className="frame main-frame" id="primary" tabIndex={-1}>
        {s.error && <div className="studio-alert" role="alert">
          <CircleAlert size={17}/><span>{s.error}</span>
          {!data ? <button className="btn" onClick={() => location.reload()}>重新加载</button> :
            <button className="icon-btn" aria-label="关闭提示" onClick={() => s.setError('')}><X size={16}/></button>}
        </div>}
        {waiting && !approval && <div className="studio-alert reminder">
          <FileText size={16}/><span>研究大纲已生成，等待你审批。</span>
          <button className="btn" onClick={() => s.setApproval(true)}>查看大纲</button>
        </div>}
        <Suspense fallback={<Loading/>}>
          {page === 'studio' && (
            <div className="studio-grid">
              <Controls research={s} onSettings={onSettings} onHistory={() => setDialog('history')}
                onTrace={() => goToTrace()} onMode={switchMode}/>
              <div className="studio-right">
                {data ? <>
                  <AgentGraph research={s} onRole={goToTrace}/>
                  <Suspense fallback={<Loading/>}>
                    <ReportView key={data.run.trace_id} run={data.run} events={data.events} onApprove={() => s.setApproval(true)}/>
                  </Suspense>
                </> : !s.error && <Loading/>}
              </div>
            </div>
          )}
          {page === 'trace' && (data ?
            <div className="trace-stack">
              <div className="trace-heading">
                <div>
                  <h1 className="page-title">运行轨迹</h1>
                  <p>{data.run.question}</p>
                </div>
                <a className="btn" href="#/studio"><BookOpen size={15}/>研究工作台</a>
              </div>
              <AgentGraph research={s} onRole={goToTrace} full/>
              <TraceView run={data.run} events={data.events} focus={role}/>
            </div> : <Loading/>)}
          {page === 'eval' && <EvalView local={local && connected === true}
            lab={params.get('lab') ?? ''} caseId={params.get('case') ?? ''}
            params={params}
            control={params.get('control') === '1'}
            arch={params.get('arch') ?? ''}/>}
          {page === 'knowledge' && <KnowledgeView local={local && connected === true}
            initialQuery={params.get('q')?.trim().slice(0, 600)} onSettings={onSettings}/>}
        </Suspense>
      </main>
      {dialog === 'settings' && <Settings research={s} onClose={close}/>}
      {dialog === 'history' && <HistoryPanel research={s} onClose={close}/>}
      {approval && <Suspense fallback={null}>
        <ApprovalDialog plan={approval} replay={s.isReplay} onClose={() => s.setApproval(false)}
          onApprove={s.handleApproval} onCancel={s.cancel}/>
      </Suspense>}
    </>
  )
}
