import { expect, test as base } from '@playwright/test'
import { copyFile, unlink } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'
import { pagesURL } from './target'

/** 让同一组 Hash 路由断言覆盖 Pages 和只剩一个文件的断网目录。 */
export const test = base.extend({
  baseURL: async ({ baseURL, offline }, use, info) => {
    if (!offline) return use(baseURL)
    const onlyFile = info.outputPath('面试 演示 #1.html')
    const built = new URL('../../standalone/DeepResearch-Studio.html', import.meta.url)
    await copyFile(process.env.STUDIO_TEST_HTML || built, onlyFile)
    try {
      await use(pathToFileURL(onlyFile).href)
    } finally {
      await unlink(onlyFile)
    }
  },
  page: async ({ page, baseURL, offline }, use, info) => {
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => {
      if (message.type() === 'error') errors.push(message.text())
    })
    page.on('request', request => {
      const url = new URL(request.url())
      url.hash = ''
      if (offline) {
        // 离线模式连相邻目录中的文件也不能读取，允许刷新同一文档。
        if (url.href !== baseURL || request.resourceType() !== 'document') errors.push(url.href)
      } else if (baseURL === pagesURL && (
        !url.href.startsWith(pagesURL) || request.method() !== 'GET' || url.pathname.includes('/api/')
      )) {
        errors.push(url.href)
      } else if (!info.tags.includes('@live') && /^\/api(?:\/|$)/.test(url.pathname)) {
        errors.push(url.href)
      }
    })
    await page.route(/^https?:/, route => {
      const url = new URL(route.request().url())
      if (baseURL === pagesURL) {
        const allowed = !offline && url.href.startsWith(pagesURL) &&
          route.request().method() === 'GET' && !url.pathname.includes('/api/')
        return allowed ? route.continue() : route.abort()
      }
      const host = url.hostname
      return !offline && ['127.0.0.1', 'localhost'].includes(host) ? route.continue() : route.abort()
    })
    await use(page)
    expect(errors).toEqual([])
  },
})
