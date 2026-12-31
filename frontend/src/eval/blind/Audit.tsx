import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, CircleCheck, CircleSlash, Download, FileCheck2, Scale, ScanLine, ShieldAlert } from 'lucide-react'
import { Raw } from '../LabParts'
import { api } from '../../lib/transport'
import {
  labels, labLink, lessonLink, ratio, type AuditResult, type BlindCase, type Card, type Graph,
  type Tutorial,
} from './model'
import Bipartite from './Bipartite'
import ClaimFields from './ClaimFields'
import Controls from './Controls'
import Coverage from './Coverage'
import Visibility from './Visibility'
import CoverExercise from './CoverExercise'
import { ProofPanel, Probes, Source } from './Evidence'
import Materials from './Materials'
import { PacketEditor } from './PacketEditor'

const icons = { VERIFIED: CircleCheck, SCOPE_LIMITED: ScanLine, CONTESTED: Scale, INSUFFICIENT: CircleSlash }

function CaseNotes({row: r, cards}: {row: BlindCase; cards: Record<string, Card>}) {
  const d = r.arms.D.score
  return <section className="panel cg-notes" aria-label="盲测判分">
    <div className="cg-h"><h3>独立判分</h3>
      <small>推理完成后才与封存的事实逐项对照</small>
    </div>
    <p>{r.gold.rationale}</p>
    {r.gold.expected === 'refuse' ?
      <p>本题要求拒答。{d.false_positive ? '完整组在证据不足时仍作肯定回答。' : d.passed ? '完整组正确拒答。' :
        '完整组未满足拒答要求。'} 没有预标反证分母。</p>
      : <div className="cg-facts">{d.facts.map((fact, i) => <details key={fact.label}>
        <summary>
          <b>{fact.label}</b>
          {fact.counter && <span>反证</span>}
          <span>{fact.seen_before_hunt ? '原池可见' : fact.seen ? '猎手新增' : '未检到'}</span>
          <span>{fact.expressed ? '主结论命中' : fact.anywhere ? '仅在正文' : '未写出'}</span>
          <span>{fact.cited ? '角标有效' : '无有效角标'}</span>
        </summary>
        {r.gold.facts[i].documents.map(id => <div key={id}>
          <p>{cards[id].paragraphs[0]}</p><Source card={cards[id]}/>
        </div>)}
      </details>)}</div>}
    <Controls row={r}/>
    <Raw label="查看这道题的同稿复核与原始计分" value={{score: d, initial: r.shadow, repeat: r.repeat, gold: r.gold}}/>
  </section>
}

interface CanvasProps {
  graph: Graph
  cards: Record<string, Card>
  report: string
  requested: string
  id: string
  trial?: BlindCase
  example?: string
  selectedProof?: string
}

