<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import Choice from './ui/Choice.vue'
import { day, stamp, items, labels, display, campus, sampleHistory, type Page, type Item } from './data'
const props = defineProps<{ demo: boolean; now: number; updated: string | null }>()
const start = ref(day(6)),
  end = ref(day()),
  item = ref<Item | ''>(''),
  page = ref(0)
const data = ref<Page>({ total: 0, records: [] })
const loading = ref(false),
  error = ref('')
const statuses: Record<string, string> = {
  auth: '登录过期',
  network: '网络异常',
  business: '查询被拒绝',
  parse: '数据异常',
  not_queried: '未查询',
}
const pages = computed(() => Math.max(1, Math.ceil(data.value.total / 12)))
const choices = [
  { name: '全部项目', value: 'all' },
  ...items.map((value) => ({ value, name: labels[value] })),
]
function choose(value: string) {
  item.value = items.find((k) => k === value) || ''
}
let serial = 0
async function load() {
  const id = ++serial
  error.value = ''
  loading.value = true
  try {
    if (!start.value || !end.value || start.value > end.value) throw new Error('请选择正确的日期范围。')
    const response = props.demo
      ? sampleHistory(props.now, start.value, end.value, item.value, page.value)
      : await campus<Page>('history', {
          start: start.value,
          end: end.value,
          item: item.value || null,
          page: page.value,
        })
    if (id === serial) data.value = response
  } catch (e) {
    if (id === serial) {
      error.value = e instanceof Error ? e.message : String(e)
      data.value = { total: 0, records: [] }
    }
  } finally {
    if (id === serial) loading.value = false
  }
}
watch(
  [start, end, item, () => props.demo, () => props.updated],
  () => {
    page.value = 0
    load()
  },
  { immediate: true },
)
function chooseRange(n: number) {
  start.value = day(n - 1)
  end.value = day()
}
function step(dir: number) {
  page.value += dir
  load()
}
</script>
<template>
  <div class="filters">
    <Choice
      :model-value="item || 'all'"
      label="查询项目"
      :choices="choices"
      @update:model-value="choose"
    />
    <input type="date" v-model="start" aria-label="开始日期" /><span>至</span
    ><input type="date" v-model="end" aria-label="结束日期" />
    <button v-for="n in [7, 30]" :key="n" class="text-btn" @click="chooseRange(n)">近 {{ n }} 天</button>
  </div>
  <p v-if="error" class="notice" role="alert">{{ error }}</p>
  <div class="table-box">
    <table>
      <thead>
        <tr>
          <th>查询时间</th>
          <th>项目</th>
          <th>房间 / 账户</th>
          <th>余额</th>
          <th>变化</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="(e, i) in data.records" :key="i">
          <tr v-for="row in e.rows" :key="row.item">
            <td>{{ stamp(e.time) }}</td>
            <td>{{ labels[row.item] }}</td>
            <td>{{ row.room }}</td>
            <td>
              {{
                row.status === 'ok'
                  ? display(row.amount) + ' ' + row.unit
                  : statuses[row.status] || '未成功'
              }}
            </td>
            <td :class="{ positive: Number(row.change) > 0 }">
              {{ Number(row.change) > 0 ? '+' : '' }}{{ display(row.change) }}
            </td>
          </tr>
        </template>
      </tbody>
    </table>
    <div v-if="!data.records.length" class="empty">
      {{ loading ? '正在读取…' : '这段时间没有查询记录' }}
    </div>
  </div>
  <div class="line pagination">
    <small>共 {{ data.total }} 次查询 · 余额变化包含充值</small>
    <div class="inline">
      <button class="icon-btn" aria-label="上一页" :disabled="!page || loading" @click="step(-1)">
        <ChevronLeft />
      </button>
      {{ page + 1 }} / {{ pages }}
      <button
        class="icon-btn"
        aria-label="下一页"
        :disabled="page >= pages - 1 || loading"
        @click="step(1)"
      >
        <ChevronRight />
      </button>
    </div>
  </div>
</template>
