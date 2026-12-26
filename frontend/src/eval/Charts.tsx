import { useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, LabelList, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import type { Architecture } from '../types'
import { count, percent, radar, ratios, series, strategies, type Measure } from './metrics'

interface ChartProps { architectures: Architecture[] }
const measures = [
  ['completion', '完成率'], ['latency_ms', '平均耗时'], ['tokens', 'Token'],
] as const
const tick = { fontSize: 12, fill: '#aabbd1' }
const tip = {
  contentStyle: {
    border: '1px solid #344458', borderRadius: 10, padding: '10px 14px',
    backgroundColor: 'rgba(14, 22, 34, .98)', boxShadow: '0 8px 24px #03081275',
    fontSize: 12, lineHeight: 1.6,
  },
  labelStyle: { fontWeight: 600, marginBottom: 3 },
  isAnimationActive: false,
}

function ScoreTable({ architectures }: ChartProps) {
  return <div className="ev-scores" aria-label="七项指标对照表">
    <table aria-label="三组架构的七项指标">
      <thead><tr>
        <th>实验架构</th>
        {ratios.map(r => <th key={r.key}>{r.title}</th>)}
        <th>平均耗时</th><th>平均 Token</th>
      </tr></thead>
      <tbody>{architectures.map(({ id, summary: s, name }) =>
        <tr key={id}>
          <th scope="row" title={name}><i style={{ background: strategies[id].color }} />{strategies[id].label}</th>
          {ratios.map(r => {
            const value = s[r.key]
            return <td key={r.key}>{value == null
              ? <span className="ev-na" aria-label="没有可评样本">—</span>
              : <>{percent(value)}<small>{s[r.numerator]}/{s[r.denominator]}</small></>
            }</td>
          })}
          <td>{s.latency_ms.toFixed(2)} <span className="ev-unit">ms</span></td>
          <td>{count(s.tokens)}</td>
        </tr>,
      )}</tbody>
    </table>
  </div>
}

export default function Charts({ architectures }: ChartProps) {
  const [measure, setMeasure] = useState<Measure>('completion')
  const [highlight, setHighlight] = useState<Architecture['id'] | null>(null)
  const isRate = measure === 'completion'
  const format = (value: number) => {
    if (isRate) return percent(value)
    if (measure === 'tokens') return count(value)
    return value.toFixed(2) + ' ms'
  }
  const opacity = (id: Architecture['id']) => highlight === null || highlight === id ? 1 : .17

  return <section className="panel ev-overview" aria-label="架构对照">
    <header className="ev-overview-head">
      <h2>架构对照</h2>
      <div className="ev-legend" aria-label="突出显示选定架构">
        {architectures.map(({id, name}) => <button
          key={id} title={name + ' · 点击突出显示'} aria-pressed={highlight === id}
          onClick={() => setHighlight(highlight === id ? null : id)}
          style={{ opacity: Math.max(.52, opacity(id)) }}
        >
          <i style={{ background: strategies[id].color }} />{strategies[id].name}
        </button>)}
      </div>
    </header>
    <div className="ev-charts">
      <section className="ev-plot">
        <div className="ev-plot-head"><h3>能力雷达</h3><span>越靠外得分越高</span></div>
        <div className="ev-graph" aria-label="六项可比指标的雷达图">
          <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 400, height: 255 }}>
            <RadarChart data={radar(architectures)} outerRadius="72%" margin={{left: 23, right: 23}}>
              <PolarGrid stroke="#354459" />
              <PolarAngleAxis dataKey="name" tick={tick} tickLine={false} />
              <PolarRadiusAxis domain={[0, 1]} ticks={[0, .2, .4, .6, .8, 1]} tick={false} axisLine={false} />
              <Tooltip {...tip} formatter={v => percent(Number(v))} />
              {architectures.slice().reverse().map(({id}) => <Radar
                key={id} dataKey={id} name={strategies[id].name} stroke={strategies[id].color}
                strokeWidth={2} fill={strategies[id].color} fillOpacity={.12}
                opacity={opacity(id)} dot={{ r: 2.7, strokeWidth: 0 }} isAnimationActive={false}
              />)}
            </RadarChart>
          </ResponsiveContainer>
        </div>
      </section>
      <section className="ev-plot">
        <div className="ev-plot-head"><h3>分层对比</h3>
          <div className="ev-segment">
            {measures.map(([key, name]) => <button key={key} aria-pressed={measure === key}
              onClick={() => setMeasure(key)}>{name}</button>)}
          </div>
        </div>
        <div className="ev-graph" aria-label="三种架构在不同难度下的表现">
          <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 460, height: 255 }}>
            <BarChart data={series(architectures, measure)} margin={{ top: 23, right: 4, left: 0, bottom: 5 }}
              barGap="6%" barCategoryGap="22%">
              <CartesianGrid stroke="#2b394c" vertical={false} strokeDasharray="3 5" />
              <XAxis dataKey="name" axisLine={false} tick={tick} tickLine={false} tickMargin={11} />
              <YAxis width={measure === 'tokens' ? 58 : 48} tick={tick} tickLine={false} axisLine={false}
                domain={isRate ? [0, 1] : [0, 'auto']} tickCount={5}
                tickFormatter={v => isRate ? percent(v) : count(v) + (measure === 'latency_ms' ? 'ms' : '')} />
              <Tooltip {...tip} formatter={v => format(Number(v))} cursor={{fill: '#c0d8ff0a'}} />
              {architectures.map(({id}) => <Bar
                key={id} dataKey={id} name={strategies[id].name} fill={strategies[id].color}
                opacity={opacity(id)} radius={[4, 4, 0, 0]} maxBarSize={29} isAnimationActive={false}
              >
                {isRate && <LabelList className="ev-bar-label" position="top" dataKey={id}
                  fill={strategies[id].color} fontSize={11} formatter={v => percent(Number(v))} />}
              </Bar>)}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
    <ScoreTable architectures={architectures} />
    <p className="ev-note">分数表示命中数与样本数，横线表示没有可评样本。耗时来自本机离线执行，Token 为估算值。</p>
  </section>
}
