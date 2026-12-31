import { BookMarked, CircleHelp, ExternalLink, ScanSearch } from 'lucide-react'
import { useEffect, useRef } from 'react'
import {
  directions, quantity, reference, relations, titleFor,
  type Atom, type Card, type Edge, type Graph, type Sentence,
} from './model'

function same(a: Atom, b: Atom) {
  return a.subject === b.subject && a.metric === b.metric && a.period === b.period &&
    a.scope === b.scope && a.value === b.value && a.unit === b.unit
}

/** 保留原段，标出这条边所指的读数。同一句可以有多项指标。 */
export function Highlight({text, atom}: {text: string; atom: Atom}) {
  const value = atom.value
  const start = text.indexOf(value, text.lastIndexOf(atom.metric) + atom.metric.length)
  const i = start < 0 ? text.lastIndexOf(value) : start
  if (i < 0) return <>{text}</>
  const rest = text.slice(i + value.length)
  const unit = atom.unit && rest.trimStart().startsWith(atom.unit)
    ? rest.length - rest.trimStart().length + atom.unit.length : 0
  return <>{text.slice(0, i)}<mark>{value}{rest.slice(0, unit)}</mark>{rest.slice(unit)}</>
}

function Change({graph, row}: {graph: Graph; row: Sentence}) {
  const drafts = graph.drafts.filter(d => row.before.includes(d.id))
  const own = drafts.find(d => row.atom && same(d.atom, row.atom))
  const newAtom = row.label !== 'INSUFFICIENT' && row.atom
  const replaced = drafts.find(d => d.writer_refs.length && !graph.sentences.some(s =>
    s.label !== 'INSUFFICIENT' && s.atom && same(s.atom, d.atom)))
  const first = replaced ?? own ?? drafts[0]
  const revised = !own || !!replaced || !newAtom || own.restored
  const names = ['主体', '观测期', '范围', '断言']
  const tokens = (a: Atom) => [a.subject, a.period, a.scope, a.metric + ' · ' + quantity(a)]
  const from = first && tokens(first.atom)
  const to = newAtom ? tokens(newAtom) : null
  return <div className={'cg-diff cg-' + row.label}>
    <div className="cg-diff-cap">
      <b>{!newAtom ? '拒绝子结论' : own?.restored ? '恢复漏项' : revised ? '改写对照' :
        row.label === 'CONTESTED' ? '并列保留' : row.label === 'SCOPE_LIMITED' ? '保留条件' : '原句保留'}</b>
      <span>{row.reason}</span>
    </div>
    {first && (replaced || !own || !newAtom) && <div className="cg-changes">
      {to ? names.map((key, i) => from[i] !== to[i] && <div key={key}>
        <small>{key}</small><del>{from[i]}</del> → <ins>{to[i]}</ins>
      </div>) : row.atom && <div><small>原稿</small><del>{first.quote}</del></div>}
    </div>}
    <div className="cg-new"><small>终稿</small>{row.text}</div>
    {drafts.length > 0 && <details>
      <summary>核对审校前的 {drafts.length} 条候选</summary>
      {drafts.map(d => <p key={d.id}><b>{d.id.toUpperCase()}</b> {d.quote}
        {d.restored && '（审核已接受，初稿遗漏）'}
        {!d.restored && !d.writer_refs.length && '（未获有效角标）'}
      </p>)}
    </details>}
  </div>
}

export function Source({card}: {card: Card}) {
  const src = card.citation
  return <div className="cg-source">
    <span>{card.source} · {card.published_at}</span>
    <span>{src.locator}</span>
    <span>原文定位词 <b>{src.anchor}</b></span>
    <a href={card.url} target="_blank" rel="noreferrer">打开一手来源 <ExternalLink size={12}/></a>
    <small>查阅于 {src.accessed} · {src.source_sha256
      ? <>封存的文件 SHA-256　<code>{src.source_sha256}</code></>
      : '封存时只核对了可见文字，未保存网页字节指纹。'}</small>
    {card.supplement && <div className="cg-supplement">
      <b>事后复核 · {card.supplement.accessed}</b>
      <p>{card.supplement.locator}</p>
      <a href={card.supplement.url} target="_blank" rel="noreferrer">
        打开同一机构的年报 <ExternalLink size={12}/>
      </a>
      <small>没有参与推理与评分。PDF SHA-256　<code>{card.supplement.sha256}</code></small>
    </div>}
  </div>
}

