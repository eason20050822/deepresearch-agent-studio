/** 复用生产入口。只把公开的录制、语料、评测和工具描述带到 file://。 */
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { build } from 'vite'
import { singleZip } from './single-zip.mjs'

const root = resolve(import.meta.dirname, '..')
const target = resolve(root, '../standalone')
const { output } = await build({
  // 不读取开发机的 .env，也不把启动进程的 VITE_* 变量打入可转发的文件。
  root, mode: 'standalone', envDir: false, envPrefix: [],
  build: {
    write: false, copyPublicDir: false, modulePreload: false, cssCodeSplit: false,
    assetsInlineLimit: Number.MAX_SAFE_INTEGER,
    rolldownOptions: { output: { codeSplitting: false } },
    license: { fileName: 'licenses.md' },
  },
})

// 若升级 Vite 后又出现外置资源，构建必须失败，避免在面试现场才发现缺文件。
const script = output.find(file => file.type === 'chunk' && file.isEntry)
const styles = output.find(file => file.fileName.endsWith('.css'))
const template = output.find(file => file.fileName === 'index.html')
const notices = output.find(file => file.fileName === 'licenses.md')
assert(script && styles && template && notices && output.length === 4, output.map(f => f.fileName).join(', '))
assert.deepEqual([...script.imports, ...script.dynamicImports], [])
assert.doesNotMatch(styles.source, /@import\b|<\/style/i)
for (const [, url] of styles.source.matchAll(/url\(\s*["']?([^"')]+)/gi)) {
  assert.match(url, /^(data:|#)/i, 'CSS 引用了外部资源')
}

const readDemo = async file => JSON.parse(await readFile(resolve(root, 'public/demo', file), 'utf8'))
const manifest = await readDemo('manifest.json')
const files = [
  'manifest.json', 'corpus.json', 'eval.json', 'tools.json', 'hop.json', 'real.json', 'control.json',
  'blind.json', 'blind-calls.json', 'blind-tutorial.json',
]
for (const { id } of manifest.examples) {
  assert.match(id, /^[a-z0-9_-]+$/)
  files.push(id + '.json')
}
assert.equal(new Set(files).size, files.length, '录制名称重复')

// 数据作为不可执行文本存放。即使原文含有 HTML 结束标签也不会提前截断。
function record(id, value) {
  const json = JSON.stringify(value).replaceAll('<', '\\u003c')
  return '<script type="application/json" id="' + id + '">' + json + '</script>'
}
const data = await Promise.all(files.map(async name => record('demo-' + name, await readDemo(name))))
data.push(record('licenses', {
  project: await readFile(resolve(root, '../LICENSE'), 'utf8'),
  dependencies: notices.source,
}))

const js = script.code.replace(/\r\n?/g, '\n')
assert.doesNotMatch(js, /<\/script|<!--/i)
const digest = createHash('sha256').update(js).digest('base64')
const policy = "default-src 'none'; base-uri 'none'; form-action 'none'; img-src data:; font-src data:; "
  + "style-src 'unsafe-inline'; script-src 'sha256-" + digest + "'"
const html = template.source
  .replace('<head>', () => '<head>\n    <meta http-equiv="Content-Security-Policy" content="' + policy + '" />')
  .replace(/<link\b[^>]*rel="stylesheet"[^>]*>/, () => '<style>' + styles.source + '</style>')
  .replace(/<script\b[^>]*src="[^"]+"[^>]*><\/script>/, () =>
    data.join('\n') + '\n<script type="module">' + js + '</script>')
assert(html.includes(policy) && html.includes('<style>') && html.includes('id="demo-manifest.json"'))
assert.doesNotMatch(html, /<script\b[^>]*\bsrc=|<link\b[^>]*href="(?!data:)/i)

await mkdir(target, { recursive: true })
const file = resolve(target, 'DeepResearch-Studio.html')
const archive = resolve(target, 'DeepResearch-Studio.zip')
const zip = singleZip('DeepResearch-Studio.html', html)
await writeFile(file, html)
await writeFile(archive, zip)
console.log('%s · %d JSON · %d bytes', file, files.length, Buffer.byteLength(html))
console.log('%s · 1 HTML · %d bytes', archive, zip.length)
