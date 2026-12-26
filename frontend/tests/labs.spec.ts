import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import type { Benchmark, Corpus, Tool } from '../src/types'

function fixture<T>(file: string): T {
  return JSON.parse(readFileSync(new URL('../public/demo/' + file, import.meta.url), 'utf8'))
}

test.beforeEach(async ({ page }) => {
  // 只检查来源链接的目标，测试不向出版机构或第三方模型服务发请求。
  await page.route(/^https?:/, route => {
    const host = new URL(route.request().url()).hostname
    return ['127.0.0.1', 'localhost'].includes(host) ? route.continue() : route.abort()
  })
})

test.afterEach(async ({ page }) => {
  expect(await page.pageErrors()).toEqual([])
  const errors = (await page.consoleMessages()).filter(message => message.type() === 'error')
  expect(errors.map(message => message.text())).toEqual([])
})

test('评测图表、分母和导出结果与真实基准一致', async ({ page }) => {
  const benchmark = fixture<Benchmark>('eval.json')
  await page.goto('/#/eval')
  const table = page.getByRole('table', { name: '三组架构的七项指标' })
  await expect(table.locator('thead th')).toHaveCount(8)
  for (const {name, summary: s} of benchmark.architectures) {
    const row = table.getByTitle(name).locator('..')
    await expect(row).toContainText(`${s.passed}/${s.total}`)
    await expect(row).toContainText(`${s.fact_hits}/${s.fact_total}`)
    if (s.citation === null) await expect(row.locator('td').nth(2)).toHaveText('—')
  }
  await expect(page.locator('.ev-graph .recharts-radar-polygon')).toHaveCount(3)
  await page.getByRole('button', { name: '平均耗时', exact: true }).click()
  await expect(page.locator('.ev-graph .recharts-bar-rectangle')).toHaveCount(9)
  await expect(page.locator('.ev-graph').last()).toContainText('ms')
  await page.getByRole('button', {name: '评分口径'}).click()
  await expect(page.locator('#ev-method')).toContainText(benchmark.dataset_sha256.slice(0, 16))
  const exported = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 JSON' }).click()
  expect(JSON.parse(readFileSync(await (await exported).path(), 'utf8'))).toEqual(benchmark)
})

test('按难度、失败架构和题号定位冲突案例，再对照另一架构的原始回答', async ({ page }) => {
  await page.goto('/#/eval')
  const cases = page.locator('.ev-case')
  await expect(cases).toHaveCount(30)
  await page.getByRole('button', { name: '对抗与故障' }).click()
  await expect(cases).toHaveCount(10)
  await page.getByRole('button', { name: '仅看失败' }).click()
  await page.getByLabel('失败架构').selectOption('react')
  await page.getByLabel('搜索题目').fill('A01')
  await expect(cases).toHaveCount(1)
  await cases.getByRole('button', { name: /A01/ }).click()
  const review = page.locator('#ev-detail-A01')
  await expect(review).toContainText('修复建议')
  await review.getByRole('button', { name: 'Multi-Agent' }).click()
  await expect(review).toContainText('保留分歧')
  await review.locator('summary').click()
  await expect(review.locator('.ev-markdown')).toContainText('840 token/s')
  await expect(review.locator('.ev-markdown')).toContainText('620 token/s')
})

test('检索消融按 K 更新，可用漏检原题复查四路候选，单题链接可复现', async ({ page }) => {
  const benchmark = fixture<Benchmark>('eval.json')
  const {retrieval, refinement} = benchmark
  await page.goto('/#/eval?lab=diagnostics')
  const table = page.getByRole('table', { name: '补查前后配对实验' })
  await expect(table).toContainText(refinement.disabled.passed + '/' + refinement.total)
  await expect(table).toContainText(refinement.default.tokens.toLocaleString('zh-CN'))
  for (const k of [1, 3, 5] as const) {
    await page.getByRole('button', {name:'Top ' + k}).click()
    for (const [i, row] of retrieval.ranking.entries()) {
      await expect(page.locator('.ev-ranking > div').nth(i)).toContainText(row.hits[k] + '/' + retrieval.targets)
    }
  }
  const miss = retrieval.ranking.find(row => row.misses.length)?.misses[0]
  if (miss) {
    const original = benchmark.architectures[0].cases.find(c => c.id === miss.id)!
    await page.locator('#ev-diagnostics .ev-miss').first().click()
    await expect(page.getByRole('searchbox', {name:'检索词'})).toHaveValue(original.question)
    await expect(page.locator('.kb-lane')).toHaveCount(4)
  }
  await page.goto('/#/eval?case=A04')
  await expect(page.locator('#ev-detail-A04')).toBeInViewport()
  await page.getByRole('link', {name:'对比原题的四路检索'}).click()
  await expect(page.getByRole('searchbox', {name:'检索词'})).toHaveValue(/2032/)
})

