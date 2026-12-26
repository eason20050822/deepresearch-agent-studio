import { useEffect, useMemo, useState } from 'react'
import { ArrowUpRight, Check, ChevronDown, CircleCheck, CircleX, Search, TriangleAlert, X } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Architecture, CaseResult } from '../types'
import { count, strategies, tiers } from './metrics'

type Tier = CaseResult['tier'] | 'all'
type Group = { strategy: Architecture['id']; result: CaseResult }
const expected = { answer: '回答并核对事实', conflict: '指出来源冲突', abstain: '证据不足时拒答' }
const outcomes = {
  answered: '已作答', abstained: '拒答', conflict: '保留分歧', partial: '部分作答', failed: '执行失败',
}

function Status({passed}: {passed: boolean}) {
  return <span className={passed ? 'ev-good' : 'ev-bad'}>
    {passed ? <CircleCheck size={15} /> : <CircleX size={15} />}
    <span>{passed ? '通过' : '未通过'}</span>
  </span>
}

function Review({items, preferred, showAnswer}: {items: Group[]; preferred: string; showAnswer: boolean}) {
  // 展开时先呈现最有用的差异，优先展示单智能体失败项。
  const [active, setActive] = useState(
    items.find(x => x.strategy === preferred)
    ?? items.find(x => x.strategy === 'react' && !x.result.passed)
    ?? items.find(x => !x.result.passed) ?? items[items.length - 1],
  )
  const r = active.result
  return <div id={'ev-detail-' + r.id} className="ev-review">
    <div className="ev-review-head">
      <div className="ev-segment">
        {items.map(item =>
          <button key={item.strategy} aria-pressed={item.strategy === active.strategy}
            onClick={() => setActive(item)}>
            {strategies[item.strategy].name}
          </button>,
        )}
      </div>
      <span>预期行为　{expected[r.expected]}{r.failures ? ' · 注入 ' + r.failures + ' 次工具故障' : ''}</span>
    </div>
    <div className="ev-review-content">
      <section>
        <h4><Status passed={r.passed} /> {r.category || outcomes[r.outcome]}</h4>
        {r.reason && <p>{r.reason}</p>}
        {r.fix && <p><strong>修复建议　</strong>{r.fix}</p>}
        <p className="ev-usage">
          <span>{r.latency_ms.toFixed(2)} ms</span><span>{count(r.tokens)} Token</span>
          <span>调用工具 {r.tool_calls} 次</span><span>重试 {r.retries} 次</span>
          <span>降级 {r.degraded} 次</span><span>补查 {r.reflections} 轮</span>
        </p>
      </section>
      <section>
        <h4>{r.fact_total ? '关键事实 ' + r.fact_hits + '/' + r.fact_total : '拒答要求'}
          {r.citations_total > 0 && <small>有效引用 {r.citations_valid}/{r.citations_total}</small>}
        </h4>
        {r.facts.length === 0 && <p>题目要求的对象或条件缺乏证据，应明确说明资料不足，避免给出未经核验的数字。</p>}
        {r.facts.map(f => <div key={f.label} className="ev-fact">
          {r.missed.includes(f.label)
            ? <X size={16} color="var(--danger)" aria-label="未命中" />
            : <Check size={16} color="var(--accent)" aria-label="命中" />}
          <span>{f.label}<code>{f.doc_id} · 第 {f.paragraph} 段</code></span>
        </div>)}
        <a className="ev-miss" href={'#/knowledge?q=' + encodeURIComponent(r.question)}>
          对比原题的四路检索 <ArrowUpRight size={14}/>
        </a>
      </section>
    </div>
    <details className="ev-answer" key={active.strategy} open={showAnswer || undefined}>
      <summary>查看{strategies[active.strategy].label}的实际回答</summary>
      <div className="ev-markdown">
        <Markdown remarkPlugins={[remarkGfm]} skipHtml components={{
          a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
          img: () => null,
        }}>{r.report}</Markdown>
        {r.sources.length > 0 && <p>引用片段　{r.sources.map((id, i) =>
          <code key={id}>[{i + 1}] {id}</code>,
        )}</p>}
      </div>
    </details>
  </div>
}

