// @vitest-environment jsdom
import { test, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { blank, example, low, sampleTrend, outlook, display } from '../src/data'
import App from '../src/App.vue'

const mock = vi.hoisted(() => ({ invoke: vi.fn(), listen: vi.fn() }))
vi.mock('@tauri-apps/api/core', () => ({ isTauri: () => true, invoke: mock.invoke }))
vi.mock('@tauri-apps/api/event', () => ({ listen: mock.listen }))
const now = Date.parse('2026-12-27T12:00:00Z')

beforeEach(() => {
  mock.invoke.mockReset()
  mock.listen.mockResolvedValue(() => {})
  window.matchMedia = vi.fn().mockReturnValue({
    matches: true,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
  })
})
test('never converts missing readings to zero or raises stale alarms', () => {
  const s = example(now)
  expect(display(null)).toBe('—')
  expect(low(s, 'electricity')).toBe(false)
  s.thresholds.electricity = '40'
  expect(low(s, 'electricity')).toBe(true)
  s.status = 'network'
  expect(low(s, 'electricity')).toBe(false)
})
test('distinguishes missing data, disabled reminders and predicted dates', () => {
  const t = sampleTrend(now, 7, '20')
  expect(outlook(t, '20')).toMatch(/预计.*降至 20 度/)
  expect(outlook(t, null)).toBe('未设置电量提醒')
  expect(outlook({ ...t, reason: '数据过期' }, '20')).toBe('数据过期')
})
test('starts offline, opens a school picker, and replaces every demo balance after verification', async () => {
  const profile = {
    ...example(now),
    connected: true,
    items: ['electricity', 'tap_water'],
    balances: { electricity: '17', tap_water: '9' },
  }
  const row = { selected: { campus: 'a', building: 'b', room: 'c' }, options: {}, source: '学校已绑定' }
  mock.invoke.mockImplementation(async (name, arg) => {
    if (name === 'startup') return false
    switch (arg.op) {
      case 'snapshot':
        return blank
      case 'rooms':
        return { electricity: row, tap_water: row }
      case 'confirm':
        return profile
      case 'trend':
        return { ...sampleTrend(now, 7, '20'), reason: '测试记录不足' }
      default:
        throw new Error(arg.op)
    }
  })
  const wrapper = mount(App, { attachTo: document.body, global: { stubs: { TrendChart: true } } })
  await flushPromises()
  expect(wrapper.text()).toContain('示例数据')
  await wrapper.get('.identity').trigger('click')
  await vi.waitFor(() => expect(document.querySelector('[role=dialog] .primary')).toBeTruthy())
  document.querySelector<HTMLButtonElement>('[role=dialog] .primary')!.click()
  await flushPromises()
  expect(document.body.textContent).toContain('确认宿舍信息')
  await vi.waitFor(() => expect(document.querySelector('[role=dialog] .primary')).toBeTruthy())
  document.querySelector<HTMLButtonElement>('[role=dialog] .primary')!.click()
  await flushPromises()
  expect(wrapper.text()).not.toContain('示例数据')
  expect(wrapper.text()).not.toContain('38.62')
  expect(wrapper.text()).toContain('17.00')
  expect(wrapper.text()).toContain('测试记录不足')
  expect(wrapper.text()).toContain('余额偏低')
  wrapper.unmount()
})

test('a configured switch changes the network setting once and keeps credentials out of the payload', async () => {
  const network = { configured: true, enabled: false, interval: 35, status: '已保存' }
  const profile = { ...example(now), connected: true, items: ['tap_water'], network }
  mock.invoke.mockImplementation(async (name, arg) => {
    if (name === 'startup') return false
    if (arg.op === 'snapshot') return profile
    if (arg.op === 'network') return { ...profile, network: { ...network, enabled: arg.args.enabled } }
    throw new Error(arg.op)
  })
  const wrapper = mount(App, { attachTo: document.body, global: { stubs: { TrendChart: true } } })
  await flushPromises()
  expect(wrapper.find('.electricity').exists()).toBe(false)
  const toggle = wrapper.get('[role=switch]')
  expect(toggle.attributes('aria-checked')).toBe('false')
  await toggle.trigger('click')
  await flushPromises()
  expect(toggle.attributes('aria-checked')).toBe('true')
  expect(mock.invoke.mock.calls.filter(([, value]) => value?.op === 'network')).toEqual([
    ['campus', { op: 'network', args: { enabled: true, interval: 35 } }],
  ])
  wrapper.unmount()
})
