import { useEffect, useState } from 'react'
import { BookOpenText, Braces, LoaderCircle, Search, Settings2 } from 'lucide-react'
import { BrowserIndex } from '../lib/search'
import { api, demo } from '../lib/transport'
import type { Corpus, Document, Hit, Tool } from '../types'
import { DocumentBrowser, SourceDialog } from './Documents'
import Retrieval from './Retrieval'
import Tools from './Tools'
import './knowledge.css'

const views = [
  { title: '检索对比', icon: Search },
  { title: '文档库', icon: BookOpenText },
  { title: 'MCP 工具', icon: Braces },
]

type Library = Pick<Corpus, 'documents' | 'chunks'> & { tools: Tool[]; index?: BrowserIndex }
export type OpenSource = (doc: Document, hit?: Hit) => void

async function loadLibrary(local: boolean): Promise<Library> {
  if (local) {
    const [corpus, { tools }] = await Promise.all([
      api<Pick<Corpus, 'documents' | 'chunks'>>('/corpus'),
      api<{ tools: Tool[] }>('/mcp/tools'),
    ])
    return { ...corpus, tools }
  }
  const [corpus, { tools }] = await Promise.all([
    demo<Corpus>('corpus.json'), demo<{ tools: Tool[] }>('tools.json'),
  ])
  return { ...corpus, tools, index: new BrowserIndex(corpus) }
}

interface Props { local: boolean; onSettings: () => void; initialQuery?: string }

export default function KnowledgeView(props: Props) {
  // 切换运行模式会切换数据源，不能让旧的排名和新的语料混用。
  return <Workspace key={String(props.local) + ':' + props.initialQuery} {...props} />
}

function Workspace({ local, onSettings, initialQuery }: Props) {
  const [section, setSection] = useState(0)
  const [library, setLibrary] = useState<Library>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [source, setSource] = useState<{ doc: Document; hit?: Hit }>()
  const open: OpenSource = (doc, hit) => setSource({ doc, hit })
  const simulated = library?.documents.filter(d => d.synthetic).length ?? 0

  useEffect(() => {
    let active = true
    loadLibrary(local).then(value => {
      if (active) setLibrary(value)
    }).catch(err => { if (active) setError(err.message) })
    return () => { active = false }
  }, [local, retry])

  return (
    <div className="kb-workspace">
      <header className="kb-heading">
        <div>
          <h1 className="page-title">知识库与工具</h1>
          {library && (
            <p className="subtle">
              {library.documents.length - simulated} 篇研究卡 · {simulated} 条模拟记录 · {library.chunks} 个索引片段
            </p>
          )}
        </div>
        <button className="btn" onClick={onSettings}><Settings2 size={16} />API 设置</button>
      </header>
      {error && (
        <div className="panel kb-empty" role="alert">
          {error}
          <button className="btn" onClick={() => { setRetry(n => n + 1); setError('') }}>重新加载</button>
        </div>
      )}
      {!library && !error && <div role="status" className="panel kb-empty"><LoaderCircle className="spin" size={18} />正在加载索引</div>}
      {library && <>
        <nav className="kb-nav" aria-label="知识库视图">
          {views.map(({ title, icon: Icon }, i) => (
            <button key={title} onClick={() => setSection(i)} aria-pressed={section === i}>
              <Icon size={16} />{title}
            </button>
          ))}
        </nav>
        <div hidden={section !== 0}>
          <Retrieval index={library.index} documents={library.documents} open={open} initialQuery={initialQuery} />
        </div>
        <div hidden={section !== 1}><DocumentBrowser documents={library.documents} open={open} /></div>
        <div hidden={section !== 2}><Tools tools={library.tools} local={local} /></div>
      </>}
      {source && <SourceDialog {...source} onClose={() => setSource(undefined)} />}
    </div>
  )
}
