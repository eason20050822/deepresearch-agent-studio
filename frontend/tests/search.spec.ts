import { test, expect } from '@playwright/test'
import { deepStrictEqual, ok } from 'node:assert'
import { spawnSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { BrowserIndex } from '../src/lib/search'
import type { Corpus, Hit, SearchMode } from '../src/types'

const root = fileURLToPath(new URL('../../', import.meta.url))
const modes: SearchMode[] = ['bm25', 'vector', 'rrf', 'hybrid']
const corpus: Corpus = JSON.parse(readFileSync(resolve(root, 'frontend/public/demo/corpus.json'), 'utf8'))

/** Python 只在测试中作为参考实现。部署包的搜索不需要 Python 或网络。 */
function searchPython(queries: string[]): Hit[][][] {
  const venv = resolve(root, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
  const python = process.env.PYTHON || (existsSync(venv) ? venv : 'python')
  const script = `
import sys, json
from backend.rag import HybridIndex
index = HybridIndex()
queries, modes = json.load(sys.stdin)
print(json.dumps([[[hit.model_dump() for hit in index.search(q, 8, m)]
                   for m in modes] for q in queries], ensure_ascii=False))
`
  const result = spawnSync(python, ['-X', 'utf8', '-c', script], {
    cwd: root, input: JSON.stringify([queries, modes]), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
  })
  if (result.error) throw result.error
  if (result.status !== 0) throw new Error(result.stderr)
  return JSON.parse(result.stdout)
}

test('离线页面与后端对同一语料的候选、排名、证据、分数保持一致', () => {
  const queries = [
    ...corpus.documents.map(doc => doc.title),
    '混合检索中 BM25 与稠密向量的分工', 'Ａｇｅｎｔ human-in-the-loop', 'RRF RRF RRF',
    '电动车销量', '星浦芯片 B2', '南屿汽车', 'qubit error correction', 'MI325X HBM', '   ',
  ]
  const expected = searchPython(queries)
  const index = new BrowserIndex(corpus)
  queries.forEach((query, q) => modes.forEach((mode, m) => {
    const results = index.search(query, 8, mode)
    const matches = expected[q][m]
    const label = mode + ' / ' + query
    deepStrictEqual(results.map(h => h.chunk_id), matches.map(h => h.chunk_id), label)
    results.forEach((hit, i) => {
      const reference = matches[i]
      // libm 的 log 和 JS Math.log 在不同系统有末位误差，比较时保留 10 位精度。
      for (const key of ['bm25', 'vector', 'rrf', 'score'] as const) {
        ok(Math.abs(hit[key] - reference[key]) < 1e-10, label + ' ' + key)
      }
      const { bm25, vector, rrf, score } = reference
      deepStrictEqual({ ...hit, bm25, vector, rrf, score }, reference, label)
    })
  }))
})

test('切片在句尾断开，保留段号与 36 字重叠，切换检索模式不会污染原始记录', () => {
  const longText = '检索'.repeat(90) + '。' + '证据'.repeat(38)
  const doc = { ...corpus.documents[0], paragraphs: ['首段', longText], synthetic: false }
  const index = new BrowserIndex({ ...corpus, documents: [doc], chunks: 3 })
  const hits = index.search('检索', 5, 'bm25').filter(h => h.paragraph === 2)
    .sort((a, b) => a.chunk_id.localeCompare(b.chunk_id))
  expect(hits).toHaveLength(2)
  expect(hits[0].text.endsWith('。')).toBe(true)
  expect(hits[1].text.slice(0, 36)).toBe(hits[0].text.slice(-36))
  hits[0].text = '已修改'
  expect(index.search('检索', 5).some(h => h.text === '已修改')).toBe(false)
  expect(index.search('检索', 0)).toEqual([])
})
