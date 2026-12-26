import type { Architecture, CaseResult, MetricSummary } from '../types'

export const strategies = {
  direct: { name: 'Direct', label: '直连回答', color: 'var(--purple)' },
  react: { name: 'ReAct', label: '单智能体', color: 'var(--blue)' },
  multi: { name: 'Multi-Agent', label: '多智能体', color: 'var(--accent)' },
}
export const tiers = [
  { key: 'basic', name: '基础检索' },
  { key: 'multi', name: '多跳对比' },
  { key: 'adversarial', name: '对抗与故障' },
] as const

export type Measure = 'completion' | 'latency_ms' | 'tokens'
export const percent = (value: number) => (value * 100).toFixed(1).replace(/\.0$/, '') + '%'
export const count = (value: number) => value.toLocaleString('zh-CN', { maximumFractionDigits: 1 })

/** 每一个分层都按本组实际题数统计。没有样本就缺测，不能把缺测渲染成 0%。 */
function tierAverage(rows: CaseResult[], key: Measure) {
  if (!rows.length) return null
  return rows.reduce((sum, row) => (
    sum + (key === 'completion' ? Number(row.passed) : row[key])
  ), 0) / rows.length
}

type Score = (a: Architecture) => number | null
function point(name: string, architectures: Architecture[], score: Score) {
  return { name, ...Object.fromEntries(architectures.map(a => [a.id, score(a)])) }
}

export function series(architectures: Architecture[], measure: Measure) {
  return tiers.map(t => point(t.name, architectures, a =>
    tierAverage(a.cases.filter(c => c.tier === t.key), measure),
  ))
}

export function radar(architectures: Architecture[]) {
  // 引用和工具自愈对无工具架构没有分母，所以仅在下方的指标表逐项展示。
  return [
    point('任务完成', architectures, a => a.summary.completion),
    point('事实召回', architectures, a => a.summary.recall),
    ...series(architectures, 'completion'),
    point('拦截拒答', architectures, a => a.summary.guard),
  ]
}

export const ratios: {
  key: 'completion' | 'recall' | 'citation' | 'guard' | 'recovery'
  title: string
  numerator: keyof MetricSummary
  denominator: keyof MetricSummary
}[] = [
  { key: 'completion', title: '任务完成率', numerator: 'passed', denominator: 'total' },
  { key: 'recall', title: '事实召回率', numerator: 'fact_hits', denominator: 'fact_total' },
  { key: 'citation', title: '引用准确率', numerator: 'citations_valid', denominator: 'citations_total' },
  { key: 'guard', title: '拦截与拒答率', numerator: 'guard_hits', denominator: 'guard_total' },
  { key: 'recovery', title: '故障自愈率', numerator: 'recovery_hits', denominator: 'recovery_total' },
]
