import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, ChevronLeft, ChevronRight, ExternalLink, Search, X } from 'lucide-react'
import type { Document, Hit } from '../types'
import type { OpenSource } from './KnowledgeView'

const topics: Record<string, string> = {
  all: '全部', agents: '智能体', rag: 'RAG', chips: '推理芯片',
  ev: '新能源汽车', quantum: '量子计算', simulated: '模拟数据',
}
const pageSize = 10

export function DocumentBrowser({ documents, open }: { documents: Document[]; open: OpenSource }) {
  const [filter, setFilter] = useState('')
  const [topic, setTopic] = useState('all')
  const [page, setPage] = useState(0)
  const words = filter.trim().toLowerCase().split(/\s+/)
  const matches = documents.filter(doc => {
    if (topic !== 'all' && (topic === 'simulated' ? !doc.synthetic : doc.topic !== topic)) return false
    const content = [doc.title, doc.id, doc.source, doc.published_at, ...doc.keywords, ...doc.paragraphs].join(' ').toLowerCase()
    return words.every(word => content.includes(word))
  })
  const pages = Math.ceil(matches.length / pageSize)

  return (
    <section className="panel kb-docs" aria-label="已索引文档">
      <div className="kb-search-area">
        <label className="kb-input">
          <Search size={17} />
          <input type="search" aria-label="筛选文档" placeholder="查找标题、原文、来源或编号"
            value={filter} onChange={e => { setFilter(e.target.value); setPage(0) }} />
        </label>
        <div className="kb-examples">
          {Object.entries(topics).map(([key, title]) => (
            <button key={key} onClick={() => { setTopic(key); setPage(0) }} aria-pressed={topic === key}>{title}</button>
          ))}
        </div>
      </div>
      <div className="kb-doc-row kb-doc-head" aria-hidden="true">
        <span>文档名称</span><span>主题</span><span>来源</span><span>发布日期</span><span>来源权重</span>
      </div>
      {matches.slice(page * pageSize, page * pageSize + pageSize).map(doc => (
        <button key={doc.id} className="kb-doc-row" onClick={() => open(doc)}>
          <span className="kb-doc-title">
            <b>{doc.synthetic && <em>模拟</em>}{doc.title}</b>
            <small>{doc.id} · {doc.paragraphs.length} 段</small>
          </span>
          <span>{topics[doc.topic] ?? doc.topic}</span>
          <span className="kb-publisher">{doc.source}</span>
          <time>{doc.published_at}</time>
          <span className="kb-weight">{doc.authority.toFixed(2)}<ArrowUpRight size={14} /></span>
        </button>
      ))}
      {matches.length === 0 && (
        <div className="kb-empty">没有匹配文档
          <button className="btn" onClick={() => { setFilter(''); setTopic('all'); setPage(0) }}>清除筛选</button>
        </div>
      )}
      <footer className="kb-pagination">
        <span aria-live="polite">共 {matches.length} 份文档</span>
        {pages > 1 && <div>
          <button className="icon-btn" aria-label="上一页" disabled={!page} onClick={() => setPage(p => p - 1)}><ChevronLeft size={16} /></button>
          <span className="mono">{page + 1} / {pages}</span>
          <button className="icon-btn" aria-label="下一页" disabled={page + 1 >= pages} onClick={() => setPage(p => p + 1)}><ChevronRight size={16} /></button>
        </div>}
      </footer>
    </section>
  )
}

export function SourceDialog({ doc, hit, onClose }: { doc: Document; hit?: Hit; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    return () => node.close()
  }, [])

  return (
    <dialog className="panel kb-dialog" ref={dialog} aria-labelledby="kb-source-heading"
      onCancel={onClose} onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div>
        <div className="kb-doc-caption">
          <span>{doc.synthetic && <em>模拟</em>}{doc.id} · {topics[doc.topic] ?? doc.topic}</span>
          <button aria-label="关闭文档" className="icon-btn" onClick={onClose}><X size={18} /></button>
        </div>
        <h2 id="kb-source-heading">{doc.title}</h2>
        <p className="kb-metadata">{doc.source} · {doc.published_at} · 来源权重 {doc.authority.toFixed(2)}</p>
        {doc.synthetic && <p className="kb-warning">这是用于测试证据冲突的虚构记录。</p>}
        {hit && (
          <div className="kb-hit-info">
            <b>片段 {hit.chunk_id}</b>
            <span>BM25 第 {hit.ranks.bm25 ?? '—'} 名 · Vector 第 {hit.ranks.vector ?? '—'} 名 · RRF {hit.rrf.toFixed(5)}</span>
            {hit.matched_terms.length > 0 && <span>匹配词　{hit.matched_terms.join(' · ')}</span>}
          </div>
        )}
        <article>
          {doc.paragraphs.map((text, i) => (
            <p key={i} data-selected={hit?.paragraph === i + 1}>
              <b>P{i + 1}</b><span>{text}</span>
            </p>
          ))}
        </article>
        <div className="kb-keywords">{doc.keywords.map(word => <span key={word}>{word}</span>)}</div>
        {!doc.synthetic && /^https?:\/\//.test(doc.url) && (
          <a className="btn" href={doc.url} target="_blank" rel="noopener noreferrer">查看原始来源<ExternalLink size={15} /></a>
        )}
      </div>
    </dialog>
  )
}
