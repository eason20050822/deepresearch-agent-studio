import { expect } from '@playwright/test'
import { readFileSync, readdirSync } from 'node:fs'
import { arms, callLink, type Arm, type Logs } from '../src/eval/blind/model'
import type { Call } from '../src/eval/experiments'
import type { Manifest } from '../src/types'
import { fixture } from './fixture'
import { test } from './replay'

test('断网双击后，录制与导出数据一致，字体、图标可用，无法启用模型连接', async ({ page }) => {
  await page.goto('#/studio')
  await expect(page).toHaveURL(/^file:/)
  await expect(page.getByRole('button', { name: '导出 Markdown' })).toBeEnabled()
  expect(await page.evaluate(() => navigator.onLine)).toBe(false)
  const { examples } = fixture<Manifest>('manifest')
  const ids = ['manifest', 'eval', 'corpus', 'tools', 'hop', 'real', 'control', 'blind', 'blind-calls', 'blind-tutorial',
    ...examples.map(item => item.id)]
  await expect(page.locator('script[id^="demo-"]')).toHaveCount(ids.length)
  for (const id of ids) {
    const raw = await page.locator('script[id="demo-' + id + '.json"]').textContent()
    expect(JSON.parse(raw!), id).toEqual(fixture(id))
  }
  await expect(page.locator('.wordmark img')).toHaveAttribute('src', /^data:image\/svg/)
  expect(await page.locator('.wordmark img').evaluate(img => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0)
  const fonts = await page.evaluate(async () => {
    await document.fonts.ready
    return [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family).join(' ')
  })
  expect(fonts).toContain('Manrope Variable')
  expect(fonts).toContain('IBM Plex Mono')
  await page.getByLabel('运行模式').selectOption('real')
  await expect(page.getByRole('dialog')).toContainText('静态回放')
  await expect(page.locator('input[type=password]')).toHaveCount(0)
  await expect(page.getByLabel('运行模式')).toHaveValue('replay')
})

test('从后端原始回包独立核验断网版，四组最后一次调用均能直达', async ({page}) => {
  test.setTimeout(90_000)
  const raw = new URL('../../backend/eval/blind_v3/raw/', import.meta.url)
  const files = readdirSync(raw).filter(name => /^V\d{2}\.json$/.test(name)).sort()
  expect(files).toHaveLength(24)
  await page.goto(callLink('V01', 'A', 1))
  const embedded: Logs = JSON.parse((await page.locator('script[id="demo-blind-calls.json"]').textContent())!)
  const payload = page.locator('.xp-inspector .xp-raw pre')
  let count = 0
  for (const file of files) {
    const row: {id: string; arms: Record<Arm, {calls: Call[]}>} =
      JSON.parse(readFileSync(new URL(file, raw), 'utf8'))
    for (const arm of arms) {
      const calls = row.arms[arm].calls
      const hash = callLink(row.id, arm, calls.length)
      expect(embedded.calls[row.id][arm], hash).toEqual(calls)
      // 失败和重试也必须能定位。相同模型正文不能用来区分两次独立请求。
      const last = calls.at(-1)!
      await page.evaluate(value => { location.hash = value }, hash)
      await expect(payload).toContainText(last.response.id)
      expect(JSON.parse((await payload.textContent())!), hash).toEqual(last)
      count += calls.length
    }
  }
  expect(count).toBe(762)
})
