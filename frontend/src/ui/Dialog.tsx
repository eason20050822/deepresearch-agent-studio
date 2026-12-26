import { useEffect, useId, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { createPortal } from 'react-dom'

/** 原生 dialog 负责 Tab 焦点约束、Escape 和读屏语义。 */
export default function Dialog({ title, onClose, children, width = 530 }: {
  title: string
  onClose: () => void
  children: ReactNode
  width?: number
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const node = ref.current!
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    node.showModal()
    return () => {
      node.close()
      document.body.style.overflow = previous
    }
  }, [])
  return createPortal(
    <dialog className="studio-modal" ref={ref} aria-labelledby={id}
      style={{width}} onCancel={e => {e.preventDefault(); onClose()}}
      onClick={e => {
        if (e.target !== e.currentTarget) return
        const rect = e.currentTarget.getBoundingClientRect()
        if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) onClose()
      }}>
      <header><h2 id={id}>{title}</h2><button className="icon-btn" aria-label="关闭" onClick={onClose}><X size={19}/></button></header>
      <div className="dialog-body">{children}</div>
    </dialog>, document.body,
  )
}
