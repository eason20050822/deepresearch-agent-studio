import { readFileSync } from 'node:fs'
import { expect, test as base, type Page } from '@playwright/test'
import type { Manifest, Recording } from '../src/types'

function fixture<T>(name: string): T {
  return JSON.parse(readFileSync(new URL(`../public/demo/${name}.json`, import.meta.url), 'utf8'))
}

const { examples } = fixture<Manifest>('manifest')
const { run, events } = fixture<Recording>(examples[0].id)

// 即使同一个测试环境里 FastAPI 在运行，静态访问也不能偷偷依赖它。
const test = base.extend<{ studio: Page }>({
  studio: async ({ page }, use) => {
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => {
      if (message.type() === 'error') errors.push(message.text())
    })
    page.on('request', request => {
      if (/^\/api(?:\/|$)/.test(new URL(request.url()).pathname)) errors.push(request.url())
    })
    await page.goto('./#/studio')
    await expect(page.getByRole('button', { name: '导出 Markdown' })).toBeEnabled()
    await use(page)
    expect(errors).toEqual([])
  },
})

test('五个范例都能切换、快进到对应报告和引用列表', async ({ studio: page }) => {
  expect(examples).toHaveLength(5)
  for (const example of examples) {
    const sample = fixture<Recording>(example.id)
    await page.getByRole('button', { name: example.title, exact: true }).click()
    await expect(page.getByRole('textbox', { name: '研究课题' })).toHaveValue(example.question)
    await page.getByTitle('跳到完成').click()
    await expect(page.getByRole('heading', { name: example.question })).toBeVisible()
    await page.getByRole('tab', { name: '引用来源' }).click()
    await expect(page.locator('.rp-source-row')).toHaveCount(sample.run.citations.length)
    await expect(page.locator('.rp-source-row').first()).toContainText(sample.run.citations[0].title)
  }
})

test('人工审批只读，播放暂停与倍速切换不会提前泄露终稿', async ({ studio: page }) => {
  await page.getByRole('switch', { name: '人工审批大纲' }).click()
  await page.getByRole('button', { name: '回放研究过程' }).click()
  const dialog = page.getByRole('dialog', { name: '审批研究大纲' })
  await expect(dialog).toContainText('只读')
  await expect(dialog.getByRole('listitem')).toHaveCount(run.plan!.tasks.length)
  await expect(dialog.getByRole('textbox')).toHaveCount(0)
  await dialog.getByRole('button', { name: '继续回放' }).click()
  await page.getByTitle('暂停回放').click()
  await expect(page.getByText('回放暂停', { exact: true })).toBeVisible()
  const download = page.getByRole('button', { name: '导出 Markdown' })
  await expect(download).toBeDisabled()
  await expect(page.getByRole('article')).toHaveCount(0)
  const speed = page.getByTitle('切换回放速度')
  await speed.click()
  await expect(speed).toHaveText('2×')
  await speed.click()
  await expect(speed).toHaveText('4×')
  await page.getByTitle('继续回放').click()
  await expect(download).toBeEnabled({ timeout: 15_000 })
  await expect(page.getByRole('article')).toContainText('结论与局限')
})

test('行内角标逐条定位到原段落，下载 Markdown 与录制输出逐字一致', async ({ studio: page }) => {
  const [first, second] = run.citations
  await page.getByRole('button', { name: '查看引用 [1]', exact: true }).first().click()
  const dialog = page.getByRole('dialog', { name: '引用溯源' })
  await expect(dialog.locator('blockquote')).toHaveText(first.text)
  await expect(dialog.getByRole('link')).toHaveAttribute('href', new URL(first.url).href)
  await expect(dialog.getByRole('button', { name: '上一条' })).toBeDisabled()
  await dialog.getByRole('button', { name: '下一条' }).click()
  await expect(dialog.locator('blockquote')).toHaveText(second.text)
  await dialog.getByRole('button', { name: '上一条' }).click()
  await expect(dialog.locator('code')).toHaveText(first.chunk_id)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  const pending = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 Markdown' }).click()
  const file = await pending
  expect(file.suggestedFilename()).toBe(`DeepResearch-${run.trace_id.slice(0, 12)}.md`)
  expect(readFileSync(await file.path(), 'utf8')).toBe(run.report)
})

test('从核查节点打开瀑布图，追溯打回、压缩和对应的检索输入输出', async ({ studio: page }) => {
  await page.getByTitle('查看 Critic 节点').click()
  await expect(page).toHaveURL(/#\/trace$/)
  const role = page.getByLabel('智能体筛选')
  await expect(role).toHaveValue('Critic')
  const inspector = page.getByRole('region', { name: '调用详情' })
  const rejected = events.find(e => e.kind === 'review' && !e.data.passed)!
  await expect(inspector).toContainText(rejected.data.feedback![0].reason)
  const logs = page.getByLabel('关键事件筛选')
  await logs.selectOption('review')
  await expect(page.getByText('第 1 轮补查', { exact: true })).toBeVisible()
  await logs.selectOption('compression')
  await expect(page.locator('.tr-event')).toHaveCount(events.filter(e => e.kind === 'compression').length)
  await page.locator('.tr-event summary').first().click()
  await expect(page.locator('.tr-event pre').first()).toContainText('retained_ids')
  await role.selectOption('')
  await page.getByRole('button', { name: '工具', exact: true }).click()
  const spans = events.filter(e => e.kind === 'span_end' && e.data.kind === 'tool')
  await expect(page.locator('.tr-pick')).toHaveCount(spans.length)
  await page.getByRole('button', { name: /hybrid_kb_search/ }).first().click()
  await expect(inspector.getByRole('heading', { name: 'hybrid_kb_search' })).toBeVisible()
  await expect(inspector.locator('.tr-json pre').first()).toContainText('"query"')
  await inspector.getByText('输出结果', { exact: true }).click()
  await expect(inspector.locator('.tr-json pre').last()).toContainText('"chunk_id"')
  await page.getByRole('button', { name: '模型', exact: true }).click()
  await expect(page.locator('.tr-pick')).toHaveCount(
    events.filter(e => e.kind === 'span_end' && e.data.kind === 'llm').length,
  )
})
