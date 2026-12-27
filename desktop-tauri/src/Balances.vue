<script setup lang="ts">
import { computed } from 'vue'
import { motion, useReducedMotion } from 'motion-v'
import { ToggleGroupItem, ToggleGroupRoot } from 'reka-ui'
import {
  Zap,
  Droplet,
  Flame,
  ArrowUpRight,
  ArrowRight,
  ChevronRight,
  MonitorCheck,
  Wifi,
  Clock3,
  TriangleAlert,
} from '@lucide/vue'
import { labels, low, outlook, type Snapshot, type Trend } from './data'
import TrendChart from './TrendChart.vue'
import Amount from './ui/Amount.vue'
import Toggle from './ui/Toggle.vue'

const props = defineProps<{
  profile: Snapshot
  network: Snapshot['network']
  trend: Trend | null
  busy: boolean
  loading: boolean
  days: number
  detail: boolean
}>()
const emit = defineEmits<{
  go: [view: 'settings' | 'power' | 'net']
  connect: []
  toggle: []
  'update:days': [number]
}>()
const reduced = useReducedMotion()
const hasPower = computed(() => props.profile.items.includes('electricity'))
const water = computed(() => props.profile.items.filter((k) => k !== 'electricity'))
const lowItems = computed(() =>
  props.profile.items.filter((k) => low(props.profile, k)).map((k) => labels[k] + '偏低'),
)
const hint = computed(() =>
  props.profile.status === 'ok'
    ? outlook(props.trend, props.profile.thresholds.electricity)
    : '上次成功查询的电量',
)
const stats = computed(() => [
  { title: '近 3 天日均下降', value: props.trend?.rate, unit: '度 / 天' },
  { title: '24 小时后预计', value: props.trend?.tomorrow, unit: '度' },
  { title: '3 天后预计', value: props.trend?.threeDay, unit: '度' },
])
const basis = computed(() => props.trend?.basis?.replace(/\D/g, '') || '1')
</script>
<template>
  <div class="balance-layout" :class="{ detail, 'no-power': !hasPower, 'power-only': !water.length }">
    <section v-if="hasPower" class="panel electricity" :class="{ warn: low(profile, 'electricity') }">
      <div class="line">
        <h2 class="meter-label">
          <Zap />宿舍电量<span v-if="low(profile, 'electricity')" class="alarm"
            ><TriangleAlert />余额偏低</span
          >
        </h2>
        <button v-if="!detail" class="text-btn" @click="emit('go', 'power')">
          查看详情<ArrowUpRight />
        </button>
        <ToggleGroupRoot
          v-else
          type="single"
          :model-value="days"
          orientation="horizontal"
          class="range"
          aria-label="图表时间范围"
          @update:model-value="
            (v) => {
              if (typeof v === 'number') emit('update:days', v)
            }
          "
        >
          <ToggleGroupItem v-for="n in [7, 30, 90]" :key="n" :value="n">
            <motion.span
              v-if="days === n"
              class="range-selected"
              :layout-id="reduced ? undefined : 'range'"
              :transition="{ type: 'spring', stiffness: 490, damping: 39 }"
            />
            <span>{{ n }} 天</span>
          </ToggleGroupItem>
        </ToggleGroupRoot>
      </div>
      <Amount class="power-reading" :value="profile.balances.electricity" unit="度" />
      <div class="outlook"><Clock3 />{{ hint || '正在读取趋势…' }}</div>
      <div class="chart-block" :aria-busy="loading">
        <div class="line chart-head">
          <h3>{{ detail ? '余额变化' : '近 7 天用电趋势' }}</h3>
          <div v-if="trend?.points.length" class="legend">
            <span>实际</span><span v-if="trend.forecast.length">预测</span>
          </div>
        </div>
        <TrendChart v-if="trend?.points.length" :data="trend" :limit="profile.thresholds.electricity" />
        <div v-else class="empty chart">
          {{ loading ? '正在读取…' : '暂无电量记录，查询后会自动积累。' }}
        </div>
      </div>
      <div class="facts">
        <div v-for="stat in stats" :key="stat.title">
          <small>{{ stat.title }}</small> <Amount :value="stat.value" :unit="stat.unit" :decimals="1" />
        </div>
      </div>
    </section>
    <section v-else-if="detail" class="panel empty">
      尚未关注宿舍电量<button class="text-btn" @click="emit('connect')">
        添加监控项目<ArrowRight />
      </button>
    </section>
    <div v-if="!detail" class="utilities">
      <section v-if="water.length" class="panel water" aria-label="用水余额">
        <div v-for="k in water" :key="k" class="water-row" :class="{ warn: low(profile, k) }">
          <h2 class="meter-label">
            <component :is="k === 'liwang' ? Flame : Droplet" :class="k" />
            {{ labels[k] }}<span v-if="low(profile, k)" class="alarm">余额偏低</span>
          </h2>
          <Amount :value="profile.balances[k]" unit="元" />
          <div class="water-hint">
            {{ k === 'liwang' ? '现金余额 · ' : ''
            }}{{
              profile.thresholds[k] != null ? '低于 ' + profile.thresholds[k] + ' 元提醒' : '未开启提醒'
            }}
          </div>
        </div>
      </section>
      <section class="panel tools">
        <h2>校园服务</h2>
        <button
          class="service-link"
          @click="profile.connected ? emit('go', 'settings') : emit('connect')"
          :disabled="!profile.connected && busy"
        >
          <MonitorCheck />
          <span
            ><b>{{ profile.connected ? '自动监控中' : '自动监控未开启' }}</b>
            <small>{{
              profile.connected ? lowItems.join('、') || '每 30 分钟查询一次' : '连接校园卡后开启'
            }}</small></span
          >
          <ChevronRight />
        </button>
        <div class="net-link">
          <button class="service-link" @click="emit('go', 'net')">
            <Wifi />
            <span
              ><b>校园网自动登录</b
              ><small>{{ network.configured ? network.status : '尚未配置账号' }}</small></span
            >
            <ChevronRight v-if="!network.configured" />
          </button>
          <Toggle
            v-if="network.configured"
            label="校园网自动登录"
            :model-value="network.enabled"
            :disabled="busy"
            @update:model-value="emit('toggle')"
          />
        </div>
      </section>
    </div>
    <p v-else-if="trend" class="explain">
      {{ trend.reason || '按近 ' + basis + ' 天的平均下降速度估计，假设期间不充值。' }}
      日均下降按近 3 天记录计算。{{ trend.forecast.length ? '虚线为预测。' : ''
      }}{{ profile.thresholds.electricity != null ? '橙色横线为提醒值。' : '' }}
    </p>
  </div>
</template>
