import { useEffect, useState } from 'react'
import { ArrowUpRight, Check, LoaderCircle, Search } from 'lucide-react'
import type { BrowserIndex } from '../lib/search'
import { api } from '../lib/transport'
import type { Document, Hit, SearchMode } from '../types'
import type { OpenSource } from './KnowledgeView'

const methods = [
  { key: 'bm25', name: 'BM25', hint: '词频与文档长度' },
  { key: 'vector', name: 'Vector', hint: 'TF-IDF 与同义词余弦' },
  { key: 'rrf', name: 'RRF', hint: '双路排名融合 · k = 60' },
  { key: 'hybrid', name: 'Hybrid', hint: '综合相关性与来源权重' },
] as const

const samples = ['混合检索如何提升召回率', 'EV battery', '人工审批与工具调用', '星浦芯片吞吐量']
interface Props { index?: BrowserIndex; documents: Document[]; open: OpenSource; initialQuery?: string }

export default function Retrieval({ index, documents, open, initialQuery }: Props) {
  const [input, setInput] = useState(initialQuery || samples[0])
  const [request, setRequest] = useState({ query: initialQuery || samples[0], count: 5 })
  const [result, setResult] = useState<Map<SearchMode, Hit[]>>()
  const [highlight, setHighlight] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    const { query, count } = request
    // 公开站点在浏览器运行检索；连接本机之后，四个结果列都来自同一后端。
    async function compare(key: SearchMode) {
      const params = new URLSearchParams({ q: query, mode: key, top_k: String(count) })
      const hits = index ? index.search(query, count, key) : await api<Hit[]>('/search?' + params)
      return [key, hits] as const
    }
    Promise.all(methods.map(m => compare(m.key))).then(entries => {
      if (active) setResult(new Map(entries))
    }).catch(err => { if (active) setError(err.message) })
    return () => { active = false }
  }, [index, request])

  function search(query: string, count = request.count) {
    if (!query.trim()) return
    setInput(query)
    setError('')
    setHighlight('')
    setResult(undefined)
    setRequest({ query: query.trim(), count })
  }

  return (
    <section className="panel kb-compare" aria-label="四种检索结果">
      <div className="kb-search-area">
        <form className="kb-form" onSubmit={e => { e.preventDefault(); search(input) }}>
          <label className="kb-input">
            <Search size={18} />
            <input type="search" aria-label="检索词" maxLength={600} value={input}
              placeholder="输入主题、关键词或完整问题" onChange={e => setInput(e.target.value)} />
          </label>
          <select className="kb-count" aria-label="每列结果数" value={request.count}
            onChange={e => search(input.trim() || request.query, Number(e.target.value))}>
            {[3, 5, 8].map(count => <option key={count} value={count}>Top {count}</option>)}
          </select>
          <button className="btn primary" disabled={!input.trim()}>开始检索</button>
        </form>
        <div className="kb-examples">
          <span>试一试</span>
          {samples.map(query => (
            <button key={query} onClick={() => search(query)} aria-pressed={query === request.query}>{query}</button>
          ))}
        </div>
      </div>
      {error && <div className="kb-empty" role="alert">{error}</div>}
      {!result && !error && <div className="kb-empty" role="status"><LoaderCircle className="spin" size={18} />正在检索</div>}
      {result && <>
        <div className="kb-compare-note" role="status">
          <span><Check size={14} />{index ? '浏览器计算' : '本机 API'} · {request.query}</span>
          <span>分数仅在同一列内可比。选择结果查看命中段落。</span>
        </div>
        <div className="kb-rankings">
          {methods.map(({ key, name, hint }) => {
            const hits = result.get(key) ?? []
            return (
              <section className={'kb-lane kb-' + key} key={key}>
                <header>
                  <h2><span className="dot" />{name}</h2>
                  <p>{hint}</p>
                </header>
                {hits.length === 0 && <div className="kb-empty">无匹配片段</div>}
                <ol>
                  {hits.map((hit, rank) => {
                    const doc = documents.find(d => d.id === hit.doc_id)
                    return (
                      <li key={hit.chunk_id}>
                        <button className="kb-hit" data-match={highlight === hit.chunk_id}
                          onMouseEnter={() => setHighlight(hit.chunk_id)} onMouseLeave={() => setHighlight('')}
                          onFocus={() => setHighlight(hit.chunk_id)} onBlur={() => setHighlight('')}
                          disabled={!doc} onClick={() => doc && open(doc, hit)}>
                          <span className="kb-hit-top">
                            <b>{String(rank + 1).padStart(2, '0')}</b>
                            <span>{hit.doc_id} · P{hit.paragraph}</span>
                            <strong title={String(hit.score)}>{hit.score.toFixed(key === 'bm25' ? 2 : 4)}</strong>
                          </span>
                          <span className="kb-hit-title">
                            {hit.synthetic && <em>模拟</em>}{hit.title} <ArrowUpRight size={13} />
                          </span>
                        </button>
                      </li>
                    )
                  })}
                </ol>
              </section>
            )
          })}
        </div>
      </>}
    </section>
  )
}
