import { useState } from 'react'
import { FileJson, ShieldCheck } from 'lucide-react'
import { CaseNav, Comparison, Raw, Status } from './LabParts'
import { num, seconds } from './experiments'
import type { Arm, RealData, RunRecord } from './experiments'

const titles = {direct: 'Direct · 闭卷', harness: 'Harness · 研究流程', pinned: '宿主直发 · 补查词锁定'}
const short = {direct: 'Direct', harness: 'Harness', pinned: '宿主直发'}
const actions: Record<string, string> = {
  unknown_reference: '编号越界', unsupported_quote: '原句不符', schema: '字段不符',
  invalid_json: 'JSON 无效', truncated: '输出截断', query_drift: '补查词偏离',
  tool_policy: '工具策略违规', retry: '反馈重试', unwrap_fence: '去除代码围栏',
}
const armsOf = (control: boolean): Arm[] => control ? ['direct', 'harness', 'pinned'] : ['direct', 'harness']

function Answer({arm, record: r}: {arm: Arm; record: RunRecord}) {
  const outcome = {
    answered: '作答', failed: '执行失败', partial: '部分作答', conflict: '报告冲突', abstained: '拒答',
  }[r.outcome]
  const reason = r.outcome === 'conflict' && r.score.category === '过度拒答'
    ? '把可回答的问题标为冲突，未满足作答要求。' : r.score.reason
  return <section className="xp-answer">
    <div className="xp-title"><h3>{titles[arm]}</h3><Status pass={r.score.passed}/></div>
    <div className="xp-meta">
      <span>{outcome}</span><span>{r.requests} 次请求</span><span>{num(r.tokens)} Token</span>
      <span>{seconds(r.wall_ms)}</span><span>{r.blocks} 次拦截</span>
    </div>
    {reason && <p className="xp-warn">{r.error || reason}</p>}
    {r.error && <p className="xp-note">{r.report ? '下方是失败时保留的草稿。' : '未交付回答。下方是最后一次模型输出。'}</p>}
    {arm === 'direct'
      ? <p className="xp-output">{r.report || r.calls.at(-1)?.response.choices[0].message.content}</p>
      : <>
        <p className="xp-output">{r.report.split('## 执行摘要')[1]?.split('##')[0].trim() || r.report || r.calls.at(-1)?.response.choices[0].message.content}</p>
        <div className="xp-meta">
          <span>{r.searches.length} 次检索</span><span>{r.refinements.length} 轮补查</span>
          {r.score.citations_total > 0 && <span>有效角标 {r.score.citations_valid}/{r.score.citations_total}</span>}
          {r.chain_supported !== null && <span>双源核验{r.chain_supported ? '通过' : '未通过'}</span>}
        </div>
        <Raw label="状态、检索与 Critic 反馈" value={{
          states: r.states, host_queries: r.host_queries, searches: r.searches, reviews: r.reviews, refinements: r.refinements,
        }}/>
        {r.report && <Raw label={r.error ? '失败时的完整草稿' : '完整交付报告'} value={r.report}/>}
      </>}
  </section>
}

function PairTable({rows}: {rows: RealData['cases']}) {
  const control = !!rows[0].pinned
  const arms = armsOf(control)
  return <details className="xp-raw xp-pairs">
    <summary>展开 12 题的配对判分和拦截数</summary>
    <table className="xp-table" aria-label="真实模型逐题配对">
      <thead><tr><th>题号</th>{arms.map(k => <th key={k}>{short[k]}</th>)}<th>拦截次数</th></tr></thead>
      <tbody>{rows.map(item =>
        <tr key={item.id}>
          <th><a href={'#/eval?lab=real' + (control ? '&control=1' : '') + '&case=' + item.id}
            onClick={() => document.querySelector('.xp-cases')?.scrollIntoView()}>{item.id}</a></th>
          {arms.map(k => <td key={k}><Status pass={item[k]!.score.passed}/></td>)}
          <td>{arms.map(k => item[k]!.blocks).join(' / ')}</td>
        </tr>)}</tbody>
    </table>
    <p>点题号切换下方复核记录。拦截次数按表头顺序排列。</p>
  </details>
}

