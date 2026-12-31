import { defineConfig } from '@playwright/test'
import shared from './playwright.offline.config'
import { pagesURL } from './tests/target'

// 发布后的只读复核。只访问固定 Pages 子路径，不启动本机开发服务。
export default defineConfig({
  ...shared,
  testIgnore: '**/standalone.offline.ts',
  timeout: 90_000,
  expect: {timeout: 30_000},
  use: { ...shared.use, offline: false, baseURL: pagesURL },
})
