import { useRef, useState } from 'react'
import { Check, CircleAlert, GitBranch, LoaderCircle, Play, Plus, Trash2 } from 'lucide-react'
import type { Plan, Subtask } from '../types'
import Dialog from '../ui/Dialog'
import './approval.css'

interface Props {
  plan: Plan
  replay: boolean
  onClose: () => void
  onApprove: (plan: Plan) => Promise<void>
  onCancel: () => Promise<void>
}

// ID 留给后端做依赖调度，界面按大纲顺序编号。删掉中间节点后，剩余 ID 保持不变。
function validate(tasks: Subtask[]): string {
  if (tasks.length < 1 || tasks.length > 6) return '请保留 1 至 6 个子问题。'
  const ids = new Set(tasks.map(task => task.id))
  if (ids.size !== tasks.length) return '子问题编号重复，请重新打开大纲。'
  for (const [i, task] of tasks.entries()) {
    const size = Array.from(task.question.trim()).length
    if (size < 2 || size > 400) return `子问题 ${i + 1} 需要 2 至 400 个字符。`
    if (task.depends_on.some(id => !ids.has(id))) return `子问题 ${i + 1} 的前置任务不存在。`
  }

  // 与后端一样逐层移除所有已就绪节点。剩余节点彼此等待时，禁止提交。
  const ready = new Set<string>()
  while (ready.size < tasks.length) {
    const before = ready.size
    for (const task of tasks) {
      if (task.depends_on.every(id => ready.has(id))) ready.add(task.id)
    }
    if (ready.size === before) return '存在循环依赖，请取消相互等待的前置任务。'
  }
  return ''
}

export default function ApprovalDialog({plan, replay, onClose, onApprove, onCancel}: Props) {
  const [tasks, setTasks] = useState(plan.tasks)
  const [failure, setFailure] = useState('')
  const [pending, setPending] = useState<'approve' | 'cancel' | null>(null)
  const lock = useRef(false)
  const focusNew = useRef<string | null>(null)
  const warning = replay ? '' : validate(tasks)
  const numberOf = (id: string) => tasks.findIndex(t => t.id === id) + 1

  function update(id: string, changes: Partial<Subtask>) {
    setFailure('')
    setTasks(prev => prev.map(task => task.id === id ? {...task, ...changes} : task))
  }

  function remove(id: string) {
    setFailure('')
    setTasks(prev => prev.filter(task => task.id !== id).map(task => ({
      ...task, depends_on: task.depends_on.filter(dep => dep !== id),
    })))
  }

  function add() {
    let i = 1
    while (tasks.some(t => t.id === 'q' + i)) i++
    const id = 'q' + i
    focusNew.current = id
    setFailure('')
    setTasks(prev => [...prev, {id, question: '', priority: 2, depends_on: []}])
  }

  async function submit(kind: 'approve' | 'cancel') {
    if (lock.current || (kind === 'approve' && warning)) return
    lock.current = true
    setPending(kind)
    setFailure('')
    try {
      if (kind === 'cancel') await onCancel()
      else await onApprove(replay ? plan : {
        tasks: tasks.map(task => ({...task, question: task.question.trim()})),
      })
    } catch (e) {
      setFailure(e instanceof Error ? e.message : '未能提交，请检查本机服务后重试。')
      lock.current = false
      setPending(null)
    }
  }

  return <Dialog title="审批研究大纲" width={670} onClose={() => { if (!lock.current) onClose() }}>
    <form className="ap-form" aria-busy={!!pending} onSubmit={e => {e.preventDefault(); void submit('approve')}}>
      <div className="ap-intro">
        <span>{replay ? '静态回放 · 只读' : '等待审批'}</span>
        <p>{replay ? '这里展示录制时的大纲。切换到本机运行可编辑子问题。' :
          '优先级 1 最高。未选前置任务的子问题可直接并行检索。'}</p>
      </div>
      <ol className="ap-tasks">
        {tasks.map((task, i) => {
          const label = '子问题 ' + (i + 1)
          return <li key={task.id} className={replay ? 'ap-preview' : 'ap-editor'}>
            <div className="ap-line">
              <span className="ap-num">{String(i + 1).padStart(2, '0')}</span>
              {replay ? <p>{task.question}</p> :
                <textarea aria-label={label} value={task.question} maxLength={400} rows={2} disabled={!!pending}
                  placeholder="输入要检索的问题" onChange={e => update(task.id, {question:e.target.value})}
                  ref={node => {
                    if (node && focusNew.current === task.id) {
                      focusNew.current = null
                      node.focus()
                    }
                  }}/>}
              {!replay && <button type="button" className="icon-btn ap-remove" aria-label={'删除' + label}
                title={tasks.length === 1 ? '至少保留一个子问题' : '删除并解除相关依赖'}
                disabled={!!pending || tasks.length === 1} onClick={() => remove(task.id)}>
                <Trash2 size={15}/>
              </button>}
            </div>
            <div className="ap-params">
              {replay ?
                <><span>优先级 {task.priority}</span><span>{task.depends_on.length ?
                  '等待子问题 ' + task.depends_on.map(numberOf).join('、') : '可并行'}</span></> :
                <>
                  <label>优先级
                    <select aria-label={label + ' 优先级'} value={task.priority} disabled={!!pending}
                      onChange={e => update(task.id, {priority:Number(e.target.value)})}>
                      {[1, 2, 3, 4, 5].map(n => <option key={n}>{n}</option>)}
                    </select>
                  </label>
                  {tasks.length > 1 && <div className="ap-deps" role="group" aria-label={label + ' 前置任务'}>
                    <span><GitBranch size={13}/>前置任务</span>
                    {tasks.map((other, j) => {
                      if (other.id === task.id) return null
                      const checked = task.depends_on.includes(other.id)
                      return <button type="button" key={other.id} disabled={!!pending}
                        title={other.question || '新子问题'} aria-label={`${label} 依赖子问题 ${j + 1}`}
                        aria-pressed={checked} onClick={() => update(task.id, {depends_on: checked ?
                          task.depends_on.filter(id => id !== other.id) : [...task.depends_on, other.id]})}>
                        {j + 1}
                      </button>
                    })}
                  </div>}
                </>}
            </div>
          </li>
        })}
      </ol>
      {!replay && <div className="ap-add">
        <button type="button" className="btn" disabled={!!pending || tasks.length >= 6} onClick={add}>
          <Plus size={15}/>添加子问题
        </button>
        <span>{tasks.length} / 6</span>
      </div>}
      <div className="ap-actions">
        {(warning || failure) && <p className="ap-warning" role="alert">
          <CircleAlert size={15}/>{warning || failure}
        </p>}
        <button type="button" className="btn" disabled={!!pending} onClick={() => void submit('cancel')}>
          {pending === 'cancel' && <LoaderCircle size={15} className="spin"/>}
          {replay ? '结束回放' : '取消研究'}
        </button>
        <button type="submit" className="btn primary" disabled={!!pending || !!warning}>
          {pending === 'approve' ? <LoaderCircle size={15} className="spin"/> :
            replay ? <Play size={14}/> : <Check size={16}/>}
          {replay ? '继续回放' : '批准执行'}
        </button>
      </div>
    </form>
  </Dialog>
}
