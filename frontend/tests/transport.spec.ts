import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { API_BASE, api, applyEvent, blankRun, demo, subscribe } from '../src/lib/transport'
import type { Manifest, Recording, TraceEvent } from '../src/types'

function fixture<T>(name: string): T {
  const path = new URL(`../public/demo/${name}.json`, import.meta.url)
  return JSON.parse(readFileSync(path, 'utf8')) as T
}

// 直接回放导出的文件，确保静态站与 FastAPI 的最终快照可相互验证。
for (const { id } of fixture<Manifest>('manifest').examples) {
  test(`逐事件还原研究结果 · ${id}`, () => {
    const { run, events } = fixture<Recording>(id)
    const start = blankRun(run)
    let current = start
    for (const event of events) {
      current = applyEvent(current, event)
      if (event.kind === 'report_delta') {
        expect(run.report.startsWith(current.report)).toBe(true)
        expect(current.citations).toEqual(run.citations)
      }
      if (event.kind === 'compression') {
        expect(current.usage.context_tokens).toBe(event.data.after_tokens)
        expect(current.usage.compressions).toBe(event.data.count)
      }
    }
    // SQLite 先写快照再写 done，最后一帧的时间戳可以略晚。
    expect(current).toEqual({ ...run, updated_at: events.at(-1)?.at })
    expect(start).toMatchObject({
      state: 'IDLE', plan: null, report: '', citations: [], usage: { prompt_tokens: 0 },
    })
  })
}

test('人工审批替换大纲，中途失败释放等待状态，其他任务的迟到事件无效', () => {
  const { run, events } = fixture<Recording>('agents')
  const event = events.find(row => row.kind === 'plan')!
  const start = blankRun(run)
  const awaiting = applyEvent(start, { ...event, data: { ...event.data, awaiting_approval: true } })
  expect(awaiting.awaiting_approval).toBe(true)
  const plan = { tasks: [awaiting.plan!.tasks[0]] }
  const approved = applyEvent(awaiting, { ...event, kind: 'approved', data: { plan } })
  expect(approved).toMatchObject({ awaiting_approval: false, plan })
  expect(applyEvent(approved, { ...event, trace_id: 'stale' })).toBe(approved)
  const failed = applyEvent(awaiting, {
    ...event, kind: 'done', data: { state: 'FAILED', outcome: 'failed', error: '任务已取消' },
  })
  expect(failed).toMatchObject({ awaiting_approval: false, state: 'FAILED', error: '任务已取消' })
})

test('SSE 重连去重，缺帧时从最后完整游标恢复，终态自动关闭', async () => {
  const { events, run } = fixture<Recording>('agents')
  const streams: MockSource[] = []
  class MockSource {
    onmessage?: (message: { data: string }) => void
    closed = false
    constructor(readonly url: string) { streams.push(this) }
    close() { this.closed = true }
    send(event: TraceEvent) { this.onmessage?.({ data: JSON.stringify(event) }) }
  }
  const previous = globalThis.EventSource
  const received: number[] = []
  Object.assign(globalThis, { EventSource: MockSource })
  let stop: (() => void) | undefined
  try {
    stop = subscribe(run.trace_id, 1, e => received.push(e.seq), message => { throw new Error(message) })
    streams[0].send(events[0])
    streams[0].send(events[1])
    streams[0].send(events[1])
    streams[0].send(events[3])
    expect(streams[0].closed).toBe(true)
    await expect.poll(() => streams.length).toBe(2)
    expect(streams[1].url).toBe(`${API_BASE}/runs/${run.trace_id}/events?after=2`)
    streams[1].send(events[2])
    streams[1].send({ ...events[3], kind: 'done' })
    streams[1].send(events[4])
    expect(streams[1].closed).toBe(true)
    expect(received).toEqual([2, 3, 4])
  } finally {
    stop?.()
    Object.assign(globalThis, { EventSource: previous })
  }
})

test('Pages 路径保持相对，本机 API 禁止重定向和敏感错误回显', async () => {
  const original = globalThis.fetch
  globalThis.fetch = async (url, options) => Response.json({ url, options })
  try {
    expect(await demo('agents.json')).toMatchObject({ url: './demo/agents.json' })
    expect(await api('/runs', { question: 'MCP 工具发现' })).toMatchObject({
      url: `${API_BASE}/runs`,
      options: { method: 'POST', credentials: 'omit', redirect: 'error' },
    })
    globalThis.fetch = async () => Response.json({ detail: 'Bearer private-value' }, { status: 422 })
    await expect(api('/runs')).rejects.toThrow('请求失败（HTTP 422）')
  } finally {
    globalThis.fetch = original
  }
})
