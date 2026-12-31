import { useState } from 'react'
import { FileJson, Plus, Rows3, Undo2 } from 'lucide-react'
import type { Tutorial } from './model'

type Packet = Tutorial['packet']

// 只提供编辑便利。具体语法与角标仍交给后端的冻结审校器判断。
function packetForEditor(raw: string): Packet | undefined {
  try {
    const packet = JSON.parse(raw)
    if (typeof packet?.question === 'string' && typeof packet?.draft === 'string' &&
      Array.isArray(packet.sources) && packet.sources.length > 0 && packet.sources.length <= 48 &&
      packet.sources.every((s: unknown) => typeof s === 'object' && s !== null &&
        'text' in s && typeof s.text === 'string' && 'source' in s && typeof s.source === 'string')) return packet
  } catch { /* 编辑中的 JSON 可以暂时无效。 */ }
}

export function PacketEditor({input, update, disabled}: {
  input: string; update: (value: string) => void; disabled: boolean
}) {
  const [raw, setRaw] = useState(false)
  const current = packetForEditor(input)
  function change(values: Partial<Packet>) {
    update(JSON.stringify({...current, ...values}, null, 2))
  }
  const cards = current?.sources ?? []
  const edit = (i: number, field: 'source' | 'text', value: string) => change({
    sources: cards.map((c, n) => i === n ? {...c, [field]: value} : c),
  })
  return <fieldset className="cg-editor" disabled={disabled}>
    <div className="xp-pick" role="group" aria-label="编辑模式">
      <button aria-pressed={!raw} disabled={!current} onClick={() => setRaw(false)}>
        <Rows3 size={14}/>逐卡编辑
      </button>
      <button aria-pressed={raw} onClick={() => setRaw(true)}><FileJson size={14}/>编辑 JSON</button>
    </div>
    {raw || !current ? <>
      {!current && <p>切回表单需要有效的 question、draft 字符串和 1 至 48 张含 source、text 的卡片。</p>}
      <textarea aria-label="本机证据包 JSON" value={input} onChange={e => update(e.target.value)}
        rows={10} spellCheck={false}/>
    </> : <>
      <label>研究问题
        <input value={current.question} maxLength={320} onChange={e => change({question: e.target.value})}/>
      </label>
      <label>待核对草稿 · 每行一句，末尾写卡号，例如 [1]
        <textarea rows={4} maxLength={5000} value={current.draft} onChange={e => change({draft: e.target.value})}/>
      </label>
      <p>证据卡写明主体、观测期、口径和读数。每张写一句，可用分号补充同条件指标。只有草稿引用的卡进入初始池。</p>
      <div className="cg-editor-list">
        {cards.map((card, i) => <div key={i}>
          <b>[{i + 1}]</b>
          <input aria-label={'卡片 ' + (i + 1) + ' 来源'} placeholder="署名或来源" value={card.source}
            maxLength={80} onChange={e => edit(i, 'source', e.target.value)}/>
          <textarea aria-label={'卡片 ' + (i + 1) + ' 原句'} placeholder="主体在某年，按某范围口径，指标为数值。"
            value={card.text} rows={2} maxLength={210} onChange={e => edit(i, 'text', e.target.value)}/>
        </div>)}
      </div>
      <div className="xp-pick">
        <button disabled={cards.length >= 48}
          onClick={() => change({sources: [...cards, {source: '', text: ''}]})}><Plus size={14}/>追加一张</button>
        <button disabled={cards.length < 2}
          onClick={() => change({sources: cards.slice(0, -1)})}><Undo2 size={14}/>移除末张</button>
        <small>共 {cards.length} 张，删卡后请核对角标。</small>
      </div>
    </>}
  </fieldset>
}
