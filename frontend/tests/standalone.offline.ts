import { expect } from '@playwright/test'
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