function Canvas({graph, cards, id, report, requested, trial, example, selectedProof}: CanvasProps) {
  const [focus, setFocus] = useState<{claim: string; proof: string}>()
  const board = useRef<HTMLElement>(null)
  const row = graph.sentences.find(s => s.id === requested) ?? graph.sentences[0]
  const active = trial ? selectedProof ?? '' : focus?.claim === row.id ? focus.proof : ''
  const shown = active || row.refs[0] || graph.edges.find(e => e.claim === row.id)?.evidence
  useEffect(() => {
    // 直接打开选中最后一句的链接时，只移动声明列表内部的滚动条。
    const list = board.current?.querySelector('.cg-claims')
    const button = list?.querySelector('[aria-pressed=true]')
    if (!list || !button) return
    const choice = button.getBoundingClientRect()
    const box = list.getBoundingClientRect()
    if (choice.top < box.top) list.scrollTop += choice.top - box.top - 4
    else if (choice.bottom > box.bottom) list.scrollTop += choice.bottom - box.bottom + 4
  }, [row.id])
  useEffect(() => {
    if (focus?.claim !== row.id) return
    const right = board.current?.querySelector('.cg-check')
    const rect = right?.getBoundingClientRect()
    // 证据端点和覆盖证书在窄屏上可能远离原句，按需带回详情。
    if (right && rect && (rect.bottom < 150 || rect.top > window.innerHeight - 115)) {
      right.scrollIntoView({block: 'start'})
    }
  }, [focus, row.id])
  function pick(claim: string, proof = '') {
    setFocus({claim, proof})
    if (claim !== row.id || (trial && active !== proof)) {
      location.hash = example ? lessonLink(example, claim) : labLink(id, 'audit', claim, proof)
    }
  }
  const score = trial?.arms.D.score
  return <>
    <section ref={board} className="panel cg-board" aria-label="声明级反证审校">
      <div className="cg-dashboard">
        <div className="cg-score">
          <strong>{graph.sentences.length}</strong> 条结论 <i/>
          <strong>{graph.queries.length}</strong> 次反证查询 <i/>
          <strong>{graph.cut.size}</strong> 段最小覆盖
        </div>
        <div className="cg-score">
          {trial?.arms.D.failed ? '草稿有据' : '逐句有据'} <strong>{ratio(graph.precision.grounded, graph.precision.asserted)}</strong>
          {score && <><i/>反证捕获 <strong>{ratio(score.counter_caught, score.counter_total)}</strong></>}
        </div>
      </div>
      <div className="cg-workspace">
        <section className="cg-report">
          <div className="cg-h"><h3><FileCheck2 size={16}/>逐句结论</h3>
            <small>{trial?.arms.D.failed ? '仅保留草稿' : '点击一句查证'}</small>
          </div>
          <div className="cg-claims" role="group" aria-label="选择结论">
            {graph.sentences.map(s => {
              const Icon = icons[s.label]
              const fragile = graph.cut.fragile.includes(s.id)
              return <button key={s.id} className={'cg-claim cg-' + s.label}
                data-id={s.id} aria-pressed={row.id === s.id} onClick={() => pick(s.id)}>
                <span><code>{s.id.toUpperCase()}</code>
                  <b><Icon size={13}/>{labels[s.label]}</b>
                  {fragile && <small title="仅有一组来源，存在单点风险"><ShieldAlert size={12}/>单源</small>}
                </span>
                <span>{s.text}{s.number && <>{'\u2060'}<sup>[{s.number}]</sup></>}</span>
              </button>
            })}
          </div>
          {trial && <ClaimFields row={row} graph={graph} trial={trial.arms.D} focus={active}/>}
        </section>
        <Bipartite graph={graph} selected={row.id} focus={active} pick={pick}/>
        <ProofPanel graph={graph} row={row} focus={active} cards={cards}/>
      </div>
      {trial && shown && <Visibility row={trial} origin={{claim: row.id, proof: shown}}/>}
      <div className="cg-under">
        <Coverage graph={graph} pick={pick}/>
        <Probes graph={graph} row={row} cards={cards}/>
      </div>
      <div className="cg-foot">
        <Raw label="Writer 初稿" value={graph.draft}/>
        <Raw label={trial?.arms.D.failed ? '未交付的审校稿' : '完整报告'} value={report}/>
        <Raw label="声明、边与原文 JSON" value={graph}/>
      </div>
    </section>
    {trial && <CaseNotes row={trial} cards={cards}/>}
  </>
}

export function MeasuredAudit({row, requested, cards, selectedProof}: {
  row: BlindCase; requested: string; cards: Record<string, Card>; selectedProof?: string
}) {
  const trial = row.arms.D
  return <>
    {trial.failed && <div role="status" className="cg-warning"><AlertTriangle size={15}/>
      <span>完整组流程失败，不计通过。{trial.error || trial.score.reason} 下列内容仅用于诊断。</span>
      <a href={labLink(row.id, 'calls')}>复核回包</a></div>}
    {trial.score.false_positive && <div role="status" className="cg-risk">
      <ShieldAlert size={17}/><span><b>应拒仍答</b>　{row.gold.rationale}</span>
    </div>}
    {row.graph ?
      <Canvas graph={row.graph} id={row.id} cards={cards} trial={row} selectedProof={selectedProof}
        requested={requested} report={trial.report}/>
      : <>
        <p className="panel ev-empty">写作审校未完成，没有可展示的图谱。</p>
        <CaseNotes row={row} cards={cards}/>
      </>}
    <Materials row={row} cards={cards}/>
  </>
}

