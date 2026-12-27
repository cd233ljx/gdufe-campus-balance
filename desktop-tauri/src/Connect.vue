<script setup lang="ts">
import { ref } from 'vue'
import { ArrowRight, LoaderCircle, ExternalLink, Check } from '@lucide/vue'
import { CheckboxRoot, CheckboxIndicator } from 'reka-ui'
import Modal from './ui/Modal.vue'
import Choice from './ui/Choice.vue'
import { items, labels, campus, native, type Item, type Snapshot } from './data'
type Field = 'campus' | 'building' | 'room'
type Choice = { name: string; value: string }
interface Row {
  source: string
  selected: Record<string, string>
  options: Partial<Record<Field, Choice[]>>
}
const props = defineProps<{ profile: Snapshot }>()
const emit = defineEmits<{ close: []; saved: [s: Snapshot] }>()
const selected = ref<Item[]>(
  props.profile.connected ? [...props.profile.items] : ['electricity', 'tap_water'],
)
const rows = ref<Partial<Record<Item, Row>>>({})
const fields: Field[] = ['campus', 'building', 'room']
const names = { campus: '校区', building: '楼栋', room: '房间' }
const work = ref(''),
  error = ref('')
const reuse = props.profile.draft || props.profile.connected
function toggleItem(item: Item, enabled: boolean) {
  selected.value = items.filter((k) => (k === item ? enabled : selected.value.includes(k)))
}
async function run(label: string, fn: () => Promise<void>) {
  if (work.value) return
  work.value = label
  error.value = ''
  try {
    await fn()
  } catch (e) {
    error.value = String(e)
  } finally {
    work.value = ''
  }
}
function load(login: boolean) {
  run(login ? '请在学校登录窗口完成认证，关闭该窗口可取消。' : '正在读取学校绑定的房间…', async () => {
    rows.value = await campus('rooms', { items: selected.value, login })
  })
}
function change(item: Item, field: Field) {
  const row = rows.value[item]!,
    i = fields.indexOf(field)
  if (i === 2) return
  for (const key of fields.slice(i + 1)) {
    delete row.selected[key]
    delete row.options[key]
  }
  if (row.selected[field])
    run('正在读取房间列表…', async () => {
      row.options[fields[i + 1]] = await campus('choices', {
        item,
        field: fields[i + 1],
        parents: row.selected,
      })
    })
}
function confirm() {
  run('正在核对余额…', async () => {
    const values = Object.fromEntries(
      selected.value.map((item) => {
        const row = rows.value[item]!
        const label = fields
          .map((f) => row.options[f]?.find((c) => c.value === row.selected[f])?.name)
          .filter(Boolean)
          .join(' · ')
        return [item, { selected: row.selected, label }]
      }),
    )
    emit('saved', await campus<Snapshot>('confirm', { rows: values }))
  })
}
</script>
<template>
  <Modal
    :title="Object.keys(rows).length ? '确认宿舍信息' : '连接校园卡'"
    :description="
      Object.keys(rows).length
        ? '确认房间和账户后，将开始自动查询。'
        : '选择要监控的余额。登录后可核对或更改学校绑定的房间。'
    "
    :locked="!!work"
    @close="emit('close')"
  >
    <p v-if="!native" class="notice">网页版只供预览。请使用桌面版连接学校账号。</p>
    <fieldset :disabled="!!work || !native">
      <template v-if="!Object.keys(rows).length">
        <CheckboxRoot
          v-for="key in items"
          :key="key"
          class="checkrow"
          :disabled="!!work || !native"
          :model-value="selected.includes(key)"
          @update:model-value="(v) => toggleItem(key, v === true)"
        >
          <span class="check"
            ><CheckboxIndicator><Check /></CheckboxIndicator></span
          >{{ labels[key] }}
        </CheckboxRoot>
        <p class="small">每 30 分钟查询一次，退出程序后停止。新旧版数据分别保存。</p>
        <div class="actions">
          <button v-if="reuse" class="secondary" :disabled="!selected.length" @click="load(true)">
            重新登录
          </button>
          <button class="primary" :disabled="!selected.length" @click="load(!reuse)">
            {{ reuse ? '继续选择房间' : '登录学校账号'
            }}<component :is="reuse ? ArrowRight : ExternalLink" />
          </button>
        </div>
      </template>
      <template v-else>
        <template v-for="key in selected" :key="key">
          <section v-if="rows[key]" class="pick">
            <h3>
              {{ labels[key] }} <small>{{ rows[key]!.source }}</small>
            </h3>
            <label v-if="key === 'liwang'"
              >手机号<input v-model="rows[key]!.selected.telPhone" type="tel" maxlength="11"
            /></label>
            <div v-else class="fields">
              <div v-for="field in fields" :key="field" class="field">
                {{ names[field] }}
                <Choice
                  :label="labels[key] + ' · ' + names[field]"
                  :model-value="rows[key]!.selected[field]"
                  :choices="rows[key]!.options[field] || []"
                  :disabled="!!work || !rows[key]!.options[field]?.length"
                  @update:model-value="
                    (value) => {
                      rows[key]!.selected[field] = value
                      change(key, field)
                    }
                  "
                />
              </div>
            </div>
          </section>
        </template>
        <div class="actions">
          <button class="secondary" @click="rows = {}">返回</button
          ><button class="primary" @click="confirm">确认并开始监控</button>
        </div>
      </template>
    </fieldset>
    <p v-if="work" role="status" class="info"><LoaderCircle class="spin" />{{ work }}</p>
    <p v-if="error" role="alert" class="notice">{{ error }}</p>
  </Modal>
</template>
