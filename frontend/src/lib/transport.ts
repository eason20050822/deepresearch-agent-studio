import type { Run, TraceEvent, Usage } from '../types'

/** 研究请求可能包含一次性 API Key。应用只允许把请求提交给本机 FastAPI。 */
function localBase(value?: string): string {
  const fallback = 'http://127.0.0.1:8000/api'
  if (!value) return fallback
  try {
    const url = new URL(value)
    if (['http:', 'https:'].includes(url.protocol)
      && ['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)
      && !url.username && !url.password && !url.search && !url.hash) {
      return url.href.replace(/\/+$/, '')
    }
  } catch { /* 配置异常时仍允许打开纯静态演示。 */ }
  return fallback
}

export const API_BASE = localBase(import.meta.env?.VITE_API_BASE)

async function json<T>(url: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, {
      signal: AbortSignal.timeout(15_000), ...init, credentials: 'omit', redirect: 'error',
    })
  } catch {
    if (init.signal?.aborted) throw new DOMException('请求已取消', 'AbortError')
    throw new Error(url.startsWith(API_BASE)
      ? '无法连接本机研究服务，请检查 FastAPI 是否已启动。'
      : '演示数据加载失败，请检查网络后重试。')
  }
  if (!response.ok) {
    // 只显示后端明确返回的短文本，避免回显整段 HTML、请求参数或网络异常。
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    if (typeof detail === 'string' && detail.length <= 160 && !/Bearer |sk-|<|https?:/i.test(detail)) {
      throw new Error(detail)
    }
    throw new Error(`请求失败（HTTP ${response.status}）`)
  }
  try {
    return await response.json() as T
  } catch {
    throw new Error('响应格式无效，请检查服务或重新加载页面。')
  }
}

export async function demo<T>(filename: string): Promise<T> {
  // 单文件包按需解析内嵌 JSON。丢失记录时直接报错，绝不回退到网络。
  if (import.meta.env?.MODE === 'standalone') {
    const raw = document.getElementById('demo-' + filename)?.textContent
    if (!raw) throw new Error('缺少离线演示数据，请重新构建或下载完整文件。')
    return JSON.parse(raw) as T
  }
  // 文档相对路径同时适用于 Vite 根路径、Pages 子目录与 Hash 路由。
  return json<T>(`./demo/${encodeURIComponent(filename)}`)
}

export function api<T>(path: string, body?: unknown, method?: string): Promise<T> {
  return json<T>(`${API_BASE}/${path.replace(/^\/+/, '')}`, {
    method: method ?? (body === undefined ? 'GET' : 'POST'),
    ...(body === undefined ? {} : {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  })
}

/** 序号是 SQLite 中对应任务的持久化游标，重连后从最后确认的位置继续。 */
export function subscribe(
  traceId: string, after: number, onEvent: (event: TraceEvent) => void,
  onError: (message: string) => void,
): () => void {
  let cursor = after
  let retries = 0
  let stopped = false
  let source: EventSource
  let timer: ReturnType<typeof setTimeout> | undefined

  function stop() {
    stopped = true
    clearTimeout(timer)
    source?.close()
  }

  function connect() {
    const url = `${API_BASE}/runs/${encodeURIComponent(traceId)}/events?after=${cursor}`
    const stream = new EventSource(url)
    source = stream
    function reconnect() {
      if (stopped || stream !== source || timer !== undefined) return
      stream.close()
      if (retries >= 3) {
        stop()
        onError('轨迹连接已中断，可从任务历史重新查看。')
        return
      }
      timer = setTimeout(() => {
        timer = undefined
        if (!stopped) connect()
      }, 400 * 2 ** retries++)
    }
    stream.onerror = reconnect
    stream.onmessage = message => {
      if (stopped || stream !== source || timer !== undefined) return
      let event: TraceEvent
      try {
        event = JSON.parse(message.data)
      } catch {
        reconnect()
        return
      }
      if (!event || event.trace_id !== traceId || !Number.isSafeInteger(event.seq) || !event.data) {
        reconnect()
        return
      }
      if (event.seq <= cursor) return
      // 缺帧时不能继续拼接正文。要求服务端重发游标之后的完整序列。
      if (event.seq !== cursor + 1) {
        reconnect()
        return
      }
      cursor = event.seq
      retries = 0
      if (event.kind === 'done') stop()
      onEvent(event)
    }
  }
  connect()
  return stop
}

export function blankRun(template: Run): Run {
  return {
    ...template, state: 'IDLE', updated_at: template.created_at,
    awaiting_approval: false, plan: null, reflections: 0, review: null,
    report: '', citations: [], outcome: null, error: null, duration_ms: 0,
    usage: {
      prompt_tokens: 0, completion_tokens: 0, cost_usd: 0, compressions: 0,
      context_tokens: 0, context_budget: template.usage.context_budget,
    },
  }
}

/** 录制文件与实时 SSE 共用这条纯函数，回放过程不提前读取最终报告和引文。 */
export function applyEvent(run: Run, event: TraceEvent): Run {
  if (event.trace_id !== run.trace_id) return run
  const { kind, data } = event
  const next = { ...run, updated_at: event.at, duration_ms: event.elapsed_ms }
  switch (kind) {
    case 'state':
      next.state = data.state ?? run.state
      next.reflections = data.reflections ?? run.reflections
      if (next.state !== 'PLANNING') next.awaiting_approval = false
      break
    case 'plan':
    case 'approved':
      next.plan = data.plan ?? run.plan
      next.awaiting_approval = kind === 'plan' && !!data.awaiting_approval
      break
    case 'usage': {
      const usage = { ...run.usage }
      for (const key of Object.keys(usage) as (keyof Usage)[]) {
        usage[key] = data[key] ?? usage[key]
      }
      next.usage = usage
      break
    }
    case 'observation':
    case 'context':
    case 'compression':
      next.usage = {
        ...run.usage,
        context_tokens: data.context_tokens ?? data.after_tokens ?? run.usage.context_tokens,
        compressions: data.count ?? run.usage.compressions,
      }
      break
    case 'review':
      next.review = {
        accepted: data.accepted ?? [], feedback: data.feedback ?? [],
        calculation_verified: data.calculation_verified ?? false,
      }
      break
    case 'sources':
      next.citations = data.citations ?? []
      break
    case 'report_delta':
      next.report += data.text ?? ''
      break
    case 'error':
      next.error = data.message ?? '研究执行失败'
      break
    case 'done':
      next.awaiting_approval = false
      next.state = data.state ?? run.state
      next.outcome = data.outcome ?? run.outcome
      next.error = data.error ?? run.error
      next.duration_ms = data.duration_ms ?? event.elapsed_ms
      next.usage = data.usage ?? run.usage
      break
  }
  return next
}
