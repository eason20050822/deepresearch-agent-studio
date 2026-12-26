import { expect, test, type Page } from '@playwright/test'
import type { Plan, Run, TraceEvent } from '../src/types'

const studio = '/?local=1#/studio'
const errors = new WeakMap<Page, string[]>()

test.beforeEach(async ({ page }) => {
  const issues: string[] = []
  errors.set(page, issues)
  page.on('pageerror', error => issues.push(error.message))
  page.on('console', message => {
    if (message.type() === 'error') issues.push(message.text())
  })
  // 测试进程只允许访问本机 Vite 与内存 SQLite 后端，真实供应商不参与联调。
  await page.route(url => /^https?:$/.test(url.protocol) && url.hostname !== '127.0.0.1', route => {
    issues.push('意外的外部请求 ' + new URL(route.request().url()).hostname)
    return route.abort()
  })
  await page.goto(studio)
  await expect(page.getByRole('button', { name: '本机已连接' })).toBeVisible()
  await expect(page.getByRole('combobox', { name: '运行模式' })).toHaveValue('offline')
  await expect(page.getByRole('button', { name: '开始研究' })).toBeEnabled()
})

test.afterEach(({ page }) => {
  expect(errors.get(page)).toEqual([])
})

async function submit(page: Page, question: string, hitl: boolean) {
  await page.getByRole('textbox', { name: '研究课题' }).fill(question)
  if (hitl) await page.getByRole('switch', { name: '人工审批大纲' }).click()
  const created = page.waitForResponse(r =>
    r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/runs')
  const events = page.waitForResponse(r => r.request().resourceType() === 'eventsource')
  await page.getByRole('button', { name: '开始研究' }).click()
  const response = await created
  expect(response.status()).toBe(202)
  const input = response.request().postDataJSON()
  expect(input).toMatchObject({ question, mode: 'offline', hitl, web: false })
  expect(input).not.toHaveProperty('api_key')
  const run: Run = await response.json()
  const url = response.url() + '/' + run.trace_id
  const stream = await events
  expect(stream.url()).toContain(url + '/events')
  expect(stream.headers()['content-type']).toContain('text/event-stream')
  return url
}

test('本机审批修改依赖，SSE 交付可追溯报告，刷新后从历史重开同一任务', async ({ page }) => {
  const question = 'MCP 客户端通过哪个方法发现工具？工具描述的哪个字段声明输入参数？'
  const url = await submit(page, question, true)
  const dialog = page.getByRole('dialog', { name: '审批研究大纲' })
  await expect(dialog).toBeVisible()
  const pending: Run = await (await page.request.get(url)).json()
  expect(pending).toMatchObject({ state: 'PLANNING', awaiting_approval: true, report: '' })
  const count = pending.plan!.tasks.length
  const edited = 'MCP 工具发现方法与输入参数'
  await dialog.getByRole('textbox', { name: '子问题 1' }).fill(edited)
  await dialog.getByRole('combobox', { name: '子问题 1 优先级' }).selectOption('4')
  await dialog.getByRole('button', { name: '删除子问题 ' + count }).click()
  await expect(dialog.getByRole('textbox')).toHaveCount(count - 1)
  await dialog.getByRole('button', { name: '添加子问题' }).click()
  const approve = dialog.getByRole('button', { name: '批准执行' })
  await expect(approve).toBeDisabled()
  await dialog.getByRole('textbox', { name: '子问题 ' + count }).fill('MCP 的 inputSchema 如何校验参数？')
  await dialog.getByRole('button', { name: '子问题 ' + count + ' 依赖子问题 1' }).click()
  const reverse = dialog.getByRole('button', { name: '子问题 1 依赖子问题 ' + count })
  await reverse.click()
  await expect(dialog.getByRole('alert')).toContainText('循环依赖')
  await expect(approve).toBeDisabled()
  await reverse.click()
  const approval = page.waitForResponse(r =>
    r.url() === url + '/approve' && r.request().method() === 'POST')
  await approve.click()
  const submitted: Plan = (await approval).request().postDataJSON()
  expect(submitted.tasks[0]).toMatchObject({ question: edited, priority: 4 })
  expect(submitted.tasks.at(-1)!.depends_on).toEqual([submitted.tasks[0].id])
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('heading', { name: question, level: 1 })).toBeVisible()
  await expect(page.getByRole('button', { name: '导出 Markdown' })).toBeEnabled()

  const final: Run = await (await page.request.get(url)).json()
  const trace: TraceEvent[] = await (await page.request.get(url + '/trace')).json()
  expect(final).toMatchObject({ state: 'COMPLETED', plan: submitted, question })
  expect(final.report).toContain('tools/list')
  expect(final.report).toContain('inputSchema')
  expect(trace.filter(e => e.kind === 'report_delta').map(e => e.data.text).join('')).toBe(final.report)
  expect(trace.filter(e => e.kind === 'approved')).toHaveLength(1)
  const first = final.citations[0]
  await page.getByRole('button', { name: '查看引用 [1]', exact: true }).first().click()
  const source = page.getByRole('dialog', { name: '引用溯源' })
  await expect(source.locator('blockquote')).toHaveText(first.text)
  await expect(source).toContainText(first.chunk_id)
  await page.keyboard.press('Escape')
  await page.getByTitle('查看 Researcher 节点').click()
  await expect(page.getByRole('combobox', { name: '智能体筛选' })).toHaveValue('Researcher')
  await page.getByRole('button', { name: '工具', exact: true }).click()
  await expect(page.getByRole('region', { name: '调用详情' })).toContainText('hybrid_kb_search')

  await page.goto(studio)
  await page.reload()
  await page.getByRole('button', { name: '历史记录' }).click()
  await page.getByRole('dialog', { name: '本机研究历史' }).getByRole('button', { name: question }).first().click()
  await expect(page.getByRole('heading', { name: question, level: 1 })).toBeVisible()
  await page.getByRole('tab', { name: '研究大纲' }).click()
  await expect(page.getByRole('tabpanel', { name: '研究大纲' })).toContainText(edited)
})

