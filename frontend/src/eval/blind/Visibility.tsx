import { useState } from 'react'
import { Route } from 'lucide-react'
import { armNames, arms, callLink, reference, titleFor, type Arm, type BlindCase, type Origin } from './model'

/** 段落可能出现在工具历史里却没有进入候选。选择、排序、有效正文也分别核对。 */
export default function Visibility({row, origin}: {row: BlindCase; origin: Origin}) {
  const [arm, setArm] = useState<Arm>('D')
  const {roles, refs} = row.visibility[arm]
  const {claim, proof} = origin
  const ref = refs[proof] ?? {}
  const trial = row.arms[arm]
  const named = titleFor(reference(proof))
  const used = !trial.failed && trial.refs.includes(proof)
  const status = trial.failed ? '任务失败，未交付' : used ? '终稿引用' : '终稿未引用'
  const writer = !roles.Writer ? '未调用 Writer' : ref.evidence ? 'Writer 收到原句' : 'Writer 未收到原句'
  const calls = (numbers: number[] | undefined, name: string) => numbers?.length
    ? numbers.map(n => <a key={n} href={callLink(row.id, arm, n, origin)}
        aria-label={name + ' · ' + arm + ' 组第 ' + n + ' 次调用'}>#{n}</a>)
    : <small>无</small>
  const step = (name: string, numbers?: number[]) => <div><span>{name}</span>{calls(numbers, name)}</div>
  return <section className="cg-path" aria-label="模型输入与交付">
    <div className="cg-h">
      <h3><Route size={16}/>模型收到过这段吗？</h3>
      <div className="xp-pick" role="group" aria-label="核对收到原段的组别">
        {arms.map(a => <button key={a} aria-pressed={arm === a} onClick={() => setArm(a)}>
          {a} · {armNames[a]}
        </button>)}
      </div>
    </div>
    <p role="status"><b>{claim.toUpperCase()} · {named}</b>　{arm} 组 · {writer} · {status}</p>
    {arm === 'A' ? <p className="cg-hint">
      闭卷只接收题面。{calls(roles.Direct, '单轮闭卷')} 可查看实际请求。
    </p> : <>
      <div className="cg-route">
        <section>
          <h4>Researcher</h4>
          {step('收到原句', ref.observations)}
          {step('选中片段', ref.chosen)}
        </section>
        <section>
          <h4>Critic</h4>
          {step('检索历史', ref.history)}
          {step('候选声明', ref.claims)}
        </section>
        <section>
          <h4>Writer</h4>
          {step('本组全部写作请求', roles.Writer)}
          {step('输入含原句', ref.evidence)}
          {step('排序保留', ref.order)}
        </section>
        <section>
          <h4>通过校验的模型文句</h4>
          {step('摘要引用', ref.summary)}
          {step('结论引用', ref.conclusion)}
        </section>
      </div>
      <p className="cg-hint">
        选择图中另一张卡可换段。点击 # 编号核对原始请求与响应。输入必须同时含片段编号和原句，
        只提到编号不算收到。选择、排序和文句按校验后保留的内容记录。宿主可能直接从工具回包恢复原句。
        终稿引用按整份已交付报告统计，反证捕获另查下方判分。
      </p>
    </>}
  </section>
}
