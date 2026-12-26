import { useState } from 'react'
import { Calculator, Check, Copy, Database, Globe, HardDrive } from 'lucide-react'
import type { Tool } from '../types'

const icons = {
  hybrid_kb_search: Database, web_search_mock_or_live: Globe,
  python_safe_calc: Calculator, memory_read_write: HardDrive,
}

function Schema({ tool }: { tool: Tool }) {
  const [status, setStatus] = useState('复制 JSON')
  const json = JSON.stringify(tool.inputSchema, null, 2)
  async function copy() {
    try {
      await navigator.clipboard.writeText(json)
      setStatus('已复制')
    } catch {
      setStatus('请手动复制')
    }
  }

  // 按 JSON 词元着色，使用 React 文本节点渲染，不注入 HTML。
  const tokens = json.split(/("(?:\\.|[^"\\])*"(?::)?|\b(?:true|false|null|-?\d+)\b)/g)
  return (
    <div className="panel kb-schema">
      <div className="kb-schema-head">
        <div>
          <h3>{tool.name}</h3>
          <p>{tool.description}</p>
        </div>
        <button className="btn" onClick={copy} aria-live="polite">
          {status === '已复制' ? <Check size={14} /> : <Copy size={14} />}{status}
        </button>
      </div>
      <h4>inputSchema</h4>
      <pre tabIndex={0} aria-label="输入参数 JSON Schema"><code>
        {tokens.map((token, i) => i % 2 === 0 ? token :
          <span key={i} className={token.endsWith(':') ? 'kb-key' : token.startsWith('"') ? 'kb-string' : 'kb-number'}>{token}</span>
        )}
      </code></pre>
    </div>
  )
}

export default function Tools({ tools, local }: { tools: Tool[]; local: boolean }) {
  const [selected, setSelected] = useState(0)
  if (!tools.length) return <div className="panel kb-empty">未发现已注册工具</div>
  return (
    <section className="kb-tools" aria-label="MCP 工具检查器">
      <div className="panel kb-tool-menu">
        <header>
          <h2>已注册工具 <span>{tools.length}</span></h2>
          <p>{local ? '本机接口' : '离线快照'} · GET /api/mcp/tools</p>
        </header>
        {tools.map((tool, i) => {
          const Icon = icons[tool.name as keyof typeof icons] ?? Database
          return (
            <button key={tool.name} aria-pressed={i === selected} onClick={() => setSelected(i)}>
              <Icon size={17} />{tool.name}
            </button>
          )
        })}
      </div>
      <Schema key={selected} tool={tools[selected]} />
    </section>
  )
}