test('关闭审批框不会放行，重新打开后可取消任务', async ({ page }) => {
  const url = await submit(page, '对比 BM25 关键词检索与稠密向量召回。', true)
  const dialog = page.getByRole('dialog', { name: '审批研究大纲' })
  await dialog.getByRole('button', { name: '关闭', exact: true }).click()
  await page.getByRole('button', { name: '查看大纲', exact: true }).click()
  await dialog.getByRole('button', { name: '取消研究' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('alert')).toContainText('取消')
  await expect(page.getByRole('button', { name: '开始研究' })).toBeEnabled()
  const final: Run = await (await page.request.get(url)).json()
  expect(final).toMatchObject({ state: 'FAILED', awaiting_approval: false, report: '' })
  const trace: TraceEvent[] = await (await page.request.get(url + '/trace')).json()
  expect(trace.some(e => e.kind === 'approved' || e.data.state === 'RESEARCHING')).toBe(false)
})

test('本机偏好可读回，离线任务不携带页面临时密钥', async ({ page }) => {
  const marker = 'test-only-' + Date.now()
  const preference = '请注明统计口径与时间范围'
  const sent: string[] = []
  page.on('request', request => {
    if ((request.url() + request.postData()).includes(marker)) sent.push(request.method())
  })
  const settings = page.getByRole('dialog', { name: 'API 设置' })
  await page.getByRole('button', { name: 'API 设置' }).click()
  await settings.getByRole('button', { name: '检查连接' }).click()
  await settings.getByLabel(/研究偏好/).fill(preference)
  await settings.getByPlaceholder('仅本次页面有效').fill(marker)
  await settings.getByRole('button', { name: '保存设置' }).click()
  await expect(settings).toBeHidden()
  const url = await submit(page, '计算 (150-100)/100*100', false)
  await expect(page.getByRole('article')).toContainText('50.0')
  await expect(page.getByRole('button', { name: '导出 Markdown' })).toBeEnabled()
  const memory = await (await page.request.get(new URL('/api/memory', url).href)).json()
  expect(memory.preference).toBe(preference)
  expect(JSON.stringify(memory)).not.toContain(marker)
  expect(await (await page.request.get(url + '/trace')).text()).not.toContain(marker)
  expect(sent).toEqual([])
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain(marker)
  await page.reload()
  await page.getByRole('button', { name: 'API 设置' }).click()
  await expect(settings.getByPlaceholder('仅本次页面有效')).toHaveValue('')
  await settings.getByRole('button', { name: '检查连接' }).click()
  await expect(settings.getByLabel(/研究偏好/)).toHaveValue(preference)
  await settings.getByLabel(/研究偏好/).clear()
  await settings.getByRole('button', { name: '保存设置' }).click()
  await expect(settings).toBeHidden()
  expect((await (await page.request.get(new URL('/api/memory', url).href)).json()).preference).toBe('')
})

test('改动网关地址即清空旧密钥，切换到静态回放后恢复录制轨迹', async ({ page }) => {
  const settings = page.getByRole('dialog', { name: 'API 设置' })
  await page.getByRole('button', { name: 'API 设置' }).click()
  const base = settings.getByLabel(/接口地址/)
  const key = settings.getByPlaceholder('仅本次页面有效')
  await base.fill('https://first.example/v1')
  await key.fill('temporary-fake-key')
  await settings.getByRole('button', { name: '保存设置' }).click()
  await page.getByRole('button', { name: 'API 设置' }).click()
  await base.fill('https://second.example/v1')
  await expect(key).toHaveValue('')
  await expect(settings.getByRole('status')).toContainText('已清除旧密钥')
  await settings.getByRole('button', { name: '取消' }).click()
  const id = page.getByRole('button', { name: '复制轨迹编号' })
  const exampleId = await id.getAttribute('title')
  const question = await page.getByRole('textbox', { name: '研究课题' }).inputValue()
  const url = await submit(page, question, false)
  await expect(page.getByRole('button', { name: '导出 Markdown' })).toBeEnabled()
  await expect(id).toHaveAttribute('title', url.split('/').at(-1)!)
  await page.getByRole('combobox', { name: '运行模式' }).selectOption('replay')
  await expect(id).toHaveAttribute('title', exampleId!)
})
