import { invoke, isTauri } from '@tauri-apps/api/core'

export const native = isTauri()
export const labels = { electricity: '宿舍电量', tap_water: '自来水', liwang: '力王热水' }
export type Item = keyof typeof labels
export const items = Object.keys(labels) as Item[]
export type Values = Record<Item, string | null>
export interface Snapshot {
  connected: boolean
  draft: boolean
  updated: string | null
  status: string
  items: Item[]
  rooms: Partial<Record<Item, string>>
  balances: Partial<Values>
  thresholds: Values
  email: string
  mailError: boolean
  network: { enabled: boolean; configured: boolean; interval: number; status: string }
}
export interface Card {
  label: string
  balance: string
  unsettled: string
  electronic: string
  status: string
  expiry: string
}
export type Point = [number, number | null]
export interface Trend {
  points: Point[]
  forecast: Point[]
  rate: number | null
  tomorrow: number | null
  threeDay: number | null
  crossing: string | null
  reason: string
  basis: string | null
}
export interface Entry {
  time: string
  source: string
  rows: { item: Item; room: string; status: string; amount?: string; change?: string; unit?: string }[]
}
export interface Page {
  total: number
  records: Entry[]
}
export const unit = (key: Item) => (key === 'electricity' ? '度' : '元')
export const dateText = (t: number | string) => new Date(+new Date(t) + 28800000).toISOString()
export const stamp = (t: number | string) => dateText(t).slice(5, 16).replace('T', ' ').replace('-', '/')
export const day = (offset = 0) => dateText(Date.now() - offset * 86400000).slice(0, 10)
export const clock = (t: number | string) => dateText(t).slice(11, 16)
export function display(value: string | number | null | undefined, decimals = 2) {
  if (value == null || value === '' || !Number.isFinite(Number(value))) return '—'
  return Number(value).toFixed(decimals)
}
export function low(s: Snapshot, item: Item) {
  const threshold = s.thresholds[item],
    balance = s.balances[item]
  return s.status === 'ok' && threshold != null && balance != null && +balance < +threshold
}
export function outlook(data: Trend | null, limit: string | null) {
  if (!data) return ''
  if (data.reason) return data.reason
  if (limit == null) return '未设置电量提醒'
  if (!data.forecast.length) return '历史记录不足，暂时无法预测'
  if (data.crossing && +new Date(data.crossing) <= data.forecast[0][0])
    return '已到 ' + limit + ' 度提醒线'
  if (data.crossing) {
    const [, m, d] = dateText(data.crossing).slice(0, 10).split('-')
    return '预计 ' + Number(m) + ' 月 ' + Number(d) + ' 日降至 ' + limit + ' 度'
  }
  return '未来 3 天预计高于 ' + limit + ' 度提醒线'
}

export function campus<T>(op: string, args: object = {}): Promise<T> {
  if (!native) return Promise.reject('请在桌面客户端中连接学校账号。')
  return invoke<T>('campus', { op, args })
}
export function startup(enabled?: boolean) {
  return invoke<boolean>('startup', { enabled: enabled ?? null })
}

export const blank: Snapshot = {
  connected: false,
  draft: false,
  updated: null,
  status: 'empty',
  items: [],
  rooms: {},
  balances: {},
  thresholds: { electricity: '20', tap_water: '1', liwang: null },
  email: '',
  mailError: false,
  network: { enabled: false, configured: false, interval: 30, status: '尚未检测' },
}

// Completely offline preview. Sample records never pass through the service.
export function example(t: number): Snapshot {
  return {
    ...blank,
    status: 'ok',
    updated: new Date(t).toISOString(),
    items: [...items],
    rooms: {
      electricity: '广州校区 · 12 栋 306',
      tap_water: '广州校区 · 12 栋 306',
      liwang: '手机尾号 0000',
    },
    balances: { electricity: '38.62', tap_water: '12.40', liwang: '21.50' },
    thresholds: { electricity: '20', tap_water: '5', liwang: '5' },
  }
}
export function sampleTrend(now: number, days: number, limit: string | null): Trend {
  const points: Point[] = []
  const hour = 3600000
  let amount = 38.62
  for (let i = 0; i <= days * 24; i++) {
    points.push([now - i * hour, +amount.toFixed(2)])
    const h = (new Date(now - i * hour).getUTCHours() + 8) % 24
    const rate = h < 7 ? 0.095 : h < 12 ? 0.34 : h < 17 ? 0.18 : 0.69
    amount += rate * (1 + 0.35 * Math.sin(i * 0.55) + 0.1 * Math.cos(i * 0.38))
    if (amount > 112) {
      points.push([now - i * hour - 10, null])
      amount -= 84
    }
  }
  const rate = (Number(points[72][1]) - 38.62) / 3
  const last = Number(points[24][1]) - 38.62
  const forecast: Point[] = [0, 1, 2, 3].map((d) => [now + d * 24 * hour, 38.62 - d * last])
  const diff = limit == null ? Infinity : Math.max(0, 38.62 - Number(limit)) / last
  return {
    points: points.reverse(),
    forecast,
    rate,
    tomorrow: 38.62 - last,
    threeDay: 38.62 - last * 3,
    crossing: diff <= 3 ? new Date(now + diff * 24 * hour).toISOString() : null,
    reason: '',
    basis: 'mean_1d',
  }
}
export function sampleHistory(
  now: number,
  start: string,
  end: string,
  item: Item | '',
  page: number,
): Page {
  const data = example(now)
  const points = sampleTrend(now, 90, null)
    .points.filter((x) => x[1] != null)
    .reverse()
  const rows = points
    .map(([t, v], i) => ({
      time: new Date(t).toISOString(),
      source: 'automatic',
      rows: (item ? [item] : items).map((key) => ({
        item: key,
        room: data.rooms[key]!,
        unit: unit(key),
        status: 'ok',
        amount: display(key === 'electricity' ? v : Number(data.balances[key]) + (i % 180) * 0.08),
        change: key === 'electricity' ? display(Number(v) - Number(points[i + 1]?.[1] ?? v)) : '-0.08',
      })),
    }))
    .filter((r) => dateText(r.time).slice(0, 10) >= start && dateText(r.time).slice(0, 10) <= end)
  return { records: rows.slice(page * 12, (page + 1) * 12), total: rows.length }
}
