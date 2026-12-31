import { ArrowRight, Check, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { signed } from './experiments'

type Comparison = {
  title: string
  before: { passed: number; total: number }
  after: { passed: number; total: number }
  pair: { wins: number; ties: number; losses: number; percentage_points: number }
  children: ReactNode
}

export function Comparison({title, before, after, pair, children}: Comparison) {
  return <section className="panel xp-comparison">
    <div>
      <h2>{title}</h2>
      <p className="xp-change">
        <span>{before.passed}<small>/{before.total}</small></span><ArrowRight aria-label="对比" size={24}/>
        <strong>{after.passed}<small>/{after.total}</small></strong>
      </p>
      <p className="xp-pair"><b>{signed(pair.percentage_points)} 个百分点</b>
        <span>{pair.wins} 胜 · {pair.losses} 负 · {pair.ties} 平</span>
      </p>
    </div>
    <div className="xp-comparison-body">{children}</div>
  </section>
}

export function CaseNav({lab, rows, selected, control = false}: {
  lab: 'real' | 'hop'; rows: { id: string }[]; selected: { id: string; question: string }; control?: boolean
}) {
  return <>
    <div className="xp-title">
      <h2>逐题复核</h2>
      <nav aria-label="选择实验题目">
        {rows.map(r => <a key={r.id} aria-current={r.id === selected.id ? 'true' : undefined}
          href={'#/eval?lab=' + lab + (control ? '&control=1' : '') + '&case=' + r.id}>{r.id}</a>)}
      </nav>
    </div>
    <h3 className="xp-question"><code>{selected.id}</code>{selected.question}</h3>
  </>
}

export function Status({pass}: {pass: boolean}) {
  const Icon = pass ? Check : X
  return <span className={pass ? 'xp-pass' : 'xp-fail'}><Icon size={14}/>{pass ? '通过' : '未通过'}</span>
}

export function Raw({label, value}: {label: string; value: unknown}) {
  return <details className="xp-raw">
    <summary>{label}</summary>
    <pre tabIndex={0} role="region" aria-label={label}>{typeof value === 'string' ? value : JSON.stringify(value, null, 2)}</pre>
  </details>
}