function CallInspector({row}: {row: RealData['cases'][number]}) {
  const arms = armsOf(!!row.pinned)
  const [arm, setArm] = useState<Arm>(row.pinned ? 'pinned' : 'harness')
  const [index, setIndex] = useState(0)
  const {calls} = row[arm]!
  const c = calls[index]
  const {usage} = c.response
  const next = calls.findIndex((call, i) => i > index && call.blocks.length)
  const first = calls.findIndex(call => call.blocks.length)
  return <section className="xp-inspector">
    <div className="xp-title">
      <h3><FileJson size={16}/>逐次模型调用</h3>
      <div className="xp-pick">
        {arms.map(k => <button key={k} aria-pressed={k === arm} onClick={() => {setArm(k); setIndex(0)}}>
          {short[k]} · {row[k]!.requests}
        </button>)}
      </div>
    </div>
    <div className="xp-choose">
      <select aria-label="选择模型调用" value={index} onChange={ev => setIndex(Number(ev.target.value))}>
        {calls.map((call, i) => <option key={call.response.id} value={i}>
          {String(i + 1).padStart(2, '0')} · {call.role}{call.attempt === 2 ? ' · 重试' : ''}
          {call.blocks.length ? ' · 拦截 ' + call.blocks.length : ''}
        </option>)}
      </select>
      {first !== -1 && <button className="btn" disabled={next < 0 && first === index}
        onClick={() => setIndex(next < 0 ? first : next)}>
        <ShieldCheck size={15}/>{next < 0 ? '首个拦截' : '下一个拦截'}
      </button>}
      <div className="xp-meta"><span>输入 {num(usage.prompt_tokens)}</span><span>输出 {num(usage.completion_tokens)}</span>
        <span>{seconds(c.wall_ms)}</span></div>
    </div>
    {c.blocks.map((b, i) => <p key={i} className="xp-warn">{actions[b.code] ?? b.code} · {b.detail}</p>)}
    {c.repairs.length > 0 && <p className="xp-note">修正动作　{c.repairs.map(key => actions[key] ?? key).join(' / ')}</p>}
    <div className="xp-call">
      <section><h4>原始输入</h4><pre>{c.request.messages.map(m => m.role + '\n' + m.content).join('\n\n')}</pre></section>
      <section><h4>模型原始输出</h4><pre>{c.response.choices[0].message.content}</pre></section>
    </div>
    <Raw label="完整请求、回包与宿主处理" value={c}/>
  </section>
}

export default function RealLab({data, caseId}: {data: RealData; caseId: string}) {
  const row = data.cases.find(c => c.id === caseId) ?? data.cases[0]
  const {direct, harness, pinned} = data.summary
  const arms = armsOf(!!pinned)
  const largest = Math.max(...arms.map(k => data.summary[k]!.mean_tokens))
  return <>
    <Comparison title={pinned ? '原 Harness → 宿主直发' : 'Direct → Harness'}
      before={pinned ? harness : direct} after={pinned ?? harness} pair={data.summary}>
      <table className="xp-table" aria-label="真实模型配对结果">
        <thead><tr>
          <th>比较组</th>{Object.keys(direct.strata).map(k => <th key={k}>{k}</th>)}<th>总通过</th>
        </tr></thead>
        <tbody>{arms.map(k => {
          const r = data.summary[k]!
          return <tr key={k} className={r === (pinned ?? harness) ? 'xp-em' : ''}>
            <th>{short[k]}</th>
            {Object.entries(r.strata).map(([label, value]) => <td key={label}>{value}/4</td>)}
            <td>{r.passed}/{r.total}</td>
          </tr>
        })}</tbody>
      </table>
      <p className="xp-note">Qwen2.5-Coder 7B Instruct · Q4_K_M · {data.server.device} · {data.started_at.slice(0, 10)} UTC</p>
      <p className="xp-note">{pinned
        ? '同题诊断复测，已知补查词由宿主直接发给工具。双源通过 ' + harness.chain_supported + '/4 → ' + pinned.chain_supported + '/4。'
        : '闭卷与带检索的完整系统调用预算不同。直连无需库内引用，二跳双源核验另计 ' + harness.chain_supported + '/4。'}</p>
    </Comparison>
    <section className="panel xp-cost">
      <div className="xp-title">
        <h2>调用与校验成本</h2>
        <span className="xp-note">墙钟含排队与工具执行，Token 含失败重试。{pinned
          ? '请在同批次内比较耗时。'
          : '首批与其他推理任务共享显卡。'}</span>
      </div>
      <div className={pinned ? 'xp-grid xp-three' : 'xp-grid'}>
        {arms.map(k => {
          const g = data.summary[k]!
          return <section key={k}>
            <h3>{titles[k]}</h3>
            <div className="xp-meter"><i style={{width: (100 * g.mean_tokens / largest) + '%'}}/></div>
            <div className="xp-meta"><b>{num(g.mean_tokens)} Token / 题</b><b>{seconds(g.mean_ms)} / 题</b>
              <span>共 {g.requests} 次请求</span></div>
            <p className="xp-note">拦截 {g.blocks} 次 · 去围栏 {g.fences} 次 · 重试 {g.retries} 次（含格式重试 {g.format_retries} 次）</p>
          </section>
        })}
      </div>
      <PairTable rows={data.cases}/>
      <Raw label="模型权重 SHA-256、推理参数与完整汇总" value={{model: data.model, server: data.server, summary: data.summary}}/>
    </section>
    <section className="panel xp-cases">
      <CaseNav lab="real" rows={data.cases} selected={row} control={!!pinned}/>
      <div className={pinned ? 'xp-grid xp-three' : 'xp-grid'}>
        {arms.map(k => <Answer key={k} arm={k} record={row[k]!}/>)}
      </div>
      <CallInspector key={row.id} row={row}/>
    </section>
    <p className="xp-note">本页只读回放已完成的本机推理，不会启动模型。A01 与 A02 使用模拟冲突资料，A04 与 A06 考察拒答。
      拦截按被拒绝的动作、编号或语句计数，单个回包可触发多次。词组命中不等于语义完全正确。</p>
  </>
}
