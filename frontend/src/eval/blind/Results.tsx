import { ArrowUpRight, Check, ChartNoAxesCombined, ShieldAlert, X } from 'lucide-react'
import { num } from '../experiments'
import { Raw } from '../LabParts'
import FactLedger from './FactLedger'
import {
  arms, armNames, families, labLink, pairLink, ratio, type BlindData, type Family, type Interval, type Measurement,
} from './model'

const metrics = {
  accuracy: ['任务准确率', '行为正确，主结论命中全部事实，并通过风险检查。闭卷给对答案也能得分。'],
  catch: ['反证捕获率', '分母是预先指定的反证事实。仅检索到还不够，主结论必须写出并正确引用。'],
  seen_before_hunt: ['反证初始命中率', '反证检索前已在研究工具回包中找到的预标反证比例。'],
  seen: ['反证最终命中率', '工具实际返回且段落内容匹配的预标反证比例。'],
  new_catch: ['新增查询捕获率', '初始观察未见，新增检索后写出并正确引用的反证，占全部预标反证的比例。'],
  claim_precision: ['声明有据率', '全文实际断言中，角标能回查且逐句有据的比例。纯拒答和失败没有可计断言。'],
  hallucination: ['幻觉风险率', '误答缺证题、误用预标诱导项或新增无支撑数字。规则会漏掉自由表述中的语义错误。'],
  false_positive: ['拒答假阳性率', '应当拒答的题目中，仍作肯定回答或给出新增数字的比例。小分母使区间很不稳定。'],
  failure: ['流程失败率', '任一角色连续校验失败等导致的整题失败。失败不算正确拒答。'],
  coverage: ['回答覆盖率', '流程成功且给出回答、部分回答或冲突报告的题目比例。'],
  tokens: ['平均 Token', '按题汇总服务端输入和输出 Token，包含失败与重试。'],
  latency_ms: ['平均墙钟耗时', '每题实际秒数，包括工具和调度，不含排队拿锁、模型启动和事后评分。'],
} as const
type Metric = keyof typeof metrics
const rate = (key: Metric) => !['latency_ms', 'tokens'].includes(key)
function format(v: number | null, key: Metric, delta = false) {
  if (v === null) return '—'
  const sign = delta && v > 0 ? '+' : ''
  const amount = key === 'tokens' ? v.toLocaleString('zh-CN', {maximumFractionDigits: 3}) :
    key === 'latency_ms' ? num(v / 1000) + ' s' :
    num(v * 100) + (delta ? ' pp' : '%')
  return sign + amount
}
function range(item: Interval, key: Metric, delta = false) {
  return item.low === null || item.high === null ? '区间未定义' :
    format(item.low, key, delta) + ' 至 ' + format(item.high, key, delta)
}
const probability = (v: number | undefined) => v == null ? '—' : v < .0001 ? '<0.0001' : numP(v)
const numP = (v: number) => Number(v.toFixed(4)).toString()

function Bar({value: v, max, code, title, metric}: {
  value: Measurement; max: number; code: string; title: string; metric: Metric
}) {
  const pct = (x: number) => (x / max * 100) + '%'
  return <div className="cg-whisker" data-arm={code}>
    <div><b>{code}</b> {title}</div>
    <div className="cg-rule" aria-hidden="true">
      {v.low !== null && v.high !== null && v.estimate !== null && <>
        <div style={{left: pct(v.low), width: pct(v.high - v.low)}}/>
        <i style={{left: pct(v.estimate)}}/>
      </>}
    </div>
    <strong>{format(v.estimate, metric)}</strong>
    <small>{rate(metric) && v.count ? v.total + '/' + v.count + ' · ' : ''}{range(v, metric)}
      {v.valid_draws < 5000 && ' · 有效 ' + num(v.valid_draws)}</small>
    {v.wilson && <small className="cg-wilson">Wilson 参考　{format(v.wilson[0], metric)} 至 {format(v.wilson[1], metric)}</small>}
  </div>
}

function Changes({data}: {data: BlindData}) {
  const d = data.summary.arms.D
  const claimed = d.metrics.catch
  const seen = d.metrics.seen_before_hunt
  const added = d.metrics.new_catch
  return <div className="cg-changeset" role="group" aria-label="追溯主要比较中通过状态改变的题">
    {([['C', 'B'], ['D', 'C']] as const).map(([after, before]) => {
      const key = after + '-' + before
      const {holm_p: p} = data.summary.contrasts[key].paired
      const changed = data.cases.filter(r => r.arms[after].score.passed !== r.arms[before].score.passed)
      return <div key={key}>
        <b>{after} − {before}</b>
        <span>{p !== undefined && p < .05 ? '达到显著' : '未达显著'}</span>
        {changed.map(r => {
          const won = r.arms[after].score.passed
          return <a key={r.id} href={labLink(r.id)} className={won ? 'cg-ok' : 'cg-miss'}
            title={r.question} aria-label={key + (won ? ' 新通过 ' : ' 退步 ') + r.id}>
            {won ? '+' : '−'}{r.id}
          </a>
        })}
      </div>
    })}
    <p>点题号查得失。D 在反查前已见 {ratio(seen.total, seen.count)} 条预标反证，
      最终引用 {ratio(claimed.total, claimed.count)} 条。
      追加 {d.totals.hunter_queries} 次检索，首次发现并交付 {ratio(added.total, added.count)} 条。</p>
  </div>
}

