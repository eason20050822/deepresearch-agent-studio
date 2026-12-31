import { type ReactNode, useEffect, useState } from 'react'
import {
  ArrowLeft, ArrowRight, BookOpen, ChartNoAxesCombined, Download, FileJson, FlaskConical, Network,
} from 'lucide-react'
import { demo } from '../../lib/transport'
import CallInspector from '../CallInspector'
import { Raw, Status } from '../LabParts'
import { num, seconds } from '../experiments'
import { MeasuredAudit, TeachingAudit } from './Audit'
import Results from './Results'
import {
  arms, armNames, callLink, codeURL, families, labLink, originFor, reference, titleFor, type Arm, type BlindCase, type BlindData,
  type Logs, type Tutorial, type View,
} from './model'
import './blind.css'

type Download = (data: unknown, file: string) => void
interface Props {
  caseId: string; params: URLSearchParams; local: boolean; children: ReactNode; download: Download
}

const sections = [
  {id: 'audit', title: '逐句审校', Icon: Network},
  {id: 'pairs', title: '配对结果', Icon: ChartNoAxesCombined},
  {id: 'calls', title: '原始调用', Icon: FileJson},
] as const

interface CallProps {row: BlindCase; params: URLSearchParams; download: Download}

function Trace({row, logs, download, params}: CallProps & {logs: Logs}) {
  const calls = logs.calls[row.id]
  const arm = arms.find(a => a === params.get('arm')) ?? 'D'
  const requested = Number(params.get('call'))
  const index = Number.isInteger(requested) && requested > 0 && requested <= calls[arm].length ? requested - 1 : 0
  const run = row.arms[arm]
  const origin = originFor(row, params)
  const choose = (group: Arm, at: number) => { location.hash = callLink(row.id, group, at + 1, origin) }
  return <section className="panel cg-trace">
    <div className="cg-h">
      <h2>{arm} · {armNames[arm]} <Status pass={run.score.passed}/></h2>
      <button className="btn" onClick={() => download(calls, row.id + '-calls.json')}>
        <Download size={14}/>导出本题四组调用
      </button>
    </div>
    <div className="xp-meta">
      <span>{num(run.tokens)} Token</span><span>{seconds(run.wall_ms)}</span>
      <span>拦截 {run.blocks} 次</span><span>重试 {run.retries} 次</span>
      <span>本题执行顺序　{row.order.join(' → ')}</span>
    </div>
    <p className="cg-hint">{run.error || run.score.reason}</p>
    <Raw label={run.failed ? '未交付的草稿' : '该组最终报告'} value={run.report || '没有交付报告。'}/>
    <Raw label="执行路径、工具观察、校验与得分" value={run}/>
    {origin && <p className="cg-return">
      <a href={labLink(row.id, 'audit', origin.claim, origin.proof)}>
        <ArrowLeft size={14}/>回到 {origin.claim.toUpperCase()} · {titleFor(reference(origin.proof))}
      </a>
      <span>标出编号 {origin.proof} 的所有出现位置。单独出现编号不能证明输入含原句。</span>
    </p>}
    <CallInspector initial="D" arms={arms} names={armNames} batches={calls} proof={origin?.proof}
      selection={{arm, index, choose}}/>
    <p className="cg-hint">单题记录 SHA-256　<code>{row.raw_sha256}</code></p>
  </section>
}

function Calls({row, data, download, params}: CallProps & {data: BlindData}) {
  const [logs, setLogs] = useState<Logs>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let active = true
    setError('')
    demo<Logs>('blind-calls.json').then(result => {
      if (!active) return
      if (result.records_sha256 !== data.records_sha256 || data.cases.some(r =>
        arms.some(a => result.calls?.[r.id]?.[a]?.length !== r.arms[a].requests))) {
        throw new Error('请求日志与盲测批次不一致，无法展示。')
      }
      setLogs(result)
    }).catch(e => { if (active) setError(e instanceof Error ? e.message : '请求日志读取失败。') })
    return () => { active = false }
  }, [data, revision])
  if (error) return <p className="panel ev-empty" role="alert">
    {error}<button onClick={() => setRevision(n => n + 1)}>重试</button>
  </p>
  if (!logs) return <p className="panel ev-empty" role="status">正在解析模型回包…</p>
  return <Trace key={row.id} row={row} logs={logs} download={download} params={params}/>
}

function Menu({section, id}: {section: View | 'demo'; id: string}) {
  // 切题和切视图时露出整组导航。切换同题的声明、筛选或请求时留在当前位置。
  useEffect(() => { window.scrollTo({top: 0, behavior: 'instant'}) }, [section, id])
  return <nav className="cg-switch" aria-label="盲测视图">
    {sections.map(({id: key, title, Icon}) => <a key={key}
      aria-current={section === key ? 'page' : undefined} href={labLink(id, key)}>
      <Icon size={15}/>{title}
    </a>)}
    <a className="cg-teach" aria-current={section === 'demo' ? 'page' : undefined} href={labLink('demo')}>
      <FlaskConical size={15}/>教学例
    </a>
  </nav>
}

