import { expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { test } from './replay'
import { fixture } from './fixture'
import type { HopData, RealData } from '../src/eval/experiments'

test('二跳补查消融可按题定位，两组控制、查询与完整归档一致', async ({page}) => {
  const data = fixture<HopData>('hop')
  await page.goto('#/eval')
  await page.getByRole('link', {name: '二跳补查消融'}).click()
  const table = page.getByRole('table', {name: '四组二跳实验'})
  await expect(table.locator('tbody tr')).toHaveCount(4)
  for (const [i, group] of Object.values(data.summary.groups).entries()) {
    const row = table.locator('tbody tr').nth(i)
    await expect(row).toContainText(group.passed + '/' + group.total)
    await expect(row).toContainText(group.latency_ms.toFixed(3))
  }
  await expect(page.getByRole('table', {name: '三组架构的七项指标'})).toHaveCount(0)
  const nav = page.getByRole('navigation', {name: '选择实验题目'})
  for (const item of data.cases) {
    await nav.getByText(item.id, {exact: true}).click()
    await expect(page.locator('.xp-question')).toContainText(item.question)
    await expect(page.locator('.xp-chain code')).toHaveText('Refine → ' + item.anchor)
    await expect(page.locator('.xp-chain a').last()).toHaveAttribute('href', item.sources[1].url)
    await expect(page.getByRole('table', {name: '首轮泄漏审计'}).getByText('未召回')).toHaveCount(4)
  }
  await page.reload()
  await expect(page.locator('.xp-question')).toContainText(data.cases[11].question)
  await page.getByText('实际查询与返回片段').click()
  const detail = page.locator('.xp-raw[open] pre')
  await expect(detail).toContainText(data.cases[11].anchor)
  await page.getByRole('button', {name: '重搜原题'}).click()
  expect(JSON.parse(await detail.innerText())).toEqual(data.cases[11].arms.repeat.searches)
  await page.getByRole('button', {name: '关闭补查'}).click()
  await expect(page.locator('.xp-meta')).toContainText('未通过')
  const exported = page.waitForEvent('download')
  await page.getByRole('button', {name: '导出 JSON'}).click()
  expect(JSON.parse(readFileSync(await (await exported).path(), 'utf8'))).toEqual(data)
  await page.getByRole('link', {name: '30 题主表'}).click()
  await expect(page.locator('.ev-case')).toHaveCount(30)
})

test('真模型配对实测展示原始响应、拦截和请求计量，可导出复查', async ({page}) => {
  const data = fixture<RealData>('real')
  const item = data.cases.find(r => r.harness.blocks) ?? data.cases[0]
  await page.goto('#/eval?lab=real&case=' + item.id)
  const table = page.getByRole('table', {name: '真实模型配对结果'})
  await expect(table).toContainText(data.summary.harness.passed + '/12')
  await expect(page.locator('.xp-question')).toContainText(item.question)
  await page.getByText('模型权重 SHA-256、推理参数与完整汇总').click()
  await expect(page.locator('.xp-cost pre')).toContainText(data.model.sha256)
  const choose = page.getByLabel('选择模型调用')
  await expect(choose.locator('option')).toHaveCount(item.harness.requests)
  const index = Math.max(0, item.harness.calls.findIndex(c => c.blocks.length))
  const call = item.harness.calls[index]
  if (index > 0) await page.getByRole('button', {name: '下一个拦截'}).click()
  await expect(choose).toHaveValue(String(index))
  await page.getByText('完整请求、回包与宿主处理').click()
  const raw = page.locator('.xp-inspector .xp-raw pre')
  expect(JSON.parse(await raw.innerText())).toEqual(call)
  await page.locator('.xp-pick').getByRole('button', {name: /Direct/}).click()
  await expect(choose.locator('option')).toHaveCount(item.direct.requests)
  await expect(page.locator('.xp-call pre').last()).toHaveText(item.direct.calls[0].response.choices[0].message.content)
  const exported = page.waitForEvent('download')
  await page.getByRole('button', {name: '导出 JSON'}).click()
  expect(JSON.parse(readFileSync(await (await exported).path(), 'utf8'))).toEqual(data)
  await page.getByText('展开 12 题的配对判分和拦截数').click()
  const pairs = page.getByRole('table', {name: '真实模型逐题配对'})
  await expect(pairs.locator('tbody tr')).toHaveCount(data.cases.length)
  await pairs.getByRole('link', {name: 'H10', exact: true}).click()
  await expect(choose).toHaveValue('0')
  await expect(page.locator('.xp-call pre').first()).toContainText(data.cases[11].question)
})

test('窄屏下可核查两组独立实验，长响应与指纹不撑破页面', async ({page}) => {
  await page.setViewportSize({width: 360, height: 800})
  await page.goto('#/eval?lab=hop&case=H09')
  await page.getByText('交付报告原文').click()
  for (const name of ['二跳补查消融', '本机真模型实测']) {
    const tab = page.getByRole('link', {name})
    if (name === '本机真模型实测') {
      await tab.click()
      await page.getByText('完整请求、回包与宿主处理').click()
      await page.getByText('模型权重 SHA-256、推理参数与完整汇总').click()
    }
    await expect(tab).toHaveAttribute('aria-current', 'page')
    await expect(page.locator('.xp-title nav a')).toHaveCount(12)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  }
  await page.getByRole('link', {name: '补查修复复测'}).click()
  await page.getByText('展开 12 题的配对判分和拦截数').click()
  await page.getByText('完整请求、回包与宿主处理').click()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
})

test('修复复测是独立批次，支持选题、查询溯源和回到首批档案', async ({page}) => {
  const data = fixture<RealData>('control')
  const item = data.cases.find(r => r.id === 'A01')!
  await page.goto('#/eval?lab=real&case=A01')
  await page.getByRole('link', {name: '补查修复复测'}).click()
  await expect(page.locator('.xp-question')).toContainText(item.question)
  await expect(page.locator('.xp-answer')).toHaveCount(3)
  await expect(page.locator('.xp-comparison')).toContainText(data.summary.pinned!.passed + '/12')
  const pinned = page.locator('.xp-answer').last()
  await pinned.getByText('状态、检索与 Critic 反馈').click()
  expect(JSON.parse(await pinned.locator('pre').first().innerText()).host_queries).toEqual(item.pinned!.host_queries)
  await expect(page.locator('.xp-call pre').last()).toHaveText(item.pinned!.calls[0].response.choices[0].message.content)
  await page.getByRole('link', {name: 'H01', exact: true}).click()
  await page.reload()
  await expect(page.getByRole('link', {name: '补查修复复测'})).toHaveAttribute('aria-current', 'page')
  await expect(page.locator('.xp-question')).toContainText('H01')
  const exported = page.waitForEvent('download')
  await page.getByRole('button', {name: '导出 JSON'}).click()
  expect(JSON.parse(readFileSync(await (await exported).path(), 'utf8'))).toEqual(data)
  await page.getByRole('link', {name: '首批配对'}).click()
  await expect(page.locator('.xp-answer')).toHaveCount(2)
  await expect(page.locator('.xp-question')).toContainText('H01')
})
