import { expect, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { test } from './replay'
import { fixture } from './fixture'
import { armNames, arms, labels, labLink, titleFor, type BlindData, type Logs, type Tutorial } from '../src/eval/blind/model'
import { num } from '../src/eval/experiments'

const tutorial = fixture<Tutorial>('blind-tutorial')
const lesson = tutorial.scenarios[0]

function study() {
  const data = fixture<BlindData>('blind')
  const measured = data.cases.filter(r => r.graph?.edges.length && !r.arms.D.failed)
  const trial = measured.find(r => r.graph!.evidence.some(p => p.hunted && !p.initial)) ?? measured[0]
  return {data, trial}
}

async function fits(page: Page, width: number) {
  await page.evaluate(() => document.fonts.ready)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

test('从工作台直接打开审校与盲测，返回后保留当前课题和审批选项', async ({page}) => {
  await page.goto('#/studio')
  const nav = page.getByRole('navigation', {name: 'v3 实验'})
  const question = page.getByRole('textbox', {name: '研究课题'})
  const approval = page.getByRole('switch', {name: '人工审批大纲'})
  await expect(page.locator('.example-chip')).toHaveCount(5)
  await question.fill('试着比较两份不同统计口径的年报')
  await approval.click()
  await nav.getByRole('link', {name: '声明审校示例'}).click()
  await expect(page.locator('.cg-claim')).toHaveCount(lesson.graph.sentences.length)
  await page.goBack()
  await expect(question).toHaveValue('试着比较两份不同统计口径的年报')
  await nav.getByRole('link', {name: '7B 盲测'}).click()
  await expect(page.locator('.cg-whisker').first()).toBeVisible()
  await page.getByRole('link', {name: '研究工作台', exact: true}).click()
  await expect(question).toHaveValue('试着比较两份不同统计口径的年报')
  await expect(approval).toBeChecked()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('24 道题逐题核对链接、四类裁决、图谱与全量封存档案', async ({page}) => {
  const {data} = study()
  test.setTimeout(60_000)
  await page.goto('#/eval')
  await page.getByRole('link', {name: '声明审校与盲测'}).click()
  await expect(page.locator('.ev-heading')).toContainText(num(data.requests) + ' 次真实调用')
  const questions = page.getByLabel('选择盲测题')
  await expect(questions.locator('option')).toHaveCount(24)
  for (const row of data.cases) {
    await questions.selectOption(row.id)
    await expect(page.locator('.cg-question h2')).toHaveText(row.question)
    await expect(page.locator('.cg-d-status')).toContainText(row.arms.D.score.passed ? '通过' : '未通过')
    await expect(page.locator('.cg-warning')).toHaveCount(row.arms.D.failed ? 1 : 0)
    const graph = row.graph
    await expect(page.locator('.cg-map')).toHaveCount(graph ? 1 : 0)
    if (!graph) continue
    await expect(page.locator('.cg-claim')).toHaveCount(graph.sentences.length)
    await expect(page.locator('.cg-drawing path')).toHaveCount(graph.edges.length)
    await expect(page.locator('.cg-right')).toHaveCount(new Set(graph.edges.map(e => e.evidence)).size)
    for (const s of graph.sentences) {
      const btn = page.locator('.cg-claim[data-id="' + s.id + '"]')
      await expect(btn).toContainText(labels[s.label])
      await btn.click()
      await expect(page.locator('.cg-new')).toContainText(s.text)
      const edges = graph.edges.filter(e => e.claim === s.id)
      await expect(page.locator('.cg-drawing path[data-linked=true]')).toHaveCount(edges.length)
      await expect(page.locator('.cg-quote')).toHaveCount(edges.length)
      for (const e of edges) {
        const cards = page.locator('.cg-quote[data-proof="' + e.evidence + '"][data-relation="' + e.relation + '"]')
        await expect(cards.locator('blockquote').filter({hasText: e.quote}).first()).toBeVisible()
      }
    }
  }
  await page.getByLabel('下一题').click()
  await expect(questions).toHaveValue(data.cases[0].id)
  await page.getByLabel('上一题').click()
  await expect(questions).toHaveValue(data.cases.at(-1)!.id)
  await page.reload()
  await expect(questions).toHaveValue(data.cases.at(-1)!.id)
  const file = page.waitForEvent('download')
  await page.getByRole('button', {name: '导出盲测与图谱'}).click()
  expect(JSON.parse(readFileSync(await (await file).path(), 'utf8'))).toEqual(data)
})

test('点击右列端点定位原句、出处和高亮的读数，审校后可查看独立评分', async ({page}) => {
  const {data, trial} = study()
  await page.goto(labLink(trial.id))
  const g = trial.graph!
  const proof = g.evidence.find(p => p.hunted && !p.initial && g.edges.some(e => e.evidence === p.id))
    ?? g.evidence.find(p => p.id === g.edges[0].evidence)!
  await page.getByRole('button', {name: '定位证据 ' + titleFor(proof.doc_id) + ' '}).click()
  const quote = page.locator('.cg-quote[data-focus=true]').first()
  await expect(quote).toHaveAttribute('data-proof', proof.id)
  if (proof.hunted && !proof.initial) await expect(quote).toContainText('猎手新增')
  await expect(quote.locator('mark')).toBeVisible()
  await quote.locator('summary').click()
  const card = data.cards[proof.doc_id]
  await expect(quote.locator('.cg-source')).toContainText(card.citation.locator)
  await expect(quote.getByRole('link')).toHaveAttribute('href', card.url)
  await expect(page.getByLabel('盲测判分')).toContainText(trial.gold.rationale)
  await page.getByText('查看这道题的同稿复核与原始计分').click()
  const record = JSON.parse(await page.locator('.cg-notes pre').innerText())
  expect(record).toEqual({score: trial.arms.D.score, initial: trial.shadow, repeat: trial.repeat, gold: trial.gold})
})

test('教学例同时展示正反证、年份差异、范围收窄、拒答和三种反查', async ({page}) => {
  await page.goto(labLink('demo'))
  await expect(page.getByText('虚构教学例 · 不计入盲测')).toBeVisible()
  await expect(page.locator('.cg-diff del')).toHaveText(['2022年', /12/])
  await expect(page.locator('.cg-diff ins')).toHaveText(['2023年', /22/])
  for (const [kind, value] of [['SUPPORTS', '22'], ['CONTRADICTS', '23'], ['OUTDATED', '12']]) {
    await expect(page.locator('.cg-quote[data-relation=' + kind + '] mark')).toContainText(value)
  }
  await expect(page.locator('.cg-probe')).toHaveCount(3)
  for (const [i, q] of lesson.graph.queries.filter(q => q.drafts.includes('d1')).entries()) {
    const search = page.locator('.cg-probe').nth(i)
    await expect(search).toContainText(q.query)
    await search.locator('summary').click()
    await expect(search.locator('li')).toHaveCount(q.hits.length)
  }
  await page.locator('.cg-left').nth(4).click()
  await expect(page).toHaveURL(/claim=s5$/)
  await page.reload()
  await expect(page.locator('.cg-claim[aria-pressed=true]')).toContainText('周末')
  await expect(page.locator('.cg-changes del').first()).toHaveText('工作日')
  await expect(page.locator('.cg-changes ins').first()).toHaveText('周末')
  await expect(page.locator('.cg-quote[data-relation=SCOPE_MISMATCH]').first()).toContainText('工作日')
  await page.locator('.cg-claim').last().click()
  await expect(page.locator('.cg-diff')).toContainText('拒绝子结论')
  await expect(page.locator('.cg-new')).toContainText('无法确认')
  await expect(page.getByLabel('本机证据包 JSON')).toHaveCount(0)
})

test('模拟证据失效能区分必要段和替代段，切换变体不改原始证书', async ({page}) => {
  await page.goto(labLink('demo'))
  await page.getByRole('button', {name: '模拟移除 E4'}).click()
  await expect(page.locator('.cg-sim')).toContainText('S1 失去支撑')
  await page.getByRole('button', {name: '模拟移除 E2'}).click()
  await expect(page.locator('.cg-sim')).toContainText('可改用 E7')
  await page.getByRole('button', {name: '恢复', exact: true}).click()
  await page.getByText('逐句覆盖证书与单点风险').click()
  await page.getByRole('button', {name: 'E7', exact: true}).click()
  await expect(page.locator('.cg-quote[data-focus=true]')).toHaveAttribute('data-proof', 'source7:p1:c1')
  for (const s of [...tutorial.scenarios.slice(1), lesson]) {
    await page.getByRole('button', {name: s.title, exact: true}).click()
    await expect(page.locator('.cg-claim')).toHaveCount(s.graph.sentences.length)
    await expect(page.locator('.cg-score').first()).toContainText(s.graph.cut.size + ' 段最小覆盖')
    await page.getByText('声明、边与原文 JSON').click()
    expect(JSON.parse(await page.locator('.cg-foot details[open] pre').innerText())).toEqual(s.graph)
  }
})

test('所有指标、主要差值、胜负和逐题矩阵与同一批配对统计一致', async ({page}) => {
  const {data, trial} = study()
  await page.goto(labLink(trial.id, 'pairs'))
  const metric = page.getByRole('combobox', {name: '对比指标'})
  const summary = data.summary
  const tbl = page.getByRole('table', {name: '配对差值与区间'})
  for (const k of Object.keys(summary.arms.A.metrics)) {
    await metric.selectOption(k)
    const rows = page.locator('.cg-whisker')
    await expect(rows).toHaveCount(summary.shadow.metrics[k] ? 6 : 4)
    await expect(tbl.locator('.cg-main-pair')).toHaveCount(2)
    for (const [i, arm] of arms.entries()) {
      const m = summary.arms[arm].metrics[k]
      const fmt = (v: number) => k === 'tokens' ? v.toLocaleString('zh-CN', {maximumFractionDigits: 3}) :
        k === 'latency_ms' ? num(v / 1000) + ' s' : num(v * 100) + '%'
      await expect(rows.nth(i).locator('strong')).toHaveText(m.estimate == null ? '—' : fmt(m.estimate))
      if (m.low != null && m.high != null) {
        await expect(rows.nth(i)).toContainText(fmt(m.low) + ' 至 ' + fmt(m.high))
      }
    }
    const contrast = summary.contrasts['D-C']
    if (k === 'accuracy') {
      await expect(tbl.locator('.cg-main-pair').last()).toContainText(contrast.paired.wins + ' / ' + contrast.paired.losses)
    }
  }
  await page.getByText('展开完整统计、冻结提交和设备信息').click()
  const dump = JSON.parse(await page.locator('.cg-method pre').innerText())
  expect(dump.summary).toEqual(summary)
  expect(dump.lineage).toEqual(data.lineage)
  await page.getByText('逐组核对累计请求、检索、拦截与 Token').click()
  for (const [i, a] of arms.entries()) {
    const costs = page.locator('.cg-consumption section').nth(i)
    await expect(costs.locator('dd').nth(3)).toHaveText(num(summary.arms[a].totals.tokens))
    const f = summary.families.update[a]
    await expect(page.locator('.cg-family-grid button').nth(1).locator('span').nth(i))
      .toContainText(f.total + ' / ' + f.count)
  }
  const matrix = page.getByRole('table', {name: '24 题盲测逐题结果'})
  await expect(matrix.locator('tbody tr')).toHaveCount(24)
  for (const [i, row] of data.cases.entries()) {
    const icons = matrix.locator('tbody tr').nth(i).locator('td svg')
    const states = [...arms.map(a => row.arms[a]), row.shadow, row.repeat]
    expect(await icons.evaluateAll(list => list.map(el => el.getAttribute('aria-label'))))
      .toEqual(states.map(t => t.failed ? '流程失败' : t.score.passed ? '通过' : '未通过'))
  }
  const pick = page.getByLabel('筛选盲测题')
  await page.getByRole('button', {name: '查看年份更新的六道题'}).click()
  await expect(pick).toHaveValue('update')
  await expect(matrix.locator('tbody tr')).toHaveCount(6)
  await pick.selectOption('change')
  await expect(matrix.locator('tbody tr')).toHaveCount(data.cases.filter(r => r.arms.C.score.passed !== r.arms.D.score.passed).length)
  await pick.selectOption('scope')
  await expect(matrix.locator('tbody tr')).toHaveCount(6)
  await matrix.getByRole('link').last().click()
  await expect(page.getByLabel('选择盲测题')).toHaveValue(data.cases.filter(r => r.family === 'scope').at(-1)!.id)
  await expect(page.locator('.cg-question')).toBeInViewport()
})

test('原始调用按需读取，可逐组查收发消息、选择调用并导出', async ({page, offline}) => {
  const {trial} = study()
  const logs = fixture<Logs>('blind-calls')
  let requests = 0
  page.on('request', r => {if (r.url().endsWith('/blind-calls.json')) requests++})
  await page.goto(labLink(trial.id))
  await expect(page.locator('.cg-map')).toBeVisible()
  expect(requests).toBe(0)
  await page.getByRole('link', {name: '原始调用'}).click()
  await page.getByText('完整请求、回包与宿主处理').click()
  expect(requests).toBe(offline ? 0 : 1)
  const select = page.getByLabel('选择模型调用')
  for (const a of arms) {
    const batch = logs.calls[trial.id][a]
    await page.locator('.xp-pick').getByRole('button', {name: armNames[a] + ' ·'}).click()
    await expect(page.locator('.cg-trace h2')).toContainText(a + ' · ' + armNames[a])
    await expect(select.locator('option')).toHaveCount(batch.length)
    const call = batch.at(-1)!
    await select.selectOption(String(batch.length - 1))
    // hashchange 和 React 渲染可能晚于 selectOption。响应 ID 能区分正文恰好相同的两次实测。
    const payload = page.locator('.xp-inspector pre').last()
    await expect(payload).toContainText(call.response.id)
    expect(JSON.parse(await payload.innerText())).toEqual(call)
    await expect(page.locator('.xp-call pre').last()).toHaveText(call.response.choices[0].message.content)
    await expect(page.locator('.cg-trace .xp-meta').first()).toContainText(num(trial.arms[a].tokens))
  }
  const file = page.waitForEvent('download')
  await page.getByRole('button', {name: '导出本题四组调用'}).click()
  expect(JSON.parse(readFileSync(await (await file).path(), 'utf8'))).toEqual(logs.calls[trial.id])
  await page.getByLabel('下一题').click()
  await expect(select).toHaveValue('0')
  expect(requests).toBe(offline ? 0 : 1)
})

test('减少动态效果时从桌面切到窄屏，主导航逐帧贴合视口', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'})
  await page.setViewportSize({width: 1440, height: 844})
  await page.goto(labLink('V12', 'calls') + '&arm=C&call=1')
  await expect(page.locator('.xp-call')).toBeVisible()
  const overflow = await page.evaluateHandle(async () => {
    await document.fonts.ready
    const frames: number[][] = []
    const measure = () => {
      const width = document.documentElement.scrollWidth
      if (width > window.innerWidth) frames.push([window.innerWidth, width])
    }
    window.addEventListener('resize', measure)
    return {frames, finish: () => window.removeEventListener('resize', measure)}
  })
  for (const width of [360, 768, 320]) {
    await page.setViewportSize({width, height: 844})
    await fits(page, width)
  }
  expect(await overflow.evaluate(({frames, finish}) => {
    finish()
    return frames
  })).toEqual([])
  await overflow.dispose()
  const navigation = page.getByRole('navigation', {name: '主导航'})
  // 未指定 transition-property 的元素默认为 all，非零时长会把断点布局也变成动画。
  expect(await navigation.evaluate(el => getComputedStyle(el).transitionDuration)).toBe('0s')
})

test('窄屏下长问题、图节点、置信区间和原始回包均留在屏内', async ({page}) => {
  const width = 320
  await page.setViewportSize({width, height: 760})
  await page.goto(labLink('demo'))
  await page.locator('.cg-claim').first().click()
  await page.locator('.cg-quote').first().locator('summary').click()
  await page.locator('.cg-probe').first().locator('summary').click()
  await fits(page, width)
  await page.getByRole('link', {name: '配对结果'}).click()
  await page.getByLabel('对比指标').selectOption('accuracy')
  await fits(page, width)
  await page.getByLabel('对比指标').selectOption('tokens')
  await page.getByText('逐组核对累计请求、检索、拦截与 Token').click()
  await fits(page, width)
  await page.getByRole('link', {name: '原始调用'}).click()
  await page.getByText('完整请求、回包与宿主处理').click()
  await fits(page, width)
  await page.getByRole('link', {name: '逐句审校'}).click()
  await page.getByText('查看这道题的同稿复核与原始计分').click()
  await fits(page, width)
})

test('异批次日志拒绝显示，重试后用同批次真实回包恢复 @live', async ({page}) => {
  const {trial} = study()
  await page.route('**/demo/blind-calls.json', route => route.fulfill({
    json: {records_sha256: 'wrong-batch', calls: {}},
  }), {times: 1})
  await page.goto(labLink(trial.id, 'calls'))
  await expect(page.getByRole('alert')).toContainText('请求日志与盲测批次不一致')
  await expect(page.locator('.xp-inspector')).toHaveCount(0)
  await page.getByRole('button', {name: '重试'}).click()
  await expect(page.getByLabel('选择模型调用').locator('option')).toHaveCount(trial.arms.D.requests)
})

test('本机模式可修改材料，审校草稿和全流程均使用本机内存后端 @live', async ({page}) => {
  await page.goto('/?local=1' + labLink('demo'))
  await page.getByText('用自己的证据卡在本机重算').click()
  await page.getByRole('button', {name: '追加一张'}).click()
  await expect(page.getByLabel('卡片 8 原句')).toBeVisible()
  await page.getByRole('button', {name: '移除末张'}).click()
  await page.getByLabel('卡片 5 原句').fill('澄湖在2023年，按运营日口径，日均客流为21万人次。')
  await page.getByRole('button', {name: '审校我的草稿'}).click()
  await expect(page.locator('.cg-claims')).toContainText('21万人次')
  await page.getByRole('button', {name: '编辑 JSON'}).click()
  const input = page.getByLabel('本机证据包 JSON')
  await expect(input).toHaveValue(/21万人次/)
  await input.fill('{')
  await page.getByRole('button', {name: '审校我的草稿'}).click()
  await expect(page.getByRole('alert')).toContainText('JSON')
  await input.fill(JSON.stringify(tutorial.packet).replaceAll('澄湖', '新桥'))
  for (const [path, name] of [['audit', '审校我的草稿'], ['research', '忽略草稿，从规划开始']]) {
    const request = page.waitForResponse(r => r.url().endsWith('/api/claims/' + path) && r.request().method() === 'POST')
    await page.getByRole('button', {name}).click()
    const reply = await request
    expect(reply.status()).toBe(200)
    expect('draft' in reply.request().postDataJSON()).toBe(path === 'audit')
    const body = await reply.json()
    await expect(page.locator('.cg-lesson h2')).toContainText('本机材料')
    await expect(page.locator('.cg-lesson p').first()).toContainText('新桥')
    await expect(page.locator('.cg-claim')).toHaveCount(body.graph.sentences.length)
    await expect(page.locator('.cg-new')).toContainText(body.graph.sentences[0].text)
    const file = page.waitForEvent('download')
    await page.getByRole('button', {name: '导出本机审校结果'}).click()
    expect(JSON.parse(readFileSync(await (await file).path(), 'utf8'))).toEqual(body)
    expect(decodeURIComponent(page.url())).not.toContain('新桥')
  }
  await page.reload()
  await expect(page.locator('.cg-lesson h2')).toContainText('虚构教学例')
  await expect(page.getByRole('button', {name: '导出本机审校结果'})).toHaveCount(0)
})

test('离开教学例后，迟到的本机审校结果不会改写当前地址 @live', async ({page}) => {
  await page.goto('/?local=1' + labLink('demo'))
  await page.getByText('用自己的证据卡在本机重算').click()
  const endpoint = '**/api/claims/audit'
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  await page.route(endpoint, async route => {
    const response = await route.fetch()
    await gate
    await route.fulfill({response})
  }, {times: 1})
  const submitted = page.waitForRequest(endpoint)
  await page.getByRole('button', {name: '审校我的草稿'}).click()
  await submitted
  await page.getByRole('link', {name: '配对结果'}).click()
  await expect(page.locator('.cg-matrix')).toBeVisible()
  const current = page.url()
  const returned = page.waitForResponse(endpoint)
  release()
  const reply = await returned
  expect(reply.ok()).toBeTruthy()
  await reply.finished()
  await page.evaluate(() => new Promise<void>(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
  expect(page.url()).toBe(current)
  await expect(page.locator('.cg-matrix')).toBeVisible()
})

test('D 初稿可同时与原观察、等次数重搜及独立直发结果对照', async ({page}) => {
  const {trial} = study()
  await page.goto(labLink(trial.id))
  const controls = page.getByLabel('对照审校结果')
  const side = controls.locator('.cg-sides > section')
  for (const [i, baseline] of [trial.shadow, trial.repeat, trial.arms.C].entries()) {
    await controls.getByRole('button').nth(i).click()
    const queries = baseline.searches.filter(s => s.agent === 'Repeat').length
    if (i < 2) {
      await expect(side.first()).toContainText('追加 ' + queries + ' 次检索')
      await expect(side.last()).toContainText('追加 ' + trial.graph!.queries.length + ' 次检索')
      if (i === 1) expect(queries).toBe(trial.graph!.queries.length)
    } else await expect(controls).toContainText('初稿可能不同')
    await expect(side.first().locator('.xp-pass, .xp-fail')).toHaveText(baseline.score.passed ? '通过' : '未通过')
    await expect(side.last().locator('.cg-extract')).toContainText(trial.graph!.sentences[0].text)
  }
})

test('逐组核对资料池和命中阶段，闭卷看不到证据，未命中的卡仍可回查', async ({page}) => {
  const {trial, data} = study()
  const cards = Object.values(data.cards)
  await page.goto(labLink(trial.id))
  await page.locator('.cg-library > summary').click()
  const groups = page.getByRole('group', {name: '资料检索组别'})
  const stage = page.getByRole('group', {name: '获取阶段与引用'})
  const list = page.locator('.cg-doclist > details')
  await expect(list).toHaveCount(cards.length)
  for (const [i, a] of arms.entries()) {
    await groups.getByRole('button').nth(i).click()
    const links = trial.arms[a].searches.filter(s => s.ok).flatMap(s => s.hits)
    await stage.getByRole('button', {name: '未命中'}).click()
    await expect(list).toHaveCount(cards.length - new Set(links.map(x => x.split(':')[0])).size)
  }
  await stage.getByRole('button', {name: '全部'}).click()
  const search = page.getByLabel('查找盲测资料')
  await search.fill('card01')
  await expect(list).toHaveCount(1)
  await list.locator('summary').click()
  await expect(list).toContainText(data.cards.card01.citation.locator)
  await search.fill('不存在的来源xyz')
  await expect(page.locator('.cg-doclist [role=status]')).toBeVisible()
  await search.clear()
  await stage.getByRole('button', {name: '判分材料'}).click()
  await expect(list).toHaveCount(new Set(trial.gold.facts.flatMap(f => f.documents)).size)
})

test('分享的分歧题、组别、检索词和原始调用在刷新、前进后退后仍能查证', async ({page}) => {
  const {data} = study()
  const logs = fixture<Logs>('blind-calls')
  const drift = data.cases.find(r => r.arms.C.score.passed && !r.arms.B.score.passed)!
  const runs = logs.calls[drift.id].B
  const at = runs.findIndex(r => r.blocks.some(b => b.code === 'query_drift'))
  expect(at).toBeGreaterThan(0)
  await page.goto(labLink(drift.id, 'pairs'))
  const change = page.getByRole('group', {name: '追溯主要比较中通过状态改变的题'})
  for (const [a, b] of [['C','B'], ['D','C']] as const) {
    const group = data.cases.filter(r => r.arms[a].score.passed !== r.arms[b].score.passed)
    for (const r of group) {
      const sign = r.arms[a].score.passed ? ' 新通过 ' : ' 退步 '
      await expect(change.getByRole('link', {name: a + '-' + b + sign + r.id})).toHaveAttribute('href', labLink(r.id))
    }
  }
  await expect(change).toContainText('首次发现并交付 0/16')
  await page.getByLabel('对比指标').selectOption('new_catch')
  await page.getByLabel('筛选盲测题').selectOption('change')
  await expect(page).toHaveURL(/metric=new_catch&filter=change$/)
  await page.reload()
  await expect(page.getByLabel('对比指标')).toHaveValue('new_catch')
  await expect(page.getByLabel('筛选盲测题')).toHaveValue('change')

  const target = labLink(drift.id, 'calls') + '&arm=B&call=' + (at + 1)
  await page.goto(target)
  await page.reload()
  const select = page.getByLabel('选择模型调用')
  await expect(select).toHaveValue(String(at))
  await expect(page.locator('.xp-warn').first()).toContainText('补查词偏离')
  await expect(page.locator('.xp-call pre').last()).toHaveText(runs[at].response.choices[0].message.content)
  await page.getByRole('button', {name: '下一个拦截'}).click()
  const next = runs.findIndex((r, i) => i > at && r.blocks.length)
  await expect(select).toHaveValue(String(next))
  await page.goBack()
  await expect(select).toHaveValue(String(at))
  await page.goForward()
  await expect(select).toHaveValue(String(next))
  await page.goto(labLink(drift.id, 'calls') + '&arm=invalid&call=99999')
  await expect(select).toHaveValue('0')
  await expect(page.locator('.cg-trace h2')).toContainText('D ·')
})

test('逐句查证保留最早阶段中的检索编号和段内排名，拒答不显示伪读数', async ({page}) => {
  const {data} = study()
  const first = data.cases.find(r => r.graph?.sentences.length === 1 && r.graph.sentences[0].refs.length)!
  await page.goto(labLink(first.id))
  const claim = first.graph!.sentences[0]
  const fields = page.getByLabel('拆解声明')
  for (const value of Object.values(claim.atom!)) {
    if (value) await expect(fields.locator('dl')).toContainText(value)
  }
  for (const e of first.graph!.edges) {
    const t = first.arms.D
    const index = t.searches.findIndex(q => q.ok && q.hits.includes(e.evidence))
    const hit = t.searches[index]
    await page.getByRole('button', {name: '定位证据 ' + titleFor(e.evidence.split(':')[0]) + ' '}).click()
    await expect(fields.locator('.cg-origin blockquote')).toHaveText(hit.query)
    await expect(fields.locator('.cg-origin')).toContainText('工具记录 #' + (index + 1) + ' · 第 ' + (hit.hits.indexOf(e.evidence) + 1) + ' 位')
  }
  const missed = data.cases.find(r => r.arms.D.score.false_positive)!
  await page.goto(labLink(missed.id))
  await expect(page.locator('.cg-risk')).toContainText(missed.gold.rationale)
  const refused = data.cases.find(r => r.gold.expected === 'refuse' && r.arms.D.score.passed)!
  await page.goto(labLink(refused.id))
  await expect(fields.locator('dl')).toContainText('无法确认')
  await expect(fields.locator('dl')).not.toContainText(refused.graph!.sentences[0].atom!.value)
  await expect(page.locator('.cg-risk')).toHaveCount(0)
  await expect(page.locator('.cg-origin')).toHaveCount(0)
})

test('仅用键盘复查教学例、切换读数，回包长文本可以独立滚动', async ({page}) => {
  const variant = tutorial.scenarios.find(s => s.id === 'historic')!
  await page.goto(labLink('demo'))
  const choice = page.getByRole('button', {name: variant.title, exact: true})
  await choice.focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('.cg-claim')).toHaveCount(variant.graph.sentences.length)
  const last = page.locator('.cg-left').last()
  await last.focus()
  await page.keyboard.press('Space')
  await expect(page).toHaveURL(/example=historic$/)
  await page.reload()
  await expect(choice).toHaveAttribute('aria-pressed', 'true')
  await expect(last).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.cg-new')).toContainText(variant.graph.sentences.at(-1)!.text)

  await page.setViewportSize({width: 375, height: 824})
  await page.goto(labLink('V13', 'calls') + '&arm=D&call=8')
  const prompt = page.getByRole('region', {name: '本次请求的原始输入'})
  await prompt.focus()
  await expect(prompt).toBeFocused()
  const height = await prompt.evaluate(node => node.scrollHeight - node.clientHeight)
  expect(height).toBeGreaterThan(0)
  await page.keyboard.press('PageDown')
  await expect.poll(() => prompt.evaluate(node => node.scrollTop)).toBeGreaterThan(0)
  await page.keyboard.press('Tab')
  await expect(page.getByRole('region', {name: '本次请求的模型输出'})).toBeFocused()
  await page.getByRole('link', {name: '逐句审校'}).click()
  await expect(page.locator('.ev-tabs a').first()).toBeInViewport({ratio: 0.9})
})

test('按事实追溯反证从首见、遗漏到交付，34 条事实不扩充任务分母', async ({page}) => {
  const {data} = study()
  await page.setViewportSize({width: 320, height: 824})
  await page.goto(labLink('V01', 'pairs') + '&metric=catch')
  const table = page.getByRole('table', {name: '逐条事实的可见性和交付情况'})
  const records = table.locator('tbody tr')
  const stages = page.getByRole('group', {name: 'D 组首次出现阶段'})
  const d = data.summary.arms.D.metrics
  await expect(records).toHaveCount(d.catch.count)
  await expect(table.locator('td:nth-child(5)[data-outcome=交付]')).toHaveCount(d.catch.total)
  await expect(table.locator('td:nth-child(4)[data-outcome=交付]')).toHaveCount(data.summary.arms.C.metrics.catch.total)
  await expect(stages.locator('b')).toHaveText(['16', '0', '0', '0'])
  await fits(page, 320)
  const filters = page.getByRole('group', {name: '按交付情况筛选事实'})
  await filters.getByRole('button', {name: '全部必要事实'}).click()
  await expect(records).toHaveCount(34)
  await expect(stages.locator('b')).toHaveText(['28', '4', '0', '2'])
  const refs = await records.locator('a').evaluateAll(links => links.map(a => a.getAttribute('href')))
  const expected = data.cases.flatMap(row => row.arms.D.score.facts.map(f => {
    const sentence = row.graph?.sentences.find(s => s.refs.some(ref => f.matching_chunks.includes(ref)))
    return labLink(row.id, 'audit', sentence?.id)
  }))
  expect(refs).toEqual(expected)
  await filters.getByRole('button', {name: 'D 未交付'}).click()
  await expect(records).toHaveCount(5)
  await filters.getByRole('button', {name: 'C、D 交付不同'}).click()
  // 四条预标反证，另有一条书目事实在 C 的主答案中提到却未引用对应书目。
  const differences = data.cases.flatMap(row => row.arms.D.score.facts.filter((d, i) => {
    const c = row.arms.C.score.facts[i]
    return (d.expressed && d.cited) !== (c.expressed && c.cited)
  }))
  expect(differences.filter(f => f.counter)).toHaveLength(4)
  expect(differences.filter(f => !f.counter).map(f => f.label)).toEqual(['书目编号'])
  await expect(records).toHaveCount(differences.length)
  const book = records.filter({hasText: 'V16'})
  await expect(book.locator('td').nth(2)).toHaveText('缺引')
  await expect(book.locator('td').nth(3)).toHaveText('交付')
  const exception = records.filter({hasText:'V08'})
  await expect(exception.locator('td').nth(2)).toHaveText('正文')
  await expect(exception.locator('td').nth(3)).toHaveText('交付')
  await exception.getByRole('link').click()
  await expect(page.locator('.cg-claim[aria-pressed=true]')).toContainText('国内旅客')
  await expect(page.locator('.cg-new')).toContainText('-0.1%')
})

test('覆盖练习用真实证书对比贪心和最小解，并区分可替代与单点失效', async ({page}) => {
  const x = tutorial.exercise
  await page.goto(labLink('demo') + '&example=cover')
  const game = page.getByRole('region', {name: '尝试用最少的段落覆盖所有结论'})
  const status = game.getByRole('status')
  await expect(status).toContainText('已选 0 段')
  await expect(page.locator('.cg-claim')).toHaveCount(7)
  await expect(page.locator('.cg-claim small')).toHaveCount(1)
  await game.getByRole('button', {name: '试贪心选择'}).click()
  await expect(status).toContainText('已选 4 段 · 覆盖 7/7')
  await expect(status).toContainText('还可少用 1 段')
  await game.getByRole('button', {name: '查看最小解'}).click()
  await expect(status).toContainText('已选 3 段 · 覆盖 7/7')
  await expect(status).toContainText('达到最小覆盖')
  const selected = game.locator('.cg-refgrid [aria-pressed=true] b')
  await expect(selected).toHaveText(x.graph.cut.selected.map(id => titleFor(id.split(':')[0])))
  await game.getByRole('button', {name: /^E6/}).click()
  await expect(status).toContainText('还缺 S7')
  await game.getByRole('button', {name: '清空选择'}).click()
  await expect(selected).toHaveCount(0)
  await page.getByRole('button', {name: '模拟移除 E2'}).click()
  await expect(page.locator('.cg-sim')).toContainText('所有声明仍有支持')
  await expect(page.locator('.cg-sim')).toContainText('最少用 4 段')
  await page.getByRole('button', {name: '模拟移除 E6'}).click()
  await expect(page.locator('.cg-sim')).toContainText('S7 失去支撑')
  await page.setViewportSize({width: 320, height: 720})
  await game.locator('summary').click()
  await fits(page, 320)
  await game.getByRole('button', {name: /^E1/}).click()
  await expect(status).toContainText('覆盖 4/7')
  await page.reload()
  await expect(status).toContainText('已选 0 段')
})

test('从新版读数追到 Researcher 原句与 Writer 缺项，定位证据可分享并返回', async ({page}) => {
  const {data} = study()
  const record = data.cases.find(r => r.id === 'V01')!
  const proof = 'card29:p1:c1'
  const card = data.cards.card29
  const start = labLink(record.id, 'audit', 's1', proof)
  await page.goto(labLink(record.id))
  const path = page.getByRole('region', {name: '模型输入与交付'})
  await page.getByRole('button', {name: '定位证据 C29 '}).click()
  await expect(page).toHaveURL(new RegExp('claim=s1&proof=card29$'))
  await page.reload()
  await expect(path.getByRole('status')).toContainText('Writer 未收到原句 · 终稿引用')
  await expect(page.locator('.cg-quote[data-focus=true]')).toContainText(card.paragraphs[0])
  await path.getByRole('link', {name: '收到原句 · D 组第 4 次调用'}).click()
  const input = page.getByRole('region', {name: '本次请求的原始输入'})
  await expect(input.locator('mark')).toHaveText(proof)
  await expect(input).toContainText(card.paragraphs[0])
  await page.getByRole('link', {name: '回到 S1 · C29'}).click()
  expect(new URL(page.url()).hash).toBe(start)
  await path.getByRole('link', {name: '本组全部写作请求 · D 组第 9 次调用'}).click()
  await expect(input).toContainText(data.cards.card44.paragraphs[0])
  await expect(input.locator('mark')).toHaveCount(0)
  await page.goBack()
  await page.getByRole('button', {name: '定位证据 C44 '}).click()
  await expect(path.getByRole('status')).toContainText('Writer 收到原句 · 终稿未引用')
  for (const arm of arms) {
    await path.getByRole('button', {name: arm + ' · ' + armNames[arm]}).click()
    await expect(path.getByRole('status')).toContainText(arm + ' 组')
    if (arm === 'A') {
      await expect(path.getByRole('link', {name: '单轮闭卷 · A 组第 1 次调用'})).toBeVisible()
    } else {
      const times = record.visibility[arm].refs['card44:p1:c1'].chosen!
      await expect(path.getByRole('link', {name: /选中片段/})).toHaveCount(times.length)
    }
  }
  await page.setViewportSize({width: 320, height: 760})
  await fits(page, 320)
  await page.goto(labLink(record.id, 'calls') + '&claim=s1&proof=bad-link')
  await expect(input).toBeVisible()
  await expect(page.locator('.cg-return')).toHaveCount(0)
})

test('对模型接收和交付分别给出按题抽样区间，所有组都可在手机查看', async ({page}) => {
  const {data} = study()
  await page.setViewportSize({width: 320, height: 812})
  await page.goto(labLink('V01', 'pairs') + '&metric=catch')
  await page.locator('.cg-rates summary').click()
  const table = page.getByRole('table', {name: '各组收到和交付的预标反证'})
  const rows = table.locator('tbody tr')
  const stages = Object.keys(data.visibility_rates.D) as (keyof typeof data.visibility_rates.D)[]
  await expect(rows).toHaveCount(stages.length)
  for (const [i, stage] of stages.entries()) {
    await expect(rows.nth(i).locator('td b')).toHaveText(arms.map(a => {
      const cell = data.visibility_rates[a][stage]
      return cell.total + '/' + cell.count
    }))
    await expect(rows.nth(i).locator('td small')).toHaveCount(4)
  }
  await expect(rows.last().locator('td').last().locator('small')).toContainText('68.42%')
  await fits(page, 320)
})

test('来源指纹区分封存的材料和过后核对的 PDF，断网不主动加载外链', async ({page}) => {
  const {data} = study()
  await page.setViewportSize({width: 375, height: 820})
  await page.goto(labLink('V19'))
  await page.locator('.cg-library > summary').click()
  for (const id of ['card17', 'card38', 'card29']) {
    const doc = data.cards[id]
    await page.getByLabel('查找盲测资料').fill(id)
    const card = page.locator('.cg-doclist > details')
    await card.locator('summary').click()
    await expect(card.getByRole('link', {name: '打开一手来源'})).toHaveAttribute('href', doc.url)
    if (doc.supplement) {
      await expect(card).toContainText('未保存网页字节指纹')
      await expect(card).toContainText(doc.supplement.sha256)
      await expect(card.getByRole('link', {name: '打开同一机构的年报'})).toHaveAttribute('href', doc.supplement.url)
    } else {
      await expect(card).toContainText(doc.citation.source_sha256)
      await expect(card).not.toContainText('事后复核')
    }
    await fits(page, 375)
  }
})

test('同署名、同网站和联合撤证能揭示单源风险，原始终稿及证书始终不变', async ({page}) => {
  await page.goto(labLink('demo'))
  const modes = page.getByRole('group', {name: '撤下范围'})
  const pool = page.getByRole('group', {name: '模拟删除证据'})
  const removed = pool.locator('[aria-pressed=true]')
  const result = page.locator('.cg-sim')
  await expect(modes.getByText('同一网站')).toHaveCount(0)
  await pool.getByRole('button', {name: '模拟移除 E2'}).click()
  await expect(result).toContainText('可改用 E7')
  await modes.getByRole('button', {name: '同署名'}).click()
  await expect(removed).toHaveCount(2)
  await expect(result).toContainText('工作日统计')
  await expect(result).toContainText('S4 失去支撑')
  await modes.getByRole('button', {name: '多段自选'}).click()
  await pool.getByRole('button', {name: '模拟移除 E4'}).click()
  await expect(result).toContainText('S1、S4 失去支撑')
  await expect(result).toContainText('最少用 3 段')
  await pool.getByRole('button', {name: '模拟移除 E7'}).click()
  await expect(result).toContainText('S1 失去支撑')
  await expect(result).toContainText('可改用 E7')
  await expect(page.locator('.cg-score').first()).toContainText('5 段最小覆盖')
  await pool.getByRole('button', {name: '恢复'}).click()
  await expect(removed).toHaveCount(0)

  await page.setViewportSize({width: 320, height: 812})
  await page.goto(labLink('V08'))
  await modes.getByRole('button', {name: '同一网站'}).click()
  await pool.getByRole('button', {name: '模拟移除 C77'}).click()
  await expect(result).toContainText('ec.europa.eu')
  await expect(result).toContainText('S1、S2、S3 失去支撑')
  await expect(result).toContainText('最少用 0 段')
  await expect(page.locator('.cg-d-status')).toContainText('通过')
  await expect(page.locator('.cg-claim')).toHaveCount(3)
  await expect(removed).toHaveCount(3)
  await fits(page, 320)
  await modes.getByRole('button', {name: '单段'}).click()
  await expect(removed).toHaveCount(1)
  await expect(result).toContainText('S2 失去支撑')
  await page.getByLabel('下一题').click()
  await expect(removed).toHaveCount(0)
})
