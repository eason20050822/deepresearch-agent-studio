import { useMemo, useState } from 'react'
import { Files, Search } from 'lucide-react'
import { Source } from './Evidence'
import { arms, armNames, firstStage, reference, titleFor, type Arm, type BlindCase, type Card } from './model'

const stageNames = ['首轮', '补查新增', '反证新增', '未命中']
const tidy = (text: string) => text.normalize('NFKC').toLowerCase().replaceAll(/\s+/g, '')

function catalog(row: BlindCase, cards: Record<string, Card>, arm: Arm) {
  const t = row.arms[arm]
  const successful = t.searches.filter(q => q.ok)
  const used = new Set(t.refs.map(reference))
  return Object.values(cards).map(c => {
    const hits = successful.filter(q => q.hits.some(h => reference(h) === c.id))
    const stage = Math.min(3, ...hits.map(firstStage))
    const facts = row.gold.facts.filter(f => f.documents.includes(c.id))
    const fields = [c.id, titleFor(c.id), c.source, c.title, c.published_at, c.citation.locator,
      c.citation.anchor, ...c.paragraphs]
    return {
      card: c, hits, stage, facts, fields: tidy(fields.join(' ')),
      cited: !t.failed && used.has(c.id),
    }
  }).sort((a, b) => Number(b.cited) - Number(a.cited) ||
    Number(!!b.facts.length) - Number(!!a.facts.length) || a.stage - b.stage || a.card.id.localeCompare(b.card.id))
}

export default function Materials({row, cards}: {row: BlindCase; cards: Record<string, Card>}) {
  const [arm, setArm] = useState<Arm>('D')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [open, setOpen] = useState(false)
  const list = useMemo(() => catalog(row, cards, arm), [row, cards, arm])
  const options = [
    {id: 'all', title: '全部', rows: list},
    {id: 'fact', title: '判分材料', rows: list.filter(v => v.facts.length)},
    {id: 'used', title: '报告引用', rows: list.filter(v => v.cited)},
    ...stageNames.map((title, i) => ({id: String(i), title, rows: list.filter(v => v.stage === i)})),
  ]
  const term = tidy(query)
  const rows = options.find(choice => choice.id === filter)!.rows.filter(r => r.fields.includes(term))
  return <details className="panel cg-library" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary><Files size={16}/>核对资料池 · {list.length} 张卡片<span>首轮、补查和反证各找到了什么</span></summary>
    {open && <>
      <p className="cg-hint">选择实测组，按首次见到原句的阶段筛选。链路失败时保留已见材料，未交付报告不计引用。
        判分材料是封存时预先指定的有效出处，推理时没有这些标记。拒答题不指定答案卡。</p>
      <div className="cg-h">
        <div className="xp-pick" role="group" aria-label="资料检索组别">
          {arms.map(k => <button key={k} aria-pressed={arm === k}
            onClick={() => setArm(k)}>{k} · {armNames[k]}</button>)}
        </div>
        <label><Search size={15}/><input type="search" aria-label="查找盲测资料"
          placeholder="编号、出处、定位词或原句" value={query} maxLength={240}
          onChange={e => setQuery(e.target.value)}/></label>
      </div>
      <div className="xp-pick" role="group" aria-label="获取阶段与引用">
        {options.map(v => <button key={v.id} onClick={() => setFilter(v.id)} aria-pressed={filter === v.id}>
          {v.title} · {v.rows.length}
        </button>)}
      </div>
      <div className="cg-doclist" key={arm + filter + term}>
        {rows.map(({card, hits, facts, stage, cited}) => <details key={card.id}>
          <summary>
            <span><b>{titleFor(card.id)}</b> · {stageNames[stage]}</span>
            <span>{card.paragraphs[0]} {cited && <b>已引用</b>}
              {facts.map(f => <em key={f.label}>{f.counter ? '反证' : '必要事实'} · {f.label}</em>)}
            </span>
          </summary>
          <Source card={card}/>
          <div>{hits.length ? hits.map((h, i) => <p key={i}>
            {h.agent} · {h.mode} · top {h.top_k}　{h.query}
          </p>) : <p>没有成功的工具回包包含这张卡。</p>}</div>
        </details>)}
        {!rows.length && <p role="status">没有匹配的卡片。</p>}
      </div>
    </>}
  </details>
}
