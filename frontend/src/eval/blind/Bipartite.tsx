import { useMemo } from 'react'
import { Network } from 'lucide-react'
import { labels, quantity, relations, titleFor, type Edge, type Graph, type Relation } from './model'

interface Props {
  graph: Graph
  selected: string
  focus: string
  pick: (claim: string, proof?: string) => void
}

const order = Object.keys(relations) as Relation[]

/** 左右两列用同一套纵坐标绘制 HTML 焦点和 SVG 连线，布局变化不会截断长文本。 */
export default function Bipartite({graph, selected, focus, pick}: Props) {
  const {sentences, edges} = graph
  const nodes = useMemo(() => {
    const ranked = new Map(sentences.map((s, i) => [s.id, i]))
    const position = (links: Edge[]) => {
      const primary = links.filter(e => e.relation === 'SUPPORTS')
      const rows = primary.length ? primary : links
      return rows.reduce((n, e) => n + (ranked.get(e.claim) ?? 0), 0) / rows.length
    }
    return graph.evidence.flatMap(proof => {
      const links = edges.filter(e => e.evidence === proof.id)
      return links.length ? [{proof, links, weight: position(links)}] : []
    }).sort((a, b) => a.weight - b.weight || a.proof.id.localeCompare(b.proof.id))
  }, [sentences, edges, graph.evidence])
  const height = Math.max(214, Math.max(sentences.length, nodes.length) * 54)
  const y = (index: number, count: number) => (index + .5) * height / count
  const left = new Map(sentences.map((s, i) => [s.id, y(i, sentences.length)]))
  const right = new Map(nodes.map((n, i) => [n.proof.id, y(i, nodes.length)]))
  const lit = (e: Edge) => e.claim === selected
  return <section className="cg-map" aria-label="声明与证据二部图">
    <div className="cg-h"><h3><Network size={15}/>声明与证据</h3><small>{edges.length} 条关系</small></div>
    <div className="cg-key"><span>声明</span><span>证据卡</span></div>
    <div className="cg-drawing" style={{height}}>
      <svg width="100%" height={height} viewBox={'0 0 100 ' + height} preserveAspectRatio="none" aria-hidden="true">
        {[...edges].sort((a, b) => Number(lit(a)) - Number(lit(b))).map((edge, i) => {
          const sy = left.get(edge.claim)
          const ey = right.get(edge.evidence)
          if (sy == null || ey == null) return null
          return <path key={i} className={'cg-' + edge.relation}
            data-linked={lit(edge)} data-focus={lit(edge) && focus === edge.evidence}
            vectorEffect="non-scaling-stroke" d={`M 31 ${sy} C 50 ${sy} 50 ${ey} 69 ${ey}`}/>
        })}
      </svg>
      {sentences.map(s =>
        <button key={s.id} className={'cg-node cg-left cg-' + s.label} style={{top: left.get(s.id)}}
          aria-label={'选择声明 ' + s.id.toUpperCase() + ' ' + s.text}
          title={s.text} aria-pressed={s.id === selected} onClick={() => pick(s.id)}>
          <small>{s.id.toUpperCase()}</small>
          <b>{s.atom && s.label !== 'INSUFFICIENT' ? quantity(s.atom) : labels[s.label]}</b>
        </button>)}
      {nodes.map(({proof: p, links}) => {
        const current = links.find(lit)
        const best = current ?? links.find(e => e.relation === 'SUPPORTS') ?? links[0]
        const isNew = p.hunted && !p.initial
        return <button key={p.id} className={'cg-node cg-right cg-' + best.relation}
          style={{top: right.get(p.id)}} data-linked={!!current} aria-pressed={focus === p.id}
          aria-label={'定位证据 ' + titleFor(p.doc_id) + ' ' + p.text} title={p.text}
          onClick={() => pick(best.claim, p.id)}>
          <small>{titleFor(p.doc_id)}{isNew && <em>新</em>}</small>
          <b>{current ? relations[current.relation] : quantity(best.reading)}</b>
        </button>
      })}
      {!nodes.length && <span className="cg-no-node">无可连接的原句</span>}
    </div>
    <div className="cg-legend">{order.map(kind => <span key={kind} className={'cg-' + kind}>
      <i aria-hidden="true"/>{relations[kind]}
    </span>)}</div>
    <p className="cg-hint">点击任一端点查看原句。“新”表示猎手介入前未见该段。</p>
  </section>
}