export function TeachingAudit({tutorial, requested, local, example, download}: {
  tutorial: Tutorial; requested: string; local: boolean; example: string
  download: (data: unknown, file: string) => void
}) {
  const options = [...tutorial.scenarios, tutorial.exercise]
  const variant = options.find(s => s.id === example) ?? options[0]
  const cover = variant.id === tutorial.exercise.id
  const packet = cover ? tutorial.exercise.packet : tutorial.packet
  const [input, setInput] = useState(() => JSON.stringify(packet, null, 2))
  const [custom, setCustom] = useState<{result: AuditResult; revision: number}>()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const personal = local && custom && !example
  const selected = personal ? custom.result : variant
  const run = async (research: boolean) => {
    const submittedFrom = location.hash
    setError('')
    setLoading(true)
    try {
      const data = JSON.parse(input)
      if (research) delete data.draft
      const result = await api<AuditResult>(research ? '/claims/research' : '/claims/audit', data)
      if (!result.graph?.sentences?.length) throw new Error('未返回审校结果。')
      setCustom(prev => ({result, revision: (prev?.revision ?? 0) + 1}))
      // 等待本机返回期间，用户可能已经切换到配对结果或另一条声明。
      if (location.hash === submittedFrom) location.hash = labLink('demo')
    } catch (e) {
      setError(e instanceof SyntaxError ? '请检查 JSON 格式。' :
        e instanceof Error && e.message.includes('422') ? '请核对每卡句式、问题、来源、角标和声明总数。' :
        e instanceof Error ? e.message : '审校失败。')
    } finally { setLoading(false) }
  }
  return <>
    <div className="panel cg-lesson">
      <div className="cg-h"><div>
        <h2>{personal ? '本机材料' : '虚构教学例'} · 不计入盲测</h2>
        <p>{selected.question}</p>
      </div>
        <div className="xp-pick">{options.map(s =>
          <button key={s.id} disabled={loading} aria-pressed={selected === s}
            onClick={() => { setCustom(undefined); setError(''); location.hash = lessonLink(s.id) }}>
            {s.title}
          </button>)}</div>
      </div>
      {personal ? <div className="cg-h">
        <small>本机内存运行，刷新后清空。导出的文件包含自己的问题和证据。</small>
        <button className="btn" onClick={() => download(selected, 'claim-audit.json')}>
          <Download size={14}/>导出本机审校结果
        </button>
      </div> : cover ? <CoverExercise graph={selected.graph}/> :
        <small>前四项审校同一份草稿，变更可用资料。最小覆盖练习另用一组虚构记录。</small>}
      {local && <details>
        <summary>用自己的证据卡在本机重算</summary>
        <p>每次只提交下方完整材料。上方教学按钮只切换已保存的示例。两个入口都只发给本机 FastAPI，不调用外部模型。</p>
        <PacketEditor input={input} update={value => { setInput(value); setError('') }} disabled={loading}/>
        <div className="xp-pick">
          <button disabled={loading} onClick={() => run(false)}>审校我的草稿</button>
          <button disabled={loading} onClick={() => run(true)}>忽略草稿，从规划开始</button>
          <button disabled={loading} onClick={() => { setInput(JSON.stringify(packet, null, 2)); setError('') }}>{cover ? '填入覆盖练习' : '填入教学例'}</button>
        </div>
        {error && <p role="alert">{error}</p>}
        {personal && <small>下方是上次成功审校的结果，修改材料后需重新提交。</small>}
      </details>}
    </div>
    <Canvas key={personal ? 'custom' + custom.revision : variant.id} id="demo" cards={{}}
      example={personal ? undefined : variant.id}
      graph={selected.graph} requested={requested} report={selected.report}/>
  </>
}
