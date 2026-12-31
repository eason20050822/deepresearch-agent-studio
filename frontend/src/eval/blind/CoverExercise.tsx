import { useState } from 'react'
import { reference, titleFor, type Graph, type Obligation } from './model'

const label = (ref: string) => titleFor(reference(ref))
const reading = (id: string) => id.toUpperCase()

/** 反例中的另一路选法。每次取覆盖最多未满足声明的段落，平局按编号。 */
export function greedyCover(pool: string[], needs: Obligation[]) {
  let remaining = needs
  const picked: string[] = []
  while (remaining.length) {
    const possible = pool.map(ref => ({
      ref, gain: remaining.filter(n => n.candidates.includes(ref)).length,
    })).sort((a, b) => b.gain - a.gain || a.ref.localeCompare(b.ref))
    if (!possible[0]?.gain) break
    const ref = possible[0].ref
    picked.push(ref)
    remaining = remaining.filter(n => !n.candidates.includes(ref))
  }
  return picked
}

export default function CoverExercise({graph}: {graph: Graph}) {
  const [choice, setChoice] = useState<string[]>([])
  const {selected, redundant, obligations} = graph.cut
  const pool = [...selected, ...redundant].sort()
  const missed = obligations.filter(n => !n.candidates.some(ref => choice.includes(ref)))
  const greedy = greedyCover(pool, obligations)
  return <section className="cg-practice" aria-label="尝试用最少的段落覆盖所有结论">
    <p>试着用尽量少的原段支撑 {obligations.length} 条声明。点一张卡把它加入引文，再点一次移除。
      先选能覆盖最多结论的那张，最后能省下引文吗？</p>
    <div className="cg-refgrid">
      {pool.map(ref => {
        const supports = obligations.filter(n => n.candidates.includes(ref)).map(n => reading(n.id))
        const proof = graph.evidence.find(e => e.id === ref)!
        return <button key={ref} aria-pressed={choice.includes(ref)} onClick={() => setChoice(active =>
          active.includes(ref) ? active.filter(x => x !== ref) : [...active, ref])} title={proof.text}>
          <span><b>{label(ref)}</b> {proof.source}</span>
          <small>{supports.join(' · ')}</small>
        </button>
      })}
    </div>
    <div className="cg-h">
      <div className="xp-pick">
        <button onClick={() => setChoice(greedy)}>试贪心选择</button>
        <button onClick={() => setChoice(selected)}>查看最小解</button>
        <button onClick={() => setChoice([])}>清空选择</button>
      </div>
      <span role="status">
        已选 {choice.length} 段 · 覆盖 {obligations.length - missed.length}/{obligations.length}　
        {missed.length ? '还缺 ' + missed.map(n => reading(n.id)).join('、') :
          choice.length === graph.cut.size ? '达到最小覆盖' :
            '还可少用 ' + (choice.length - graph.cut.size) + ' 段'}
      </span>
    </div>
    <details>
      <summary>为什么覆盖最多的段落反而没有入选？</summary>
      <p>贪心依次选 {greedy.map(label).join('、')}。单独看 E1，它覆盖了四条声明。
        先选它，客流、准点率和投诉量就各需另选一张。改用 E2 和 E3 能一次覆盖前六条，再用 E6 支持投诉量。</p>
      <p>下方的「最小证据覆盖」允许删除支持边。试删 E2，观察保留全部结论还需几段。再单独删 E6，检查哪条声明彻底失去了原段。</p>
    </details>
  </section>
}
