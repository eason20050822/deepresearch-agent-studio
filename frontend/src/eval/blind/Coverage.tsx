import { useMemo, useState } from 'react'
import { Scissors, ShieldAlert } from 'lucide-react'
import { reference, titleFor, type Graph, type Obligation } from './model'

/** 假设撤下部分资料，只改变可用的支持集合。已经发布的文字、评分和证书保持原状。 */
export function withoutEvidence(needs: Obligation[], removed: Set<string>) {
  const after = needs.map(n => ({ ...n, candidates: n.candidates.filter(k => !removed.has(k)) }))
  const lost = after.filter(n => !n.candidates.length).map(n => n.id)
  const memo = new Map<string, string[]>()
  function cover(rest: typeof after): string[] {
    if (!rest.length) return []
    const key = rest.map(n => n.id).join('|')
    const cached = memo.get(key)
    if (cached) return cached
    const shortest = rest.reduce((a, b) => a.candidates.length <= b.candidates.length ? a : b)
    const proposals = shortest.candidates.map(ref => [
      ref, ...cover(rest.filter(n => !n.candidates.includes(ref))),
    ].sort())
    // 等规模替代解只按编号排序。图中原始解的权重顺序仍由后端证书确定。
    const best = proposals.sort((a, b) => a.length - b.length || a.join().localeCompare(b.join()))[0]
    memo.set(key, best)
    return best
  }
  return {lost, selected: cover(after.filter(n => n.candidates.length))}
}

const code = (ref: string) => titleFor(reference(ref))

const modes = {single: '单段', source: '同署名', host: '同一网站', multiple: '多段自选'}
type Mode = keyof typeof modes

function hostname(url: string) {
  if (!url) return ''
  try { return new URL(url).hostname.replace(/^www\./, '') }
  catch { return '' }
}

function Outage({graph}: {graph: Graph}) {
  const [mode, setMode] = useState<Mode>('single')
  const [choices, setChoices] = useState<string[]>([])
  const c = graph.cut
  const pool = useMemo(() => [...c.selected, ...c.redundant].map(id => {
    const p = graph.evidence.find(e => e.id === id)!
    return {id, source: p.source.trim(), host: hostname(p.url), text: p.text}
  }), [c, graph.evidence])
  const first = pool.find(p => p.id === choices[0])
  const group = first && (mode === 'source' || mode === 'host') ? first[mode] : ''
  const removed = useMemo(() => {
    if (group && (mode === 'source' || mode === 'host')) {
      return new Set(pool.filter(p => p[mode] === group).map(p => p.id))
    }
    return new Set(choices)
  }, [pool, mode, choices, group])
  const simulation = useMemo(() => removed.size ? withoutEvidence(c.obligations, removed) : null,
    [c.obligations, removed])
  function change(target: Mode) {
    setChoices(target === 'multiple' ? [...removed] : target === 'host' && !first?.host ? [] : choices.slice(0, 1))
    setMode(target)
  }
  function toggle(id: string) {
    setChoices(mode === 'multiple' ?
      choices.includes(id) ? choices.filter(x => x !== id) : [...choices, id] :
      removed.has(id) ? [] : [id])
  }
  const alternatives = simulation?.selected.filter(r => !c.selected.includes(r)) ?? []
  return <>
    <h4>撤下证据，哪些结论会失去支撑？</h4>
    <div className="xp-pick cg-drop-modes" role="group" aria-label="撤下范围">
      {(Object.keys(modes) as Mode[]).map(k => (k !== 'host' || pool.some(p => p.host)) &&
        <button key={k} aria-pressed={mode === k} onClick={() => change(k)}>{modes[k]}</button>)}
    </div>
    <div className="cg-drop" role="group" aria-label="模拟删除证据">
      {pool.map(p => <button key={p.id} aria-pressed={removed.has(p.id)}
        aria-label={'模拟移除 ' + code(p.id)} disabled={mode === 'host' && !p.host}
        title={p.source + (p.host ? ' · ' + p.host : '') + ' · ' + p.text}
        onClick={() => toggle(p.id)}>
        {code(p.id)} <span>{c.essential.includes(p.id) ? '不可缺' :
          c.in_every_minimum.includes(p.id) ? '最优必选' : c.selected.includes(p.id) ? '已引用' : '备用'}</span>
      </button>)}
      {removed.size > 0 && <button onClick={() => setChoices([])}>恢复</button>}
    </div>
    <div role="status" className="cg-sim">
      {simulation ? <>
        {group && <p>一并撤下　{group}</p>}
        移除 {[...removed].map(code).join('、')} 后，
        {simulation.lost.length ? <strong>{simulation.lost.join('、').toUpperCase()} 失去支撑。</strong> :
          '所有声明仍有支持。'}
        其余可支持声明最少用 {simulation.selected.length} 段。
        {alternatives.length > 0 && '可改用 ' + alternatives.map(code).join('、') + '。'}
        {simulation.selected.length > 0 && <p>一种最小解　{simulation.selected.map(code).join('、')}</p>}
      </> : '选择上方卡片试算。按钮标签取自原始证书。'}
    </div>
    <p className="cg-hint">
      {mode === 'source' && '按卡片署名完全相同的段落一起移除。'}
      {mode === 'host' && '按网址主机名分组，忽略 www. 前缀。'}
      这里只模拟删除支持边，不改写原始档案与评分。
    </p>
  </>
}

export default function Coverage({graph, pick}: {graph: Graph; pick: (s: string, p?: string) => void}) {
  const c = graph.cut
  const pool = [...c.selected, ...c.redundant]
  return <section className="cg-cut">
    <div className="cg-h"><h3><Scissors size={15}/>最小证据覆盖</h3><small>{c.obligations.length} 项取证义务</small></div>
    <p className="cg-hint">每条可发布声明至少一条引文。争议的两边分别取证。单一署名或同一域名下的多份材料只算一组来源。</p>
    <div className="cg-cut-counts">
      <span><b>{pool.length}</b> 支持段落</span>
      <span><b>{c.size}</b> 最少保留</span>
      <span><b>{c.redundant.length}</b> 可省段落</span>
      <span><b>{c.fragile.length}</b> 单源声明</span>
    </div>
    {pool.length ? <>
      <Outage graph={graph}/>
      <details className="cg-certificate">
        <summary>逐句覆盖证书与单点风险</summary>
        {c.obligations.map(n => <div key={n.id}>
          <button title="定位声明" onClick={() => pick(n.id)}>{n.id.toUpperCase()}</button>
          <span>{n.candidates.map(ref => <button key={ref} title="定位证据" onClick={() => pick(n.id, ref)}>
            {code(ref)}{n.selected.includes(ref) && ' ✓'}
          </button>)}</span>
          <small>{n.fragile && <ShieldAlert size={13}/>} {n.source_groups} 组来源</small>
        </div>)}
        <p>不可缺表示删去后有声明无据。最优必选表示每个最小解都需要该段，允许增加引文时可能有替代方案。</p>
        <p>初稿角标中未留在终稿的段落　{c.removed_citations.map(code).join('、') || '无'}</p>
      </details>
    </> : <p className="cg-hint">没有可发布的肯定断言，不计算单源风险。</p>}
  </section>
}