function Study({data, caseId, params, download}: Props & {data: BlindData}) {
  const view = params.get('view')
  // 缺省打开关系较丰富的一题。按连边数排序，不依据通过与否挑选。
  const first = data.cases.reduce((a, b) => (a.graph?.edges.length ?? -1) >= (b.graph?.edges.length ?? -1) ? a : b)
  const item = data.cases.find(r => r.id === caseId) ?? first
  const section: View = view === 'pairs' || view === 'calls' ? view : 'audit'
  const index = data.cases.indexOf(item)
  const navigate = (at: number) => {
    const next = data.cases[(at + data.cases.length) % data.cases.length]
    location.hash = labLink(next.id, section)
  }
  return <>
    <Menu section={section} id={item.id}/>
    {section === 'pairs' ? <Results data={data} id={item.id} params={params}/> : <>
        <section className="cg-question" aria-label="盲测问题">
          <div className="cg-selector">
            <button className="icon-btn" aria-label="上一题" onClick={() => navigate(index - 1)}><ArrowLeft size={16}/></button>
            <select aria-label="选择盲测题" value={item.id}
              onChange={e => { location.hash = labLink(e.target.value, section) }}>
              {data.cases.map(r => <option key={r.id} value={r.id}>{r.id} · {families[r.family]}</option>)}
            </select>
            <button className="icon-btn" aria-label="下一题" onClick={() => navigate(index + 1)}><ArrowRight size={16}/></button>
          </div>
          <h2>{item.question}</h2>
          {section === 'audit' && <div className="cg-d-status" title={item.arms.D.score.reason}>
            D 组 <Status pass={item.arms.D.score.passed}/>
          </div>}
        </section>
        {section === 'calls' ? <Calls row={item} download={download} data={data} params={params}/> :
          <MeasuredAudit key={item.id} row={item} requested={params.get('claim') ?? ''} cards={data.cards}
            selectedProof={originFor(item, params)?.proof}/>}
      </>}
    <footer className="cg-disclosure">
      <span>结论来自受控证据卡。卡片是对一手材料的结构化摘录，来源链接需联网。</span>
      <a href={codeURL + '/blob/main/docs/BLIND_V3_REPORT.md'} target="_blank" rel="noreferrer">
        <BookOpen size={14}/>实验报告
      </a>
      <a href={codeURL + '/tree/' + data.lineage.tag} target="_blank" rel="noreferrer">冻结版本</a>
    </footer>
  </>
}

function Archive(props: Props & {lesson: boolean}) {
  const {lesson} = props
  const [data, setData] = useState<BlindData | Tutorial>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let active = true
    setError('')
    demo<BlindData | Tutorial>(lesson ? 'blind-tutorial.json' : 'blind.json').then(result => {
      if (!active) return
      if (lesson) {
        if (!('scenarios' in result) || result.scenarios?.length !== 4 || !result.packet || !result.exercise?.graph) {
          throw new Error('教学例的变体不完整。')
        }
      } else if (!('cases' in result) || result.schema !== 3 || result.tasks !== 96 ||
        result.cases?.length !== 24 || !result.summary?.contrasts || !result.visibility_rates?.D?.cited ||
        result.cases.some(r => arms.some(k => !r.arms[k]?.requests || !r.visibility?.[k]?.refs) ||
          (r.graph && !r.graph.sentences.length))) {
        throw new Error('缺少完整的 24 题四组盲测档案。')
      }
      setData(result)
    }).catch(e => { if (active) setError(e instanceof Error ? e.message : '盲测读取失败。') })
    return () => { active = false }
  }, [revision, lesson])
  return <div className="ev-lab cg-lab">
    <header className="ev-heading">
      <div>
        <h1 className="page-title">评测实验室</h1>
        {lesson ? <p>声明级审校<span>·</span>{props.local ? '本机练习' : '虚构材料'}<span>·</span>不调用大模型</p> :
          <p>Qwen2.5-Coder 7B<span>·</span>冻结后盲测
            {data && 'cases' in data && <><span>·</span>{data.cases.length} 题 × 4 组<span>·</span>{num(data.requests)} 次真实调用</>}
          </p>}
      </div>
      {data && <button className="btn" onClick={() => props.download(data, lesson ? 'tutorial.json' : 'blind-v3.json')}>
        <Download size={15}/>{lesson ? '导出教学例' : '导出盲测与图谱'}
      </button>}
    </header>
    {props.children}
    {error ? <section className="panel ev-empty" role="alert">
      {error}<button onClick={() => setRevision(n => n + 1)}>重试</button>
    </section> : !data ? <p className="panel ev-empty" role="status">正在读取审校档案…</p> :
      'cases' in data ? <Study data={data} {...props}/> : <>
        <Menu id="" section="demo"/>
        <TeachingAudit local={props.local} tutorial={data} requested={props.params.get('claim') ?? ''}
          example={props.params.get('example') ?? ''} download={props.download}/>
      </>}
  </div>
}

export default function BlindLab(props: Props) {
  const lesson = props.caseId === 'demo' && !['calls', 'pairs'].includes(props.params.get('view') ?? '')
  return <Archive key={lesson ? 'lesson' : 'study'} lesson={lesson} {...props}/>
}