test('成稿来源顺序能定位未排在前两条的段落，分享链接保留架构与实际回答', async ({ page }) => {
  const {evidence} = fixture<Benchmark>('eval.json')
  await page.goto('/#/eval?lab=diagnostics')
  const table = page.getByRole('table', {name: '标注段落在成稿中的位置'})
  for (const [index, row] of [evidence.react, evidence.multi].entries()) {
    const line = table.locator('tbody tr').nth(index)
    await expect(line.locator('td')).toHaveText([
      row.first_two + '/' + row.targets, row.found + '/' + row.targets, String(row.cited),
    ])
  }
  const positions = page.getByRole('region', {name: '成稿来源顺序'})
  await expect(positions.getByRole('link')).toHaveCount(evidence.multi.misses.length)
  for (const item of evidence.multi.misses) {
    // 同一题可以在原题检索和成稿顺序两处出现。这里只跟踪成稿链接。
    await positions.getByRole('link').filter({hasText: item.id + ' · ' + item.target}).click()
    const review = page.locator('#ev-detail-' + item.id)
    await expect(review).toBeInViewport()
    await expect(review.getByRole('button', {name: 'Multi-Agent'})).toHaveAttribute('aria-pressed', 'true')
    await expect(review.locator('.ev-markdown')).toBeVisible()
    if (item.position !== null) {
      await expect(review.locator('.ev-markdown')).toContainText('[' + item.position + '] ' + item.target)
    }
    await page.reload()
    await expect(review.locator('.ev-markdown')).toBeVisible()
    await review.locator('summary').click()
    await expect(review.locator('.ev-markdown')).toBeHidden()
    await page.goto('/#/eval?lab=diagnostics')
  }
})

for (const live of [false, true]) {
  test(`${live ? '本机' : '静态'}四路检索支持 Top K、原段落和工具 Schema 核验`, async ({ page }) => {
    const doc = fixture<Corpus>('corpus.json').documents.find(d => d.id === 'rag-02')!
    await page.goto(live ? '/?local=1#/knowledge' : '/#/knowledge')
    const note = page.locator('.kb-compare-note')
    await expect(note).toContainText(live ? '本机 API' : '浏览器计算')
    await page.getByLabel('每列结果数').selectOption('3')
    await page.getByLabel('检索词', { exact: true }).fill('RRF 倒数排名融合')
    await page.getByRole('button', { name: '开始检索' }).click()
    await expect(note).toContainText('RRF 倒数排名融合')
    for (const mode of ['bm25', 'vector', 'rrf', 'hybrid']) {
      await expect(page.locator('.kb-' + mode + ' .kb-hit')).toHaveCount(3)
    }
    const result = page.locator('.kb-hybrid .kb-hit').filter({ hasText: doc.id }).first()
    const paragraph = Number((await result.innerText()).match(/· P(\d+)/)?.[1])
    await result.click()
    const dialog = page.getByRole('dialog', { name: doc.title })
    await expect(dialog.locator('[data-selected=true] span')).toHaveText(doc.paragraphs[paragraph - 1])
    await expect(dialog.getByRole('link', { name: '查看原始来源' })).toHaveAttribute('href', doc.url)
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: '文档库' }).click()
    await page.getByLabel('筛选文档').fill(doc.id)
    await expect(page.locator('button.kb-doc-row')).toHaveText([new RegExp(doc.title)])
    await page.getByRole('button', { name: 'MCP 工具', exact: true }).click()
    const {tools} = fixture<{tools: Tool[]}>('tools.json')
    for (const tool of tools) {
      await page.getByRole('button', { name: tool.name, exact: true }).click()
      const json = await page.getByLabel('输入参数 JSON Schema').innerText()
      expect(JSON.parse(json)).toEqual(tool.inputSchema)
    }
  })
}

test('窄屏使用主导航遍历完整工作台，页面本身不出现横向滚动', async ({ page }) => {
  await page.setViewportSize({width: 360, height: 800})
  await page.goto('/#/studio')
  const nav = page.getByRole('navigation', {name: '主导航'})
  for (const [label, ready] of [
    ['运行轨迹', '.tr-pick'], ['评测实验室', '.ev-case'],
    ['知识库与工具', '.kb-hit'], ['研究工作台', '.rp-body'],
  ]) {
    const link = nav.getByRole('link', {name: label})
    await link.click()
    await expect(link).toHaveAttribute('aria-current', 'page')
    await expect(page.locator(ready).first()).toBeVisible()
    const overflow = await page.evaluate(async () => {
      await document.fonts.ready
      return document.documentElement.scrollWidth - window.innerWidth
    })
    expect(overflow, label).toBeLessThanOrEqual(0)
  }
})
