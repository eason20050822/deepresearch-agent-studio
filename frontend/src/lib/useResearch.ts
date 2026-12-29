import { useCallback, useEffect, useRef, useState } from 'react'
import type { Example, Manifest, Mode, ModelSettings, Plan, Recording, Run, TraceEvent } from '../types'
import { api, applyEvent, blankRun, demo, subscribe } from './transport'

type Phase = 'loading' | 'idle' | 'playing' | 'paused' | 'running' | 'submitting'
export const isLocalHost = import.meta.env.MODE !== 'standalone'
  && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
const initialLive = isLocalHost && new URLSearchParams(location.search).get('local') === '1'
export const readableError = (e: unknown) => e instanceof Error ? e.message : '暂时无法完成操作，请重试。'

/**
 * 页面保留一份活动轨迹。静态与联网共用 applyEvent，选择新任务会撤销旧监听。
 * epoch 避免快速切换范例时，先发出的慢请求覆盖用户最后选中的报告。
 */
export function useResearch() {
  const [manifest, setManifest] = useState<Manifest | null>(null)
  const [data, setData] = useState<Recording | null>(null)
  const [question, setQuestion] = useState('')
  const [phase, setPhase] = useState<Phase>('loading')
  const [mode, setMode] = useState<Mode>(initialLive ? 'offline' : 'replay')
  const [settings, setSettings] = useState<ModelSettings>({ base_url: '', model: '', api_key: '', web: false })
  const [error, setError] = useState('')
  const [hitl, setHitl] = useState(false)
  const [approval, setApproval] = useState(false)
  const [isReplay, setIsReplay] = useState(true)
  const [speed, setSpeed] = useState(1)
  const [progress, setProgress] = useState(1)
  const epoch = useRef(0)
  const recording = useRef<Recording | null>(null)
  const replayIndex = useRef(0)
  const stopSse = useRef<() => void>(() => {})
  const cache = useRef(new Map<string, Recording>())

  const begin = useCallback(() => {
    stopSse.current()
    setError('')
    setApproval(false)
    return ++epoch.current
  }, [])

  const fail = useCallback((message: string) => {
    setPhase('idle')
    setError(message)
    setApproval(false)
  }, [])

  const pick = useCallback(async (example: Example, play = false, review = false) => {
    const version = begin()
    setQuestion(example.question)
    setPhase('loading')
    try {
      const bundle = cache.current.get(example.id) ?? await demo<Recording>(example.id + '.json')
      cache.current.set(example.id, bundle)
      if (version !== epoch.current) return
      recording.current = bundle
      replayIndex.current = 0
      setIsReplay(true)
      setData(play ? { run: { ...blankRun(bundle.run), hitl: review }, events: [] } : bundle)
      setProgress(play ? 0 : 1)
      setPhase(play ? 'playing' : 'idle')
    } catch (e) {
      if (version === epoch.current) fail(readableError(e))
    }
  }, [begin, fail])

  useEffect(() => {
    let disposed = false
    demo<Manifest>('manifest.json').then(meta => {
      if (disposed) return
      setManifest(meta)
      void pick(meta.examples[0])
    }).catch(e => { if (!disposed) fail(readableError(e)) })
    return () => { disposed = true; epoch.current++; stopSse.current() }
  }, [pick, fail])

  useEffect(() => {
    const bundle = recording.current
    if (phase !== 'playing' || !bundle) return
    // 录制中的毫秒值保持原样，只为阅读控制播放节奏。
    const handle = window.setInterval(() => {
      const event = bundle.events[replayIndex.current++]
      if (!event || event.kind === 'done') {
        clearInterval(handle)
        setData(bundle)
        setProgress(1)
        setPhase('idle')
        return
      }
      setData(prev => prev && ({
        run: applyEvent(prev.run, event),
        events: [...prev.events, event],
      }))
      setProgress(replayIndex.current / bundle.events.length)
      if (event.kind === 'plan' && hitl) {
        clearInterval(handle)
        setPhase('paused')
        setApproval(true)
      }
    }, 60 / speed)
    return () => clearInterval(handle)
  }, [phase, speed, hitl])

  const connect = useCallback((traceId: string, after = 0) => {
    const version = epoch.current
    stopSse.current = subscribe(traceId, after, event => {
      if (version !== epoch.current) return
      setData(prev => prev && ({
        run: applyEvent(prev.run, event), events: [...prev.events, event],
      }))
      if (event.kind === 'plan' && event.data.awaiting_approval) setApproval(true)
      if (event.kind === 'approved') setApproval(false)
      if (event.kind === 'done') {
        setPhase('idle')
        setApproval(false)
        if (event.data.error) setError(event.data.error)
      }
    }, message => { if (version === epoch.current) fail(message) })
  }, [fail])

  const runLocal = async () => {
    const version = begin()
    setPhase('submitting')
    try {
      const model = mode === 'real' ? {
        model: settings.model.trim() || undefined,
        base_url: settings.base_url.trim() || undefined,
        api_key: settings.api_key.trim() || undefined,
      } : {}
      const run = await api<Run>('/runs', {
        mode, hitl, question: question.trim(), web: settings.web, ...model,
      })
      if (version !== epoch.current) return
      setIsReplay(false)
      setData({ run, events: [] })
      setPhase('running')
      connect(run.trace_id)
    } catch (e) {
      if (version === epoch.current) fail(readableError(e))
    }
  }

  const openHistory = async (traceId: string) => {
    const version = begin()
    setPhase('loading')
    try {
      // 先取历史事件再取任务快照。若在读取间隙收到新事件，由最后序号继续订阅。
      const path = '/runs/' + encodeURIComponent(traceId)
      const events = await api<TraceEvent[]>(path + '/trace')
      const run = await api<Run>(path)
      if (version !== epoch.current) return
      setQuestion(run.question)
      setMode(run.mode)
      setIsReplay(false)
      if (run.state === 'COMPLETED' || run.state === 'FAILED') {
        const all = events.at(-1)?.kind === 'done' ? events : await api<TraceEvent[]>(path + '/trace')
        if (version !== epoch.current) return
        setData({ run, events: all })
        setPhase('idle')
      } else {
        const rebuilt = events.reduce(applyEvent, blankRun(run))
        setData({ run: rebuilt, events })
        setApproval(rebuilt.awaiting_approval)
        setPhase('running')
        connect(run.trace_id, events.at(-1)?.seq ?? 0)
      }
    } catch (e) {
      if (version === epoch.current) fail(readableError(e))
    }
  }

  const start = () => {
    if (mode !== 'replay') return runLocal()
    const example = manifest?.examples.find(row => row.question === question.trim())
    if (example) return pick(example, true, hitl)
    setError('静态回放仅提供已录制的五个课题。运行自定义问题请切换至本机引擎。')
  }

  const chooseExample = (example: Example) => {
    setError('')
    if (mode === 'replay') void pick(example, true, hitl)
    else setQuestion(example.question)
  }

  const switchMode = (next: Mode) => {
    setError('')
    setMode(next)
    if (next === 'replay' && manifest) {
      void pick(manifest.examples.find(e => e.question === question.trim()) ?? manifest.examples[0])
    }
  }

  const finishReplay = () => {
    if (!recording.current) return
    replayIndex.current = recording.current.events.length
    setData(recording.current)
    setProgress(1)
    setPhase('idle')
    setApproval(false)
  }

  const handleApproval = async (plan: Plan) => {
    if (isReplay) {
      setPhase('playing')
      setApproval(false)
      return
    }
    if (!data) return
    await api('/runs/' + data.run.trace_id + '/approve', plan)
    setApproval(false)
  }

  const cancel = async () => {
    if (!data) return
    if (isReplay) return finishReplay()
    try {
      await api('/runs/' + data.run.trace_id + '/cancel', {})
      setApproval(false)
    } catch (e) {
      setApproval(false)
      setError(readableError(e))
    }
  }

  const toggle = () => setPhase(p => p === 'playing' ? 'paused' : p === 'paused' ? 'playing' : p)
  return {
    manifest, data, mode, switchMode, question, setQuestion, phase, start, chooseExample,
    hitl, setHitl, approval, setApproval, handleApproval, cancel, isReplay, speed, setSpeed,
    progress, toggle, finishReplay, error, setError, settings, setSettings, openHistory,
    busy: phase !== 'idle', replaying: phase === 'playing' || phase === 'paused',
  }
}

export type Research = ReturnType<typeof useResearch>
