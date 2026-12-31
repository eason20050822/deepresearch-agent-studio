import { Fragment, useState } from 'react'
import { FileJson, ShieldCheck } from 'lucide-react'
import { Raw } from './LabParts'
import { num, seconds, type Call } from './experiments'

const actions: Record<string, string> = {
  unknown_reference: '编号越界', unsupported_quote: '原句不符', schema: '字段不符',
  invalid_json: 'JSON 无效', truncated: '输出截断', query_drift: '补查词偏离',
  tool_policy: '工具策略违规', retry: '反馈重试', unwrap_fence: '去除代码围栏',
}

function content(value: string, proof?: string) {
  if (!proof) return value
  return value.split(proof).map((slice, i) => <Fragment key={i}>
    {i > 0 && <mark>{proof}</mark>}{slice}
  </Fragment>)
}

export default function CallInspector<T extends string>({arms, names, batches, initial, selection, proof}: {
  proof?: string
  arms: readonly T[]
  names: Record<T, string>
  batches: Record<T, Call[]>
  initial: T
  selection?: {arm: T; index: number; choose: (arm: T, index: number) => void}
}) {
  const [local, setLocal] = useState({arm: initial, index: 0})
  const {arm, index} = selection ?? local
  const choose = (group: T, at: number) => {
    if (selection) selection.choose(group, at)
    else setLocal({arm: group, index: at})
  }
  const calls = batches[arm]
  const c = calls[index]
  const {usage} = c.response
  const next = calls.findIndex((call, i) => i > index && call.blocks.length)
  const first = calls.findIndex(call => call.blocks.length)
  return <section className="xp-inspector">
    <div className="xp-title">
      <h3><FileJson size={16}/>逐次模型调用</h3>
      <div className="xp-pick">
        {arms.map(k => <button key={k} aria-pressed={k === arm} onClick={() => choose(k, 0)}>
          {names[k]} · {batches[k].length}
        </button>)}
      </div>
    </div>
    <div className="xp-choose">
      <select aria-label="选择模型调用" value={index} onChange={ev => choose(arm, Number(ev.target.value))}>
        {calls.map((call, i) => <option key={call.response.id} value={i}>
          {String(i + 1).padStart(2, '0')} · {call.role}{call.attempt === 2 ? ' · 重试' : ''}
          {call.blocks.length ? ' · 拦截 ' + call.blocks.length : ''}
        </option>)}
      </select>
      {first !== -1 && <button className="btn" disabled={next < 0 && first === index}
        onClick={() => choose(arm, next < 0 ? first : next)}>
        <ShieldCheck size={15}/>{next < 0 ? '首个拦截' : '下一个拦截'}
      </button>}
      <div className="xp-meta"><span>输入 {num(usage.prompt_tokens)}</span><span>输出 {num(usage.completion_tokens)}</span>
        <span>{seconds(c.wall_ms)}</span></div>
    </div>
    {c.blocks.map((b, i) => <p key={i} className="xp-warn">{actions[b.code] ?? b.code} · {b.detail}</p>)}
    {c.repairs.length > 0 && <p className="xp-note">修正动作　{c.repairs.map(key => actions[key] ?? key).join(' / ')}</p>}
    <div className="xp-call">
      <section><h4>原始输入</h4><pre tabIndex={0} role="region" aria-label="本次请求的原始输入">{content(c.request.messages.map(m => m.role + '\n' + m.content).join('\n\n'), proof)}</pre></section>
      <section><h4>模型原始输出</h4><pre tabIndex={0} role="region" aria-label="本次请求的模型输出">{content(c.response.choices[0].message.content, proof)}</pre></section>
    </div>
    <Raw label="完整请求、回包与宿主处理" value={c}/>
  </section>
}
