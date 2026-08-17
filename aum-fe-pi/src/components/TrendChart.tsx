import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useT } from '../i18n'
import { EmptyState } from './EmptyState'
import { fmtNum } from '../utils/format'
import styles from './TrendChart.module.css'

export interface TrendSeries {
  key: string
  name: string
  stroke: string
  data: { t: number; v: number }[]
}

interface Props {
  title: string
  unit: string
  series: TrendSeries[]
  rangeDays: number
  yDomain?: [number, number]
  threshold?: number
  emptyTitle: string
  emptyHint: string
}

function fmtTick(t: number, rangeDays: number): string {
  const d = new Date(t)
  const hh = d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
  if (rangeDays <= 1) return hh
  if (rangeDays <= 7) return `${d.getMonth() + 1}/${d.getDate()} ${hh}`
  return `${d.getMonth() + 1}/${d.getDate()}`
}

function ChartTooltip({
  active,
  payload,
  label,
  unit,
}: {
  active?: boolean
  payload?: { name?: string; value?: number; color?: string; payload?: { t?: number } }[]
  label?: number
  unit: string
}) {
  if (!active || !payload || payload.length === 0) return null
  return (
    <div className={styles.tooltip}>
      <div className={styles.tipTime}>{label ? fmtTick(label, 30) : ''}</div>
      {payload.map((p, i) => (
        <div key={i} className={styles.tipRow}>
          <span className={styles.tipDot} style={{ background: p.color }} />
          <span className={styles.tipName}>{p.name}</span>
          <span className={styles.tipValue}>
            {fmtNum(p.value)} {unit}
          </span>
        </div>
      ))}
    </div>
  )
}

export function TrendChart({
  title,
  unit,
  series,
  rangeDays,
  yDomain,
  threshold,
  emptyTitle,
  emptyHint,
}: Props) {
  const t = useT()
  const totalPoints = series.reduce((acc, s) => acc + s.data.length, 0)
  // A line needs at least two samples; otherwise the chart would be blank noise.
  const hasDrawableLine = series.some((s) => s.data.length >= 2)
  if (!hasDrawableLine) {
    return (
      <div className={styles.card}>
        <div className={styles.head}>
          <span className={styles.title}>{title}</span>
        </div>
        <EmptyState compact title={emptyTitle} hint={emptyHint} />
      </div>
    )
  }

  // Merge series into one row-per-timestamp dataset (standard recharts shape).
  // dataKeys are synthetic (s0, s1, …) — series identity stays in `key`/`name`.
  const timeSet = new Set<number>()
  for (const s of series) for (const p of s.data) timeSet.add(p.t)
  const times = [...timeSet].sort((a, b) => a - b)
  const merged = times.map((tstamp) => {
    const row: Record<string, number | string> = { t: tstamp }
    series.forEach((s, i) => {
      const p = s.data.find((pt) => pt.t === tstamp)
      if (p) row[`s${i}`] = p.v
    })
    return row
  })

  return (
    <div className={styles.card}>
      <div className={styles.head}>
        <span className={styles.title}>{title}</span>
        <span className={styles.samples}>
          {t('stats.samples', { n: totalPoints })}
          {threshold !== undefined && (
            <span className={styles.thresholdChip}>
              {t('stats.thresholdLine', { v: fmtNum(threshold) })}
            </span>
          )}
        </span>
      </div>
      <div className={styles.chart}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={merged} margin={{ top: 6, right: 8, bottom: 0, left: -8 }}>
            <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={['dataMin', 'dataMax']}
              tickFormatter={(v: number) => fmtTick(v, rangeDays)}
              tick={{ fontSize: 11, fill: 'var(--chart-tick)' }}
              axisLine={{ stroke: 'var(--border)' }}
              tickLine={false}
              minTickGap={40}
            />
            <YAxis
              domain={yDomain ?? ['auto', 'auto']}
              tick={{ fontSize: 11, fill: 'var(--chart-tick)' }}
              axisLine={false}
              tickLine={false}
              width={48}
              unit={unit === '%' ? '%' : ''}
            />
            {threshold !== undefined && (
              <ReferenceArea y1={0} y2={threshold} fill="var(--warning-weak)" fillOpacity={0.55} />
            )}
            <Tooltip content={<ChartTooltip unit={unit} />} />
            {series.length > 1 && (
              <Legend
                wrapperStyle={{ fontSize: 11.5, color: 'var(--text-secondary)' }}
                iconType="plainline"
              />
            )}
            {series.map((s, i) => (
              <Line
                key={s.key}
                name={s.name}
                type="monotone"
                dataKey={`s${i}`}
                stroke={s.stroke}
                strokeWidth={1.8}
                dot={false}
                connectNulls={false}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className={styles.foot}>{t('stats.trendSourceNote')}</div>
    </div>
  )
}