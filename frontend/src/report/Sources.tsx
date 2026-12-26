import { useEffect, useRef } from 'react'
import { ArrowUpRight, BookOpenText, ChevronLeft, ChevronRight, FileSearch, X } from 'lucide-react'
import type { Citation } from '../types'

function sourceType(citation: Citation) {
  return citation.synthetic ? '模拟记录' : citation.topic === 'web' ? '网页摘要' : '本地研究卡'
}

/** 外链只使用证据对象给出的 HTTP(S) 地址，忽略模型正文里的任意链接。 */
function publicLink(citation: Citation) {
  if (!citation.url || citation.synthetic) return null
  try {
    const url = new URL(citation.url)
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url : null
  } catch { return null }
}

interface SourceProps {
  citations: Citation[]
  onSelect: (number: number) => void
}

export function SourceList({ citations, onSelect }: SourceProps) {
  return <div className="rp-source-list">
    <div className="rp-source-count">
      <FileSearch size={16} />
      {new Set(citations.map(c => c.doc_id)).size} 份资料，共 {citations.length} 个引用片段
    </div>
    {citations.map(c => (
      <button className="rp-source-row" key={c.number} onClick={() => onSelect(c.number)}>
        <span className="rp-ref">[{c.number}]</span>
        <span className="rp-source-info">
          <strong>{c.title}</strong>
          <span>{sourceType(c)} · {c.source} · {c.published_at} · 第 {c.paragraph} 段</span>
          <span className="rp-excerpt">{c.text}</span>
        </span>
        <ChevronRight size={17}/>
      </button>
    ))}
  </div>
}

interface DialogProps extends SourceProps {
  current: number
  onClose: () => void
}

export function SourceDialog({ citations, current, onSelect, onClose }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null)
  const position = citations.findIndex(c => c.number === current)
  const citation = citations[position]
  const url = publicLink(citation)

  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])

  const move = (step: number) => {
    const target = citations[position + step]
    if (target) onSelect(target.number)
  }

  return <dialog className="rp-dialog" ref={ref} aria-label="引用溯源"
    onClick={e => { if (e.target === e.currentTarget) onClose() }}
    onCancel={e => { e.preventDefault(); onClose() }}
    onKeyDown={e => {
      if (e.key === 'ArrowLeft') move(-1)
      if (e.key === 'ArrowRight') move(1)
    }}>
    <div className="rp-dialog-content">
      <header>
        <span className="rp-dialog-label"><BookOpenText size={17}/>引用溯源</span>
        <button aria-label="关闭引用" className="icon-btn" onClick={onClose}><X size={18}/></button>
      </header>
      <div className="rp-dialog-main" key={current} aria-live="polite">
        <h3><span className="rp-ref">[{current}]</span> {citation.title}</h3>
        <p className="rp-source-byline">
          <span className={citation.synthetic ? 'rp-simulated' : ''}>{sourceType(citation)}</span>
          <span>{citation.source}</span>
          <time>{citation.published_at}</time>
        </p>
        <blockquote>{citation.text}</blockquote>
        <p className="rp-source-location">
          第 {citation.paragraph} 段 <code>{citation.chunk_id}</code>
        </p>
        {citation.synthetic && <p className="rp-simulation-note">仅用于复现冲突核查，数值为教学模拟数据。</p>}
        {url && <a className="rp-original" href={url.href} title={url.href} target="_blank" rel="noreferrer noopener">
          <span>查看原始来源</span><ArrowUpRight size={15}/><span>{url.host}</span>
        </a>}
        <details className="rp-provenance">
          <summary>检索详情</summary>
          <dl>
            <dt>文档编号</dt><dd>{citation.doc_id}</dd>
            {url && <><dt>来源网址</dt><dd>{url.href}</dd></>}
            {citation.topic !== 'web' && <>
              <dt>BM25 得分</dt><dd>{citation.bm25.toFixed(4)}</dd>
              <dt>向量相似度</dt><dd>{citation.vector.toFixed(4)}</dd>
              <dt>RRF 得分</dt><dd>{citation.rrf.toFixed(6)}</dd>
            </>}
          </dl>
        </details>
      </div>
      <footer>
        <button className="btn" disabled={position === 0} onClick={() => move(-1)}>
          <ChevronLeft size={15}/>上一条
        </button>
        <span>{position + 1} / {citations.length}</span>
        <button className="btn" disabled={position + 1 === citations.length} onClick={() => move(1)}>
          下一条<ChevronRight size={15}/>
        </button>
      </footer>
    </div>
  </dialog>
}