function Estimates({data, metric, setMetric}: {
  data: BlindData; metric: Metric; setMetric: (m: Metric) => void
}) {
  const {summary: s} = data
  const diag = !!s.shadow.metrics[metric]
  const scale = rate(metric) ? 1 : Math.max(1, ...arms.map(k => s.arms[k].metrics[metric].high ?? 0))
  const pairs = ['C-B', 'D-C', 'B-A', 'C-A', 'D-A', 'D-B', 'D-S', 'D-R']
  const primary = ['C-B', 'D-C']
  return <section className="panel cg-estimates">
    <div className="cg-h">
      <h2><ChartNoAxesCombined size={18}/>配对盲测 · 95% 置信区间</h2>
      <select aria-label="对比指标" value={metric} onChange={e => setMetric(e.target.value as Metric)}>
        {Object.entries(metrics).map(([k, [title]]) => <option key={k} value={k}>{title}</option>)}
      </select>
    </div>
    <p>{metrics[metric][1]}</p>
    <div className="cg-plots">
      <div className="cg-bars" role="group" aria-label="各组估计与区间">
        {arms.map(a => <Bar key={a} metric={metric} max={scale} code={a} title={armNames[a]} value={s.arms[a].metrics[metric]}/>)}
        {diag && <div className="cg-shadows">
          <h3>同稿复核 · 没有新增推理</h3>
          <Bar metric={metric} max={scale} code="S" title="仅原观察" value={s.shadow.metrics[metric]}/>
          <Bar metric={metric} max={scale} code="R" title="重搜题面" value={s.repeat.metrics[metric]}/>
        </div>}
        <p>圆点为观测值。横线为同一组抽样下的百分位区间。分母为零时显示“—”。</p>
      </div>
      <div className="cg-pair-table">
        <table className="xp-table" aria-label="配对差值与区间">
          <thead><tr><th>相减</th><th>差值</th><th>95% 区间</th>
            {metric === 'accuracy' && <><th>胜 / 负</th><th>Holm p</th></>}</tr></thead>
          <tbody>{pairs.map(name => {
            const pair = s.contrasts[name]
            const diff = pair.metrics[metric]
            if (!diff) return null
            return <tr key={name} className={primary.includes(name) ? 'cg-main-pair' : ''}>
              <th>{name.replace('-', ' − ')}</th>
              <td>{format(diff.estimate, metric, true)}</td>
              <td>{range(diff, metric, true)}</td>
              {metric === 'accuracy' && <>
                <td>{pair.paired.wins} / {pair.paired.losses}</td>
                <td>{probability(pair.paired.holm_p)}</td>
              </>}
            </tr>
          })}</tbody>
        </table>
        <p>蓝色两行为预注册的主要比较。pp 表示百分点。四个实测组的六项准确率比较做双侧精确 McNemar 检验，Holm 调整后 p &lt; 0.05 才称显著。</p>
        {metric === 'accuracy' && <Changes data={data}/>}
      </div>
    </div>
    <details className="cg-consumption">
      <summary>逐组核对累计请求、检索、拦截与 Token</summary>
      <div>
        {arms.map(a => {
          const t = s.arms[a].totals
          return <section key={a}>
            <h3>{a} · {armNames[a]}</h3>
            <dl>
              <dt>实际请求</dt><dd>{num(t.requests)}</dd>
              <dt>输入 Token</dt><dd>{num(t.prompt_tokens)}</dd>
              <dt>输出 Token</dt><dd>{num(t.completion_tokens)}</dd>
              <dt>共计 Token</dt><dd>{num(t.tokens)}</dd>
              <dt>拦截 / 重试</dt><dd>{num(t.blocks)} / {num(t.retries)}</dd>
              <dt>检索 / 其中反证</dt><dd>{num(t.searches)} / {num(t.hunter_queries)}</dd>
              <dt>每题中位耗时</dt><dd>{num(t.median_ms / 1000)} s</dd>
            </dl>
          </section>
        })}
      </div>
    </details>
    <div className="cg-method">
      <p>四类各六题，每类内按题有放回抽样，所有组共用相同题号。重复 {num(s.bootstrap.draws)} 次，种子 {s.bootstrap.seed}。区间只反映当前小样本的波动。
        全中、全错或配对结果相同时自举区间可能退化。二元比例另给 Wilson 区间。下方完整统计含每个差值的有效抽样次数。</p>
      <Raw label="展开完整统计、冻结提交和设备信息" value={{
        lineage: data.lineage, model: data.model, server: data.server, summary: s,
      }}/>
    </div>
  </section>
}

const positions = {
  observations: '研究员收到的原句', chosen: '研究员保留的片段',
  history: 'Critic 的检索历史', claims: 'Critic 的候选声明',
  evidence: 'Writer 收到的原句', order: 'Writer 的有效排序',
  prose: '通过校验的模型文句', cited: '最终交付并正确引用',
} as const

