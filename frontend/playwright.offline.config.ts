import { defineConfig } from '@playwright/test'
import shared from './playwright.config'

// 单文件复用正式站的交互断言。这里既不启动 Vite，也不启动 FastAPI。
export default defineConfig({
  ...shared,
  webServer: [],
  testMatch: ['**/static.spec.ts', '**/labs.spec.ts', '**/experiments.spec.ts',
    '**/blind.spec.ts', '**/standalone.offline.ts'],
  grepInvert: /@live/,
  use: { ...shared.use, offline: true, serviceWorkers: 'block' },
})
