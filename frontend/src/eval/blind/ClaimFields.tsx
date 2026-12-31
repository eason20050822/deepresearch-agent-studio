import { FileSearch } from 'lucide-react'
import {
  firstStage, quantity, reference, relations, titleFor, type Graph, type Sentence, type Trial,
} from './model'

/** 档案按阶段、轮次、查询词和检索模式排序。同一轮只有示例序号，没有并发先后。 */
function FirstHit({trial, proof}: {trial: Trial; proof: string}) {
  const matches = trial.searches.flatMap((s, i) =>
    s.ok && s.hits.includes(proof) ? [{s, number: i + 1, rank: s.hits.indexOf(proof) + 1}] : [])
  if (!matches.length) return null
  const {s, number, rank} = matches[0]
  const stage = ['研究首轮', '定向补查', '反证检索'][firstStage(s)]
  return <div className="cg-origin">
    <span><FileSearch size={14}/> {titleFor(reference(proof))} 首次命中阶段</span>
    <p>{stage} · 工具记录 #{number} · 第 {rank} 位</p>
    <blockquote>{s.query}</blockquote>
    <small>{s.mode} · top {s.top_k} · 共 {matches.length} 次命中此段</small>
    <small>同轮按查询词排序，编号仅用来定位归档。</small>
  </div>
}

export default function ClaimFields({row, graph, focus, trial}: {
  row: Sentence; graph: Graph; focus: string; trial: Trial
}) {
  const a = row.atom
  if (!a) return null
  const proof = focus || row.refs[0]
  const link = graph.edges.find(e => e.claim === row.id && e.evidence === proof)
  const title = row.id.toUpperCase() + ' · ' + (row.label === 'INSUFFICIENT' ? '待核问题' : '声明四元组')
  const fields = <>
    <dl>
      <dt>主体</dt><dd>{a.subject}</dd>
      <dt>观测期</dt><dd>{a.period}</dd>
      <dt>断言</dt><dd>{a.metric} · {row.label === 'INSUFFICIENT' ? '无法确认' : quantity(a)}</dd>
      <dt>口径</dt><dd>{a.scope}</dd>
    </dl>
    {proof && link && <>
      <p>当前原段 <b>{titleFor(reference(proof))}</b> · {relations[link.relation]}</p>
      <FirstHit trial={trial} proof={proof}/>
    </>}
  </>
  // 结论较多时让用户先看到全部可选项。键盘操作和小屏也可以展开细节。
  return graph.sentences.length > 2
    ? <details className="cg-fields"><summary>{title}与检索记录</summary>{fields}</details>
    : <section aria-label="拆解声明" className="cg-fields"><h4>{title}</h4>{fields}</section>
}