function PassageRates({data}: {data: BlindData}) {
  const rates = data.visibility_rates
  return <details className="panel cg-ledger cg-rates">
    <summary>模型收到过这段吗？<span>预标反证 · 事后核对 · 按题自举的 95% 区间</span></summary>
    <p className="cg-hint">每行统计材料出现的位置。完整原句和片段编号须同时进入相应输入。
      模型文句按校验后保留的摘要和结论中的引用计，宿主还可用工具观察补回遗漏。
      最后一行是冻结的反证捕获率。各行独立核对，不要求逐步递减。A 闭卷没有材料。</p>
    <table aria-label="各组收到和交付的预标反证">
      <thead><tr><th>反证在哪里</th>{arms.map(arm => <th key={arm}>{arm}</th>)}</tr></thead>
      <tbody>{(Object.keys(positions) as (keyof typeof positions)[]).map(k =>
        <tr key={k}>
          <th scope="row">{positions[k]}</th>
          {arms.map(a => {
            const r = rates[a][k]
            return <td key={a}>
              <b>{r.total}/{r.count}</b>
              <span>{format(r.estimate, 'catch')}</span>
              <small>{range(r, 'catch')}</small>
            </td>
          })}
        </tr>)}
      </tbody>
    </table>
    <p className="cg-hint">
      事后读取原始日志，不判断某次模型选择的动机。点上方事实清单里的题号，再到图下选择调用编号，可查收到的具体原句。
    </p>
  </details>
}

export default function Results({data, id, params}: {data: BlindData; id: string; params: URLSearchParams}) {
  const metric = (Object.keys(metrics) as Metric[]).find(k => k === params.get('metric')) ?? 'accuracy'
  const filter = [...Object.keys(families), 'miss', 'change'].find(k => k === params.get('filter')) ?? ''
  const showFacts = ['catch', 'seen_before_hunt', 'seen', 'new_catch'].includes(metric)
  const setFilter = (value: string) => { location.hash = pairLink(id, metric, value) }
  const rows = data.cases.filter(r => !filter || (filter === 'miss' ? !r.arms.D.score.passed :
    filter === 'change' ? r.arms.D.score.passed !== r.arms.C.score.passed : filter === r.family))
  return <>
    <Estimates data={data} metric={metric} setMetric={value => { location.hash = pairLink(id, value, filter) }}/>
    <FactLedger key={String(showFacts)} data={data} expanded={showFacts}/>
    <PassageRates data={data}/>
    <section className="panel cg-matrix">
      <div className="cg-h"><h2>逐题配对 · {rows.length} / {data.cases.length}</h2>
        <select aria-label="筛选盲测题" value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="">全部题目</option>
          {(Object.keys(families) as Family[]).map(k => <option key={k} value={k}>{families[k]}</option>)}
          <option value="miss">D 未通过</option><option value="change">C 与 D 不同</option>
        </select>
      </div>
      <div className="cg-family-grid" role="group" aria-label="按问题类型查看准确率与 95% 区间">
        {(Object.keys(families) as Family[]).map(key => {
          const cells = data.summary.families[key]
          return <button key={key} onClick={() => setFilter(filter === key ? '' : key)}
            aria-pressed={filter === key} aria-label={'查看' + families[key] + '的六道题'}>
            <strong>{families[key]}</strong>
            {arms.map(a => <span key={a}>
              <b>{a}</b><b>{cells[a].total} / {cells[a].count}</b>
              <small>{range(cells[a], 'accuracy')}</small>
            </span>)}
          </button>
        })}
      </div>
      <p>四个题型分别列出各组正确数及准确率的 95% 自举区间。点题型筛选，再点一次恢复。每类只有六题。</p>
      <p>选择题面查阅证据图。✓ 通过，× 未通过，盾牌表示流程失败。S 和 R 都复用 D 的写作初稿。</p>
      <table aria-label="24 题盲测逐题结果">
        <thead><tr><th>问题</th>{[...arms, 'S', 'R'].map(a => <th key={a}>{a}</th>)}</tr></thead>
        <tbody>{rows.map(row => <tr key={row.id}>
          <th><a href={labLink(row.id)}>
            <span>{row.id} · {families[row.family]}</span>
            <b>{row.question}</b><ArrowUpRight size={13}/>
          </a></th>
          {[...arms.map(a => row.arms[a]), row.shadow, row.repeat].map((trial, i) => {
            const Icon = trial.failed ? ShieldAlert : trial.score.passed ? Check : X
            const label = trial.failed ? '流程失败' : trial.score.passed ? '通过' : '未通过'
            return <td key={i} title={trial.score.reason || label}>
              <Icon size={15} aria-label={label} className={trial.failed ? 'cg-block' : trial.score.passed ? 'cg-ok' : 'cg-miss'}/>
            </td>
          })}
        </tr>)}</tbody>
      </table>
      {!rows.length && <p role="status">没有符合条件的题目。</p>}
    </section>
  </>
}
