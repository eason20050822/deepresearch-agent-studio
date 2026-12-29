import { defineConfig } from '@playwright/test'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'

const localPython = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
const python = process.env.PYTHON || (existsSync(resolve('..',localPython)) ? localPython : 'python')
// 只选 FastAPI 已允许的回环来源，避免和另一个项目的 Vite 预览冲突。
const previewPort = process.env.STUDIO_TEST_PORT === '5173' ? 5173 : 4173
const previewURL = 'http://127.0.0.1:' + previewPort + '/'

/** 前端使用生产构建。测试后端独占内存库，拒绝复用正在运行的用户服务。 */
export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  expect: { timeout: 8_000 },
  use: {
    browserName: 'chromium',
    baseURL: previewURL,
    viewport: { width: 1440, height: 960 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    locale: 'zh-CN',
  },
  workers: 2,
  reporter: 'list',
  webServer: [
    {
      command: `"${python}" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --log-level warning`,
      cwd: '..',
      url: 'http://127.0.0.1:8000/api/health',
      env: { STUDIO_DB: ':memory:', LLM_MODE: 'offline', PYTHONUTF8: '1' },
      reuseExistingServer: false,
    },
    {
      command: 'node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port ' + previewPort + ' --strictPort',
      url: previewURL,
      reuseExistingServer: false,
    },
  ],
})
