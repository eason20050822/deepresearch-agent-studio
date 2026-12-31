import { useState } from 'react'
import { GitCompareArrows } from 'lucide-react'
import { Status } from '../LabParts'
import { ratio, type BlindCase, type Review } from './model'

const options = {S: '只看原观察', R: '重搜原题', C: '独立直发组'}
type Control = keyof typeof options

function observed(run: Review) {
  return new Set(run.searches.flatMap(s => s.ok ? s.hits : []))
}

function head(run: Review) {
  if (run.failed) return ['流程失败，未交付报告。']
  // v2 的两句带角标结论可能在同一行，摘要还可能在结尾原样出现。
  const lines = run.report.split(/^## /m)
    .filter(block => /^(执行摘要|结论与局限)/.test(block))
    .flatMap(block => block.split('\n').slice(1))
    .flatMap(line => line.replace(/(。(?:\[\d+\])+)(?=[^\[])/g, '$1\n').split('\n'))
    .map(line => line.trim().replaceAll('\\_', '_'))
    .filter(Boolean)
  return [...new Set(lines)]
}

// 仅标出终稿文字的差异。变更角标不算改写，独立判分仍核验真实的角标与段落。
const stripRefs = (line: string) => line.replace(/\[\d+\]/g, '').replaceAll(' ', '')

function Extract({run, other, name, initial}: {run: Review; other: Review; name: string; initial?: Set<string>}) {
  const refs = new Set(head(other).map(stripRefs))
  const added = [...observed(run)].filter(k => !initial?.has(k))
  const count = run.searches.filter(s => ['Falsifier', 'Repeat'].includes(s.agent)).length
  const score = run.score
  return <section>
    <div className="cg-h"><h4>{name}</h4><Status pass={score.passed}/></div>
    <div className="xp-meta">
      <span>{initial ? '追加 ' + count : '执行 ' + run.searches.length} 次检索</span>
      <span>{initial ? '新增 ' : '共见 '}{added.length} 段</span>
      <span>反证捕获 {ratio(score.counter_caught, score.counter_total)}</span>
    </div>
    <div className="cg-extract">{head(run).map((line, i) =>
      <p key={i} data-different={!refs.has(stripRefs(line))}>{line}</p>)}</div>
    {!!score.reason && <small>{score.reason}</small>}
  </section>
}

export default function Controls({row}: {row: BlindCase}) {
  const [baseline, setBaseline] = useState<Control>('S')
  const d = row.arms.D
  const other = {S: row.shadow, R: row.repeat, C: row.arms.C}[baseline]
  const same = baseline !== 'C'
  const initial = observed(row.shadow)
  if (!row.graph || d.failed) return <p className="cg-hint">
    D 组未能交付终稿，同稿对照不能替代失败结果。
  </p>
  return <section className="cg-controls" aria-label="对照审校结果">
    <div className="cg-h">
      <h3><GitCompareArrows size={16}/>换一组材料，答案变了吗？</h3>
      <div className="xp-pick">{(Object.keys(options) as Control[]).map(key =>
        <button key={key} aria-pressed={key === baseline} onClick={() => setBaseline(key)}>
          {key} · {options[key]}
        </button>)}</div>
    </div>
    <p className="cg-hint">
      {same ? '同一份 D 初稿，同一套裁决规则。' : 'C 和 D 分别调用模型，初稿可能不同。'}
      {baseline === 'S' ? 'S 只用反证前已见的原段。' : baseline === 'R' ?
        'R 以相同次数、检索模式和 top-k 重复搜索题面。' : '这里比较的是两套完整流程。'}
      {same && '新增段数包含无关命中。同稿复核不再调用模型。'}
      <br/>这里只比较摘要和结论，重复句只列一次。高亮表示另一侧没有对应文字，仅改角标时不高亮。是否通过由封存的判分键单独决定。
    </p>
    <div className="cg-sides">
      <Extract name={baseline + ' · ' + options[baseline]} run={other} other={d} initial={same ? initial : undefined}/>
      <Extract name="D · 直发 + 反证" run={d} other={other} initial={same ? initial : undefined}/>
    </div>
  </section>
}
