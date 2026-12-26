import { useState } from 'react'
import { ArrowUpRight } from 'lucide-react'
import type { Benchmark } from '../types'
import { count, percent, strategies } from './metrics'

const names = {bm25:'BM25', vector:'Vector', rrf:'RRF', hybrid:'Hybrid'}
const colors = {bm25:'var(--blue)', vector:'var(--purple)', rrf:'var(--amber)', hybrid:'var(--accent)'}

export default function Diagnostics({data}: {data: Benchmark}) {
  const [cutoff, setCutoff] = useState<1 | 3 | 5>(5)
  const {retrieval: r, refinement: pair, evidence} = data
  const misses = r.ranking.flatMap(row => row.misses.map(m => ({...m, mode: row.mode})))
  const changed = pair.gained.length + pair.lost.length
  return <div className="panel ev-diagnostics" id="ev-diagnostics">
    <section aria-label="原题检索召回">
      <div className="ev-plot-head">
        <h2>原题检索召回</h2>
        <div className="ev-segment">
          {([1, 3, 5] as const).map(k => <button key={k} aria-pressed={cutoff === k}
            onClick={() => setCutoff(k)}>Top {k}</button>)}
        </div>
      </div>
      <p>直接检索 {r.questions} 道有来源标注的原题，按题去重后共 {r.targets} 个目标段落。</p>
      <div className="ev-ranking" aria-live="polite">
        {r.ranking.map(({mode, hits}) => {
          const ratio = hits[cutoff] / r.targets
          return <div key={mode}>
            <b>{names[mode]}</b>
            <span><i style={{background:colors[mode], width:percent(ratio)}}/></span>
            <code>{hits[cutoff]}/{r.targets}</code>
            <strong>{percent(ratio)}</strong>
          </div>
        })}
      </div>
      {misses.map(m => {
        const item = data.architectures[0].cases.find(c => c.id === m.id)
        if (!item) return null
        return <a key={m.mode + m.id} className="ev-miss" href={'#/knowledge?q=' + encodeURIComponent(item.question)}>
          {m.id} · {names[m.mode]} 前五名遗漏 {m.missing.join('、')}，复查 <ArrowUpRight size={14}/>
        </a>
      })}
    </section>
    <section aria-label="补查消融">
      <h2>保留核查，关闭补查</h2>
      <p>额外执行 {pair.total} 次配对实验。只调整反思轮次上限，保留相同的故障注入和重试策略。</p>
      <table aria-label="补查前后配对实验">
        <thead><tr><th>补查</th><th>通过题数</th><th>平均 Token</th><th>工具总次数</th></tr></thead>
        <tbody>
          {(['disabled','default'] as const).map(key => {
            const row = pair[key]
            return <tr key={key}>
              <th>{key === 'disabled' ? '关闭' : '开启'}</th>
              <td>{row.passed}/{pair.total}</td><td>{count(row.tokens)}</td><td>{row.tools}</td>
            </tr>
          })}
        </tbody>
      </table>
      <p>{changed === 0 ? '两种设置逐题通过情况一致。本轮没有观察到补查带来的得分增益。'
        : '开启后新增通过 ' + pair.gained.length + ' 题，新增失败 ' + pair.lost.length + ' 题。'}</p>
    </section>
    {evidence && <section aria-label="成稿来源顺序" className="ev-evidence">
      <div>
        <h2>关键证据排在第几条？</h2>
        <p>每题先查 [1] 和 [2]，再查全部来源。目标段落只计一次。点击题号查看多智能体原答。</p>
        <div className="ev-position-links">
          {evidence.multi.misses.map(item =>
            <a className="ev-miss" key={item.id + item.target}
              href={'#/eval?case=' + encodeURIComponent(item.id) + '&arch=multi'}>
              {item.id} · {item.target} {item.position ? '在第 ' + item.position + ' 条' : '未引用'} <ArrowUpRight size={14}/>
            </a>,
          )}
        </div>
      </div>
      <table aria-label="标注段落在成稿中的位置">
        <thead><tr><th>架构</th><th>前两条覆盖</th><th>全部覆盖</th><th>引用段落数</th></tr></thead>
        <tbody>
          {(['react', 'multi'] as const).map(key => {
            const row = evidence[key]
            return <tr key={key}>
              <th>{strategies[key].name}</th>
              <td>{row.first_two}/{row.targets}</td><td>{row.found}/{row.targets}</td><td>{row.cited}</td>
            </tr>
          })}
        </tbody>
      </table>
    </section>}
  </div>
}
