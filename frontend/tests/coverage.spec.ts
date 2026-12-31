import { expect, test } from '@playwright/test'
import { withoutEvidence } from '../src/eval/blind/Coverage'
import type { BlindData, Graph, Tutorial } from '../src/eval/blind/model'
import { fixture } from './fixture'

function subsets(ids: string[]) {
  return ids.reduce<string[][]>((sets, id) => [...sets, ...sets.map(s => [...s, id])], [[]])
}

// 使用全部子集作独立参照，不复用界面按最稀少义务递归的求解过程。
test('逐图穷举全部撤证组合，失效声明和剩余最小段数都与枚举一致', () => {
  const lesson = fixture<Tutorial>('blind-tutorial')
  const real = fixture<BlindData>('blind')
  const graphs = [...lesson.scenarios, lesson.exercise, ...real.cases]
    .map(row => row.graph).filter((g): g is Graph => g !== null)
  for (const graph of graphs) {
    const {cut} = graph
    const pool = [...cut.selected, ...cut.redundant]
    const before = JSON.stringify(cut)
    for (const unavailable of subsets(pool)) {
      const removed = new Set(unavailable)
      const rest = pool.filter(ref => !removed.has(ref))
      const possible = cut.obligations.filter(n => n.candidates.some(ref => rest.includes(ref)))
      const lost = cut.obligations.filter(n => !possible.includes(n)).map(n => n.id)
      const sufficient = (refs: string[]) => possible.every(n => n.candidates.some(ref => refs.includes(ref)))
      const candidates = subsets(rest).filter(sufficient)
      const size = Math.min(...candidates.map(c => c.length))
      const result = withoutEvidence(cut.obligations, removed)
      expect(result.lost).toEqual(lost)
      expect(result.selected).toHaveLength(size)
      expect(result.selected.every(r => rest.includes(r))).toBe(true)
      expect(sufficient(result.selected)).toBe(true)
      if (!removed.size) expect(size).toBe(cut.size)
    }
    expect(JSON.stringify(cut)).toBe(before)
  }
})