interface Props { architectures: Architecture[]; initialCase: string; initialArch: string }

export default function CaseMatrix({architectures, initialCase, initialArch}: Props) {
  const [tier, setTier] = useState<Tier>('all')
  const [search, setSearch] = useState('')
  const [errorsOnly, setErrorsOnly] = useState(false)
  const [failedIn, setFailedIn] = useState('all')
  const [expanded, setExpanded] = useState(initialCase)
  useEffect(() => {
    if (initialCase) document.getElementById('ev-detail-' + initialCase)?.parentElement?.scrollIntoView()
  }, [initialCase])
  // 题号是稳定标识。切换本地与演示数据、改变用例顺序后仍逐题对应。
  const rows = useMemo(() => architectures[0].cases.map(({id}) =>
    architectures.map(a => ({ strategy: a.id, result: a.cases.find(c => c.id === id)! })),
  ), [architectures])
  const term = search.trim().toLowerCase()
  const visible = rows.filter(items => {
    const r = items[0].result
    return (tier === 'all' || r.tier === tier)
      && (!term || (r.id + ' ' + r.question).toLowerCase().includes(term))
      && (!errorsOnly || items.some(x => !x.result.passed && (failedIn === 'all' || failedIn === x.strategy)))
  })

  return <section className="panel ev-matrix" aria-label="逐题分析">
    <div className="ev-matrix-head">
      <h2>逐题分析 <small aria-live="polite">{visible.length} / {rows.length}</small></h2>
      <label className="ev-search"><Search size={15} aria-hidden />
        <input value={search} onChange={e => setSearch(e.target.value)} placeholder="搜索题号或问题" aria-label="搜索题目" />
      </label>
    </div>
    <div className="ev-filters">
      <div className="ev-segment">
        {[{key: 'all', name: '全部'}, ...tiers].map(t =>
          <button key={t.key} aria-pressed={tier === t.key} onClick={() => setTier(t.key as Tier)}>{t.name}</button>,
        )}
      </div>
      <div className="ev-failure-filter">
        <button aria-pressed={errorsOnly} onClick={() => setErrorsOnly(!errorsOnly)}>
          <TriangleAlert size={14} />仅看失败
        </button>
        {errorsOnly && <select value={failedIn} aria-label="失败架构" onChange={e => setFailedIn(e.target.value)}>
          <option value="all">任意架构</option>
          {architectures.map(a => <option key={a.id} value={a.id}>{strategies[a.id].name}</option>)}
        </select>}
      </div>
    </div>
    <div className="ev-row ev-row-head">
      <span>题号</span><span>研究问题</span>
      {architectures.map(a => <span key={a.id}>{strategies[a.id].name}</span>)}
    </div>
    {visible.map(items => {
      const { id, question } = items[0].result
      const isOpen = expanded === id
      const directLink = id === initialCase && items.some(i => i.strategy === initialArch)
      const preferred = errorsOnly ? failedIn : directLink ? initialArch : 'all'
      return <div className="ev-case" key={id}>
        <button className="ev-row" aria-expanded={isOpen} aria-controls={isOpen ? 'ev-detail-' + id : undefined}
          onClick={() => setExpanded(isOpen ? '' : id)}>
          <code>{id}</code><span className="ev-question">{question}</span>
          {items.map(({ strategy, result }) =>
            <span key={strategy} aria-label={strategies[strategy].name + (result.passed ? '通过' : '未通过')}>
              <Status passed={result.passed} />
            </span>,
          )}
          <ChevronDown size={15} className="ev-chevron" aria-hidden />
        </button>
        {isOpen && <Review items={items} key={preferred} preferred={preferred} showAnswer={directLink && !errorsOnly}/>}
      </div>
    })}
    {!visible.length && <div className="ev-empty">
      当前条件下没有题目。
      <button onClick={() => { setTier('all'); setErrorsOnly(false); setSearch(''); setFailedIn('all') }}>
        清空筛选
      </button>
    </div>}
  </section>
}