export function ProofPanel({graph, row, focus, cards}: {
  graph: Graph; row: Sentence; focus: string; cards: Record<string, Card>
}) {
  const list = useRef<HTMLDivElement>(null)
  const edges = graph.edges.filter(e => e.claim === row.id)
  const priority = (edge: Edge) => row.refs.includes(edge.evidence) ? 0 :
    edge.relation === 'CONTRADICTS' ? 1 : edge.relation === 'SUPPORTS' ? 2 : 3
  edges.sort((a, b) => priority(a) - priority(b))
  useEffect(() => {
    const box = list.current
    if (!box) return
    const current = box.querySelector<HTMLElement>('[data-focus=true]')
    box.scrollTop = Math.max(0, (current?.offsetTop ?? 0) - 4)
  }, [focus, row.id])
  return <section className="cg-check" aria-label="证据核对">
    <div className="cg-h"><h3 aria-live="polite"><BookMarked size={16}/>{row.id.toUpperCase()} · 证据核对</h3>
      <small>{edges.length} 条关联原句</small></div>
    <Change graph={graph} row={row}/>
    <div className="cg-quotes" ref={list} tabIndex={edges.length ? 0 : -1}
      role="region" aria-label="支持与反例原句">
      {!edges.length && <p className="cg-hint"><CircleHelp size={15}/>没有通过核查的同指标原句。下方可查初稿与检索记录。</p>}
      {edges.map((e, i) => {
        const proof = graph.evidence.find(p => p.id === e.evidence)!
        const info = cards[proof.doc_id]
        const selected = row.refs.includes(proof.id)
        const hunted = !proof.initial && proof.hunted
        const origin = hunted ? '猎手新增' : proof.hunted ? '猎手复核' : '初始材料'
        return <article key={e.evidence + i} className={'cg-quote cg-' + e.relation}
          data-focus={focus === proof.id} data-proof={proof.id} data-relation={e.relation}>
          <header><strong>{relations[e.relation]}</strong>
            <code>{titleFor(proof.doc_id)}</code>
            <span className={hunted ? 'cg-new-proof' : ''}>{origin}</span>
            {selected && <em>正文 [{row.number}]</em>}
          </header>
          <blockquote><Highlight text={e.quote} atom={e.reading}/></blockquote>
          <details>
            <summary>{proof.source} · {e.reason}</summary>
            {info ? <Source card={info}/> : <p>{proof.title} · {proof.published_at}</p>}
          </details>
        </article>
      })}
    </div>
  </section>
}

export function Probes({graph, row, cards}: {
  graph: Graph; row: Sentence; cards: Record<string, Card>
}) {
  const queries = graph.queries.filter(q => q.drafts.some(id => row.before.includes(id)))
  const added = new Set(queries.flatMap(q => q.new))
  return <section className="cg-probes">
    <div className="cg-h"><h3><ScanSearch size={16}/>反证查询 · {row.id.toUpperCase()}</h3>
      <small>{queries.length} 次查询 · 初始池外 {added.size} 段</small></div>
    <p className="cg-hint">宿主直接发给本地混合检索。同一查询可服务多条候选。新命中包含无关段落，只有匹配主体及指标的材料才能连边。</p>
    {!queries.length && <p className="cg-hint">没有获准进入反证检索的候选，不能把未查证当作通过。</p>}
    {queries.map((q, index) => <details key={index} className="cg-probe">
      <summary>
        <b>{directions[q.direction]}</b> {q.query}
        <span>{q.ok && !q.degraded ? q.hits.length + ' 段' : '检索未完成'}</span>
      </summary>
      <div>
        <p>{q.mode} · top {q.top_k} · {q.drafts.join(' / ').toUpperCase()}</p>
        <ol>{q.hits.map(h => {
          const doc = cards[reference(h)]
          const proof = graph.evidence.find(p => p.id === h)
          return <li key={h}><code>{titleFor(reference(h))}</code>
            {q.new.includes(h) && <b>新</b>}
            {proof?.text ?? doc?.paragraphs[0] ?? h}
          </li>
        })}</ol>
      </div>
    </details>)}
  </section>
}
