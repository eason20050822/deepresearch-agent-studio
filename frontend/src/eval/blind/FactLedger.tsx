import { useState } from 'react'
import { ListChecks } from 'lucide-react'
import {
  arms, firstStage, labLink, reference, titleFor, type BlindCase, type BlindData, type Review,
} from './model'

const stages = ['首轮', '补查', '反查', '未见']
const labels = {counter: '预标反证', all: '全部必要事实', changed: 'C、D 交付不同', missed: 'D 未交付'}
type Filter = keyof typeof labels

function status(run: Review, index: number) {
  const f = run.score.facts[index]
  if (run.failed) return '停'
  if (f.expressed) return f.cited ? '交付' : '缺引'
  if (f.anywhere) return '正文'
  return f.seen ? '漏写' : '未见'
}

function facts(row: BlindCase) {
  const d = row.arms.D
  return d.score.facts.map((fact, index) => {
    const matches = (id: string) => fact.matching_chunks.includes(id)
    const search = d.searches.find(q => q.ok && q.hits.some(matches))
    const ref = search?.hits.find(matches)
    const rank = ref && search ? search.hits.indexOf(ref) + 1 : 0
    const claim = row.graph?.sentences.find(s => s.refs.some(matches))
    const outcomes = [...arms.map(a => row.arms[a]), row.shadow, row.repeat].map(t => status(t, index))
    return {
      key: row.id + '-' + index, id: row.id, question: row.question, fact, ref, rank,
      outcomes, stage: search ? firstStage(search) : 3,
      link: labLink(row.id, 'audit', claim?.id),
    }
  })
}

/** 逐行展开冻结的事实判分，不用终稿的可信标签回填，也不按段落数加权。 */
export default function FactLedger({data, expanded}: {data: BlindData; expanded: boolean}) {
  const [filter, setFilter] = useState<Filter>('counter')
  const rows = data.cases.flatMap(facts)
  const chosen = rows.filter(r => filter === 'counter' ? r.fact.counter :
    filter === 'missed' ? r.outcomes[3] !== '交付' : filter === 'changed'
      ? (r.outcomes[2] === '交付') !== (r.outcomes[3] === '交付') : true)
  const passed = chosen.filter(r => r.outcomes[3] === '交付').length
  const novel = chosen.filter(r => r.stage === 2 && r.outcomes[3] === '交付').length
  return <details className="panel cg-ledger" open={expanded}>
    <summary><ListChecks size={17}/>从第一次命中到写入结论
      <span>{rows.length} 条必要事实 · {data.summary.arms.D.metrics.catch.count} 条预标反证</span>
    </summary>
    <div className="cg-h">
      <div className="xp-pick" role="group" aria-label="按交付情况筛选事实">
        {(Object.keys(labels) as Filter[]).map(k => <button key={k} aria-pressed={filter === k}
          onClick={() => setFilter(k)}>{labels[k]}</button>)}
      </div>
      <small role="status">选中 {chosen.length} 条 · D 交付 {passed} 条 · 其中反查新增 {novel} 条</small>
    </div>
    <div className="cg-stages" role="group" aria-label="D 组首次出现阶段">
      {stages.map((name, i) => <span key={name}><b>{chosen.filter(r => r.stage === i).length}</b>
        {name}{i === 3 ? '' : '首见'}
      </span>)}
    </div>
    <p className="cg-hint">点事实名称可追到相关结论或失败记录。左列展示 D 组最早命中阶段及一条工具记录。同轮按查询词排序，无法判断并发返回顺序。
      每项只计一次，应拒答的题不设必要事实。S、R 复用 D 初稿。</p>
    <p className="cg-hint">交付表示主答案写出且引用正确。正文表示只在其他位置提到。漏写表示拿到材料却没有写入报告。
      缺引表示写出但缺少该事实的有效角标，未见表示未召回且未写出，停表示流程失败。
      任务准确率看事实内容和行为，引用另行核对。切换筛选可看到非反证事实的变化。</p>
    <table aria-label="逐条事实的可见性和交付情况">
      <thead><tr><th>事实 · D 首见</th>{[...arms, 'S','R'].map(a => <th key={a}>{a}</th>)}</tr></thead>
      <tbody>{chosen.map(r => <tr key={r.key}>
        <th scope="row">
          <a href={r.link} title={r.question}>
            <b>{r.id} · {r.fact.label}</b>
            <small>{stages[r.stage]}{r.ref && ' · ' + titleFor(reference(r.ref)) + ' 第 ' + r.rank + ' 位'}</small>
          </a>
        </th>
        {r.outcomes.map((outcome, i) => <td key={i} data-outcome={outcome}>{outcome}</td>)}
      </tr>)}</tbody>
    </table>
    {!chosen.length && <p className="cg-hint">这组筛选没有对应事实。</p>}
  </details>
}
