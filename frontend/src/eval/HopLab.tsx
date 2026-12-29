import { useState } from 'react'
import { ArrowUpRight, BookOpen, Crosshair, FileSearch } from 'lucide-react'
import { CaseNav, Comparison, Raw, Status } from './LabParts'
import { hopArms, num, signed } from './experiments'
import type { HopArm, HopData } from './experiments'

const names = {
  react: 'Single-ReAct', no_refine: '关闭补查', full: '定向补查', repeat: '重搜原题',
}
const modes: Record<string, string> = { bm25: 'BM25', vector: '向量', rrf: 'RRF', hybrid: '混合重排' }

export default function HopLab({ data, caseId }: { data: HopData; caseId: string }) {
  const [arm, setArm] = useState<HopArm>('full')
  const {groups, delta} = data.summary
  const row = data.cases.find(c => c.id === caseId) ?? data.cases[0]
  const trial = row.arms[arm]
  const rounds = row.arms.full
  const {sources: [link, finding]} = row
  const routes = Object.values(row.routes)
  return <>
    <Comparison title="关闭补查 → 定向补查" before={groups.no_refine} after={groups.full} pair={delta}>
      <table aria-label="四组二跳实验" className="xp-table">
        <thead><tr><th>实验组</th><th>双源通过</th><th>检索总数</th><th>Token / 题</th><th>ms / 题</th></tr></thead>
        <tbody>{hopArms.map(id => {
          const g = groups[id]
          return <tr key={id} className={id === 'full' ? 'xp-em' : ''}>
            <th title={g.name}>{names[id]}</th><td>{g.passed}/{g.total}</td>
            <td>{g.searches}</td><td>{num(g.tokens)}</td><td>{g.latency_ms.toFixed(3)}</td>
          </tr>
        })}</tbody>
      </table>
      <p className="xp-note">定向补查相对关闭补查，每题 {signed(delta.tokens)} 估算 Token，{delta.latency_ms > 0 ? '+' : ''}{delta.latency_ms.toFixed(3)} ms。
        每题轮换 {data.timing_repeats} 次，取中位数再平均。</p>
    </Comparison>
    <section className="panel xp-cases">
      <CaseNav lab="hop" rows={data.cases} selected={row}/>
      <div className="xp-chain">
        <section>
          <h4><BookOpen size={17}/>首轮 · 项目书目</h4>
          <p>{link.text}</p>
          <a href={link.url} target="_blank" rel="noreferrer">{link.source}<ArrowUpRight size={14}/></a>
        </section>
        <section>
          <h4><Crosshair size={17}/>Critic · 定位缺口</h4>
          <p>{rounds.reviews[0].feedback[0]?.reason}</p>
          <code>Refine → {rounds.refinements[0]?.join(' / ')}</code>
        </section>
        <section>
          <h4><FileSearch size={17}/>补查 · 定量结果</h4>
          <p>{finding.text}</p>
          <a href={finding.url} target="_blank" rel="noreferrer">{finding.source}<ArrowUpRight size={14}/></a>
        </section>
      </div>
      <div className="xp-grid">
        <section>
          <h3>首轮能否搜到目标摘要？</h3>
          <p className="xp-note">同一索引开放全部 {data.corpus_size} 段。原题命中目标的通道有 {routes.filter(r => r.target_rank !== null).length}/{routes.length} 个。</p>
          <table className="xp-table" aria-label="首轮泄漏审计">
            <thead><tr><th>通道</th><th>正分候选</th><th>书目排名</th><th>目标排名</th><th>补查后</th></tr></thead>
            <tbody>{Object.entries(row.routes).map(([mode, r]) =>
              <tr key={mode}><th>{modes[mode]}</th><td>{r.candidates}</td><td>#{r.source_rank}</td>
                <td>{r.target_rank ?? '未召回'}</td><td className="xp-em">#{r.followup_rank}</td></tr>)}</tbody>
          </table>
        </section>
        <section>
          <h3>对照检索与交付</h3>
          <div className="xp-pick">{hopArms.map(id =>
            <button key={id} aria-pressed={id === arm} onClick={() => setArm(id)}>{names[id]}</button>)}
          </div>
          <div className="xp-meta"><Status pass={trial.passed}/><span>事实 {trial.fact_hits}/2</span>
            <span>{trial.searches.length} 次检索</span><span>{num(trial.tokens)} 估算 Token</span></div>
          {trial.reason && <p className="xp-note">{trial.reason}</p>}
          <Raw label="实际查询与返回片段" value={trial.searches}/>
          <Raw label="评审与反馈" value={trial.reviews}/>
          <Raw label="交付报告原文" value={trial.report}/>
        </section>
      </div>
    </section>
    <p className="xp-note">12 道追溯题刻意隔离原题与结果段的检索词，考察证据连接。原 30 题关闭补查也能全部通过。
      重搜原题组与定向补查组使用相同检索次数和模式。来源链接需联网，原文摘编与完整记录已包含在本页。</p>
  </>
}
