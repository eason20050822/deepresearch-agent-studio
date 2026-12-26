import { Check, Eye, EyeOff, Globe2, Laptop, LockKeyhole, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { API_BASE, api } from '../lib/transport'
import { isLocalHost, readableError, type Research } from '../lib/useResearch'
import Dialog from '../ui/Dialog'

/** 连接参数只留在当前页面的 React 状态，不写 localStorage、URL、录制包或任务快照。 */
export default function Settings({ research: s, onClose }: {research:Research;onClose:()=>void}) {
  const [draft, setDraft] = useState(s.settings)
  const [visible, setVisible] = useState(false)
  const [message, setMessage] = useState('')
  const [connected, setConnected] = useState(false)
  const [preference, setPreference] = useState('')
  const [saving, setSaving] = useState(false)
  const [savedPref, setSavedPref] = useState('')
  const [keyCleared, setKeyCleared] = useState(false)
  const verify = async () => {
    setMessage('正在检查本机服务…')
    try {
      const health = await api<{documents:number}>('/health')
      const memory = await api<{preference:string}>('/memory')
      setPreference(memory.preference)
      setSavedPref(memory.preference)
      setConnected(true)
      setMessage(`已连接，索引中有 ${health.documents} 份资料。`)
    } catch (e) {
      setConnected(false)
      setMessage(readableError(e))
    }
  }

  async function save() {
    if (saving) return
    setSaving(true)
    try {
      if (connected && preference.trim() !== savedPref) await api('/memory/preference', {value: preference.trim()}, 'PUT')
      s.setSettings(draft)
      onClose()
    } catch (e) { setMessage(readableError(e)) }
    finally { setSaving(false) }
  }

  return <Dialog title="API 设置" width={550} onClose={onClose}>
    {!isLocalHost ?
      <div className="local-guide">
        <div className="lock-note"><Laptop size={18}/><p>公开站点只加载静态资料。启动本机服务后，可运行自定义课题、编辑大纲，并接入真实模型。</p></div>
        <h3>在 Windows 上启动</h3>
        <p>下载仓库并解压，在项目根目录打开 PowerShell。</p>
        <pre>powershell -ExecutionPolicy Bypass -File .\start_local.ps1</pre>
        <p>本机工作台默认使用离线引擎。切换至「真实 API」后，可在这里填写兼容接口地址、模型名和密钥。</p>
        <a className="btn primary" href="https://github.com/eason20050822/deepresearch-agent-studio#readme" target="_blank" rel="noreferrer">打开仓库和运行指南</a>
      </div> :
      <form className="api-config" onSubmit={e => {e.preventDefault(); void save()}}>
        <div className="connection-block">
          <div><h3><Laptop size={16}/>本机服务</h3><code>{API_BASE}</code></div>
          <button className="btn" type="button" onClick={() => void verify()}>{connected && <Check size={14}/>}检查连接</button>
        </div>
        {message && <p role="status" className={connected ? 'online-text' : 'subtle'}>{message}</p>}
        {connected && <label>研究偏好 · 保存到本机 SQLite
          <input value={preference} maxLength={500} onChange={e=>setPreference(e.target.value)}
            placeholder="离线支持「最新优先」「权威优先」，留空清除"/>
        </label>}
        <hr/>
        <h3><ShieldCheck size={16}/>OpenAI 兼容接口</h3>
        <p className="subtle">仅「真实 API」使用以下参数。全部留空沿用服务端配置。只填密钥时使用下方的 OpenAI 默认地址，其他供应商请同时填写地址和模型。</p>
        <label>接口地址 · Base URL
          <input type="url" value={draft.base_url} autoComplete="off" placeholder="https://api.openai.com/v1"
            maxLength={500} onChange={e=>{
              if (draft.api_key) setKeyCleared(true)
              setDraft({...draft,base_url:e.target.value,api_key:''})
            }}/>
        </label>
        <label>模型名称
          <input value={draft.model} autoComplete="off" placeholder="如 deepseek-chat 或 qwen-plus" maxLength={128}
            onChange={e=>setDraft({...draft,model:e.target.value})}/>
        </label>
        <label>API Key
          <span className="secret-field">
            <input autoComplete="off" spellCheck={false} type={visible ? 'text' : 'password'} value={draft.api_key}
              placeholder="仅本次页面有效" maxLength={2048}
              onChange={e=>{
                setKeyCleared(false)
                setDraft({...draft,api_key:e.target.value})
              }}/>
            <button type="button" onClick={()=>setVisible(!visible)} aria-label={visible ? '隐藏密钥' : '显示密钥'} className="icon-btn">
              {visible ? <EyeOff size={15}/> : <Eye size={15}/>}
            </button>
          </span>
        </label>
        {keyCleared && <p role="status">接口已变更，已清除旧密钥。如需认证，请重新填写。</p>}
        <div className="lock-note"><LockKeyhole size={15}/><p>请使用可信的接口地址。真实模型调用会发送课题、偏好和选中证据，可能产生费用。密钥不写入浏览器存储。</p></div>
        <div className="web-option">
          <div><h3><Globe2 size={16}/>允许联网补查</h3><p className="subtle">将查询发送至 Tavily 或 DuckDuckGo，失败时回退本地库。</p></div>
          <button type="button" role="switch" className="cfg-switch" aria-label="允许联网补查"
            aria-checked={draft.web} onClick={()=>setDraft({...draft,web:!draft.web})}><span/></button>
        </div>
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={onClose}>取消</button>
          <button type="submit" disabled={saving} className="btn primary">保存设置</button>
        </div>
      </form>}
  </Dialog>
}
