<script setup lang="ts">
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'
import {
  LayoutGrid,
  ChartNoAxesCombined,
  History,
  Settings2,
  Wifi,
  CreditCard,
  RefreshCw,
  ArrowUpRight,
  X,
  ChevronRight,
  Mail,
  Bell,
  MapPin,
  Info,
} from '@lucide/vue'
import { motion, MotionConfig, useReducedMotion } from 'motion-v'
import { Toaster, toast } from 'vue-sonner'
import {
  native,
  startup,
  campus,
  blank,
  example,
  sampleTrend,
  labels,
  stamp,
  unit,
  type Snapshot,
  type Trend,
  type Card,
  type Values,
} from './data'
import Balances from './Balances.vue'
import HistoryView from './History.vue'
import Connect from './Connect.vue'
import Modal from './ui/Modal.vue'
import Toggle from './ui/Toggle.vue'
import Amount from './ui/Amount.vue'
import { version } from '../package.json'
const reduced = useReducedMotion()
const nav = [
  { key: 'home', label: '概览', icon: LayoutGrid },
  { key: 'power', label: '用电趋势', icon: ChartNoAxesCombined },
  { key: 'card', label: '校园卡', icon: CreditCard },
  { key: 'net', label: '校园网', icon: Wifi },
  { key: 'history', label: '查询记录', icon: History },
] as const
type View = (typeof nav)[number]['key'] | 'settings'
const view = ref<View>('home')
const title = computed(() =>
  view.value === 'home'
    ? '宿舍概览'
    : view.value === 'settings'
      ? '设置'
      : nav.find((n) => n.key === view.value)!.label,
)
const real = ref<Snapshot>(blank)
const ready = ref(!native)
const demo = computed(() => !real.value.connected)
const now = ref(Date.now())
const sample = ref(example(now.value))
const current = computed(() => (demo.value ? sample.value : real.value))
const hasPower = computed(() => current.value.items.includes('electricity'))
const rooms = computed(() =>
  [
    ...new Set(
      current.value.items
        .filter((k) => k !== 'liwang')
        .map((k) => current.value.rooms[k])
        .filter(Boolean),
    ),
  ].join(' / '),
)
const busy = ref(''),
  error = ref(''),
  connecting = ref(false)
const trend = ref<Trend | null>(null),
  days = ref(7),
  loadingTrend = ref(false)
const thresholds = ref<Values>({ ...current.value.thresholds })
const net = ref({ account: '', password: '', interval: 30, enabled: false })
const email = ref(''),
  code = ref(''),
  auto = ref(false)
const cards = ref<Card[] | null>(null)
type Release = { version: string; notes: string; installed: boolean }
const release = ref<Release | null>(null)
function checkUpdate() {
  run('正在检查更新', async () => {
    release.value = await campus<Release | null>('check_update')
    if (!release.value) notify('已是最新正式版')
  })
}
function installUpdate() {
  run('正在下载并校验安装包', async () => {
    try {
      await campus('install_update', { version: release.value?.version })
    } finally {
      release.value = null
    }
  })
}
const help = ref(false),
  scroll = ref<HTMLElement>()
const statuses: Record<string, string> = {
  auth: '登录已过期，请重新登录。',
  network: '网络暂不可用，当前显示上次成功查询的余额。',
  business: '学校暂未接受查询，请核对房间。',
  parse: '学校返回的余额暂时无法识别。',
}
const demoCard = {
  label: '校园一卡通',
  balance: '86.45',
  electronic: '22.00',
  unsettled: '1.50',
  status: '未挂失 · 未冻结',
  expiry: '2028-06-30',
}
let clockTimer: number,
  seq = 0
const off: UnlistenFn[] = []
function notify(text: string) {
  toast.success(text, { id: 'result' })
}
watch([connecting, help], ([picker, about]) => {
  if (picker || about) toast.dismiss('result')
})
watch(busy, (label) => {
  if (label) toast.loading(label, { id: 'busy', duration: Infinity })
  else toast.dismiss('busy')
})
function update(s: Snapshot) {
  real.value = s
  ready.value = true
}
function resetForms() {
  thresholds.value = { ...current.value.thresholds }
  const { interval, enabled } = real.value.network
  net.value = { account: '', password: '', interval, enabled }
  email.value = real.value.email
  code.value = ''
}
async function run(label: string, task: () => Promise<void>) {
  if (busy.value) return
  busy.value = label
  error.value = ''
  try {
    await task()
  } catch (e) {
    error.value = String(e)
  } finally {
    busy.value = ''
  }
}
async function readTrend() {
  const id = ++seq
  if (!hasPower.value) {
    trend.value = null
    loadingTrend.value = false
    return
  }
  loadingTrend.value = true
  try {
    const d = demo.value
      ? sampleTrend(now.value, days.value, current.value.thresholds.electricity)
      : await campus<Trend>('trend', { days: days.value })
    if (seq === id)
      trend.value =
        d && current.value.status !== 'ok'
          ? {
              ...d,
              forecast: [],
              crossing: null,
              tomorrow: null,
              threeDay: null,
              reason: '查询未成功，暂缓预测。',
            }
          : d
  } catch (e) {
    if (id === seq) {
      error.value = String(e)
      trend.value = null
    }
  } finally {
    if (id === seq) loadingTrend.value = false
  }
}
watch(
  [
    () => current.value.status,
    () => current.value.updated,
    () => current.value.thresholds.electricity,
    hasPower,
    demo,
  ],
  ([, , , power, preview], [, , , hadPower, wasPreview]) => {
    if (ready.value) {
      if (power !== hadPower || preview !== wasPreview) trend.value = null
      readTrend()
    }
  },
)
// Keep the existing canvas and its scales during a range change.
watch(days, () => {
  if (ready.value) readTrend()
})
watch(view, (value, old) => {
  scroll.value?.scrollTo(0, 0)
  if (value === 'home' && days.value !== 7) days.value = 7
  else if (!demo.value && (value === 'home' || value === 'power') && !loadingTrend.value) readTrend()
  if (old === 'net' || old === 'settings' || value === 'net' || value === 'settings') resetForms()
  if (value === 'card' && demo.value) cards.value = [demoCard]
  if (old === 'card') cards.value = null
  error.value = ''
})
function saved(s: Snapshot) {
  connecting.value = false
  update(s)
  cards.value = null
  view.value = 'home'
  resetForms()
  notify('已连接校园卡，自动监控已开启')
}
function refresh() {
  run('正在刷新余额', async () => {
    if (demo.value) {
      now.value = Date.now()
      sample.value = { ...example(now.value), thresholds: sample.value.thresholds }
      notify('已刷新示例，未查询学校账号')
    } else {
      const s = await campus<Snapshot>('refresh')
      update(s)
      if (s.status === 'ok') notify('已更新余额')
    }
  })
}
function saveThresholds() {
  run('正在保存', async () => {
    const values = { ...thresholds.value }
    for (const k of current.value.items) {
      const text = String(values[k] ?? '').trim()
      if (text && !/^\d{1,6}(\.\d{1,2})?$/.test(text)) throw '请输入非负数，最多保留两位小数。'
      values[k] = text || null
    }
    if (demo.value) {
      sample.value.thresholds = values
      notify('已应用到本次预览')
    } else {
      update(await campus('settings', values))
      notify('提醒设置已保存')
    }
    resetForms()
  })
}
function network(op: 'network' | 'retry' | 'diagnose', toggle?: boolean) {
  run(op === 'diagnose' ? '正在检测网络' : '正在更新校园网', async () => {
    const args =
      toggle === undefined ? net.value : { enabled: toggle, interval: real.value.network.interval }
    update(await campus(op, args))
    resetForms()
    notify(op === 'network' ? '校园网设置已保存' : real.value.network.status)
  })
}
function quickNet() {
  if (!real.value.network.configured) {
    view.value = 'net'
    return
  }
  network('network', !real.value.network.enabled)
}
function mail(bind: boolean) {
  run(bind ? '正在发送测试邮件' : '正在关闭提醒', async () => {
    update(
      await campus(bind ? 'bind' : 'unbind', bind ? { address: email.value, code: code.value } : {}),
    )
    code.value = ''
    notify(bind ? '测试邮件已发送，绑定成功' : '邮件提醒已关闭')
  })
}
function getCards() {
  run('正在查询校园卡', async () => {
    cards.value = demo.value ? [demoCard] : await campus<Card[]>('card')
    if (demo.value) notify('当前展示的是示例校园卡')
  })
}
async function init() {
  if (native) {
    await run('正在读取本机配置', async () => {
      update(await campus<Snapshot>('snapshot'))
      auto.value = await startup()
    })
  }
  resetForms()
  if (ready.value && demo.value) readTrend()
}
onMounted(async () => {
  await init()
  if (native) {
    clockTimer = window.setInterval(() => {
      if (
        real.value.connected &&
        !busy.value &&
        !connecting.value &&
        hasPower.value &&
        (view.value === 'home' || view.value === 'power')
      )
        readTrend()
    }, 60000)
    off.push(await listen<Snapshot>('campus-change', (e) => update(e.payload)))
    off.push(await listen<string>('campus-error', (e) => (error.value = e.payload)))
  }
})
onBeforeUnmount(() => {
  clearInterval(clockTimer)
  toast.dismiss()
  off.forEach((f) => f())
})
</script>

<template>
  <MotionConfig reduced-motion="user"
    ><div class="shell">
      <aside>
        <div class="brand">广财校园工具箱</div>
        <nav aria-label="主导航">
          <button
            v-for="n in nav"
            :key="n.key"
            :class="{ active: view === n.key }"
            :aria-current="view === n.key ? 'page' : undefined"
            @click="view = n.key"
          >
            <motion.span
              v-if="view === n.key"
              :layout-id="reduced ? undefined : 'nav-marker'"
              class="nav-marker"
              :transition="{ type: 'spring', stiffness: 480, damping: 39 }"
            /><component :is="n.icon" /><span>{{ n.label }}</span>
          </button>
        </nav>
        <div class="rail-end">
          <button
            class="rail-settings"
            :class="{ active: view === 'settings' }"
            @click="view = 'settings'"
          >
            <Settings2 />设置
          </button>
          <button class="identity" @click="connecting = true" :disabled="!ready || !!busy">
            <span class="avatar"><CreditCard /></span>
            <span
              ><b>{{ real.connected ? '校园卡已连接' : '连接校园卡' }}</b
              ><small>{{
                real.connected ? '更换房间或项目' : real.draft ? '继续选择房间' : '登录学校账号'
              }}</small></span
            ><ChevronRight />
          </button>
        </div>
      </aside>
      <main ref="scroll">
        <motion.div
          class="page"
          :key="view"
          :initial="reduced ? false : { opacity: 0, y: 5 }"
          :animate="{ opacity: 1, y: 0 }"
          :transition="{ duration: 0.18, ease: 'easeOut' }"
        >
          <header class="line">
            <div class="inline heading">
              <h1>{{ title }}</h1>
              <button
                v-if="ready && demo && view !== 'net'"
                class="preview"
                :disabled="!!busy"
                @click="connecting = true"
              >
                示例数据<ArrowUpRight />
              </button>
            </div>
            <div v-if="ready && view === 'home'" class="inline">
              <small v-if="current.updated" class="last">{{ stamp(current.updated) }} 更新</small>
              <button class="secondary" :disabled="!!busy" @click="refresh">
                <RefreshCw :class="{ spin: busy === '正在刷新余额' }" />刷新
              </button>
            </div>
            <button v-if="view === 'settings'" class="text-btn" @click="help = true">
              <Info />关于与帮助
            </button>
          </header>
          <div v-if="error" class="notice line" role="alert">
            {{ error }}<button class="icon-btn" aria-label="关闭提示" @click="error = ''"><X /></button>
          </div>
          <div v-if="!ready" class="empty">
            <span v-if="busy">正在连接本地服务…</span
            ><button v-else class="secondary" @click="init">重试连接</button>
          </div>
          <template v-else>
            <div v-if="statuses[real.status]" class="notice line" role="alert">
              {{ statuses[real.status] }}
              <button
                v-if="['auth', 'business'].includes(real.status)"
                class="text-btn"
                @click="connecting = true"
              >
                连接校园卡
              </button>
            </div>
            <template v-if="view === 'home' || view === 'power'">
              <div v-if="rooms" class="location inline"><MapPin />{{ rooms }}</div>
              <Balances
                :key="demo ? 'demo' : 'connected'"
                :profile="current"
                :network="real.network"
                :trend="trend"
                :busy="!!busy"
                :loading="loadingTrend"
                :detail="view === 'power'"
                v-model:days="days"
                @go="view = $event"
                @connect="connecting = true"
                @toggle="quickNet"
              />
            </template>
            <HistoryView v-if="view === 'history'" :demo="demo" :now="now" :updated="real.updated" />
            <template v-if="view === 'card'">
              <div class="line section-intro">
                <p>校园卡单独查询，不参与水电监控。</p>
                <button class="secondary" @click="getCards" :disabled="!!busy">
                  <RefreshCw />查询校园卡
                </button>
              </div>
              <section v-if="!cards" class="empty panel">
                <CreditCard />点击“查询校园卡”读取当前余额与状态。
              </section>
              <p v-else-if="!cards.length" class="empty">学校未返回可显示的校园卡。</p>
              <section v-for="(card, i) in cards" :key="i" class="card-account panel">
                <div class="card-face">
                  <h2><CreditCard />{{ card.label }}</h2>
                  <div><span>卡账户余额</span><Amount :value="card.balance" unit="元" /></div>
                  <small>有效期至 {{ card.expiry }}</small>
                </div>
                <dl class="card-details">
                  <div>
                    <dt>电子账户余额</dt>
                    <dd><Amount :value="card.electronic" unit="元" /></dd>
                  </div>
                  <div>
                    <dt>卡内待结算金额</dt>
                    <dd><Amount :value="card.unsettled" unit="元" /></dd>
                  </div>
                  <div>
                    <dt>卡片状态</dt>
                    <dd>{{ card.status }}</dd>
                  </div>
                </dl>
              </section>
            </template>
            <template v-if="view === 'net'">
              <div class="panel form-section">
                <div class="line">
                  <h2><Wifi />{{ real.network.status }}</h2>
                  <button class="secondary" :disabled="!!busy || !native" @click="network('diagnose')">
                    检测网络
                  </button>
                </div>
                <p v-if="!native" class="small">网络检测与认证仅可在桌面端使用。</p>
                <p v-else>校园网与校园卡分别登录。开启后仅在检测到校园认证入口时尝试重连。</p>
                <form @submit.prevent="network('network')">
                  <fieldset :disabled="!native || !!busy">
                    <div class="setting">
                      自动登录<Toggle
                        label="自动登录"
                        v-model="net.enabled"
                        :disabled="!!busy || !native"
                      />
                    </div>
                    <label class="setting"
                      >校园网账号<input
                        v-model="net.account"
                        autocomplete="off"
                        :placeholder="real.network.configured ? '已保存，留空沿用' : '请输入账号'"
                    /></label>
                    <label class="setting"
                      >校园网密码<input
                        type="password"
                        v-model="net.password"
                        autocomplete="new-password"
                        :placeholder="real.network.configured ? '已保存，留空沿用' : '请输入密码'"
                    /></label>
                    <label class="setting"
                      >检测间隔（秒）<input
                        type="number"
                        required
                        min="5"
                        max="300"
                        v-model.number="net.interval"
                    /></label>
                    <div class="actions">
                      <button
                        v-if="real.network.enabled"
                        type="button"
                        class="secondary"
                        :disabled="!!busy"
                        @click="network('retry')"
                      >
                        重新检测并登录
                      </button>
                      <button class="primary" :disabled="!!busy || !native">保存校园网设置</button>
                    </div>
                  </fieldset>
                </form>
                <p class="small">
                  凭据由 Windows 加密保存在本机。学校认证接口使用 HTTP，请仅在可信的校园网络中启用。
                </p>
              </div>
            </template>
            <template v-if="view === 'settings'">
              <section class="panel form-section">
                <h2><Bell />低额提醒</h2>
                <p>
                  {{
                    demo
                      ? '仅在本次示例预览中生效。'
                      : '低于设定值时发送提醒，同一低余额周期仅提醒一次。'
                  }}留空可关闭该项提醒。
                </p>
                <form @submit.prevent="saveThresholds">
                  <label class="setting" v-for="k in current.items" :key="k"
                    >{{ labels[k] }}（{{ unit(k) }}）<input
                      type="text"
                      inputmode="decimal"
                      placeholder="已关闭"
                      v-model="thresholds[k]"
                  /></label>
                  <div class="actions">
                    <button class="primary" :disabled="!!busy">
                      {{ demo ? '应用到预览' : '保存提醒设置' }}
                    </button>
                  </div>
                </form>
              </section>
              <section class="panel form-section">
                <h2><Mail />QQ 邮箱提醒</h2>
                <p v-if="demo">连接校园卡后可绑定 QQ 邮箱，接收余额不足提醒。</p>
                <template v-else>
                  <p>
                    {{
                      real.email ? '已绑定 ' + real.email : '使用 SMTP 授权码。绑定时会发送测试邮件。'
                    }}
                  </p>
                  <p v-if="real.mailError" class="notice">发送失败，稍后将自动重试。请检查授权码。</p>
                  <form @submit.prevent="mail(true)">
                    <label class="setting"
                      >QQ 邮箱<input v-model="email" required type="email" placeholder="账号@qq.com"
                    /></label>
                    <label class="setting"
                      >SMTP 授权码<input
                        v-model="code"
                        required
                        type="password"
                        autocomplete="new-password"
                    /></label>
                    <div class="actions">
                      <button
                        v-if="real.email"
                        type="button"
                        class="secondary"
                        @click="mail(false)"
                        :disabled="!!busy"
                      >
                        关闭邮箱提醒
                      </button>
                      <button class="secondary" :disabled="!!busy">发送测试邮件并绑定</button>
                    </div>
                  </form>
                </template>
              </section>
              <section class="panel form-section">
                <h2><Settings2 />常规</h2>
                <div class="setting">
                  开机后在托盘运行
                  <Toggle
                    label="开机后在托盘运行"
                    :model-value="auto"
                    :disabled="!native || !!busy"
                    @update:model-value="
                      (value) =>
                        run('正在设置', async () => {
                          auto = await startup(value)
                        })
                    "
                  />
                </div>
                <button class="setting" :disabled="!!busy" @click="connecting = true">
                  <span>{{
                    real.connected ? '重新登录或更换监控项目' : '连接校园卡'
                  }}</span><ChevronRight />
                </button>
                <button v-if="native" class="setting" :disabled="!!busy" @click="checkUpdate">
                  检查更新<span class="inline small">v{{ version }} <ChevronRight /></span>
                </button>
                <p>关闭窗口后保留托盘监控，右键托盘图标可退出程序。</p>
              </section>
            </template>
          </template>
        </motion.div>
      </main>

      <Connect v-if="connecting" :profile="real" @close="connecting = false" @saved="saved" />
      <Modal
        v-if="release"
        :title="'发现新版本 v' + release.version"
        :description="'当前版本 v' + version"
        :locked="!!busy"
        @close="release = null"
      >
        <p style="white-space: pre-wrap; overflow-wrap: anywhere">{{ release.notes }}</p>
        <p v-if="release.installed">校验通过后将退出并安装更新，完成后自动重新打开。</p>
        <p v-else>便携版请前往 GitHub Releases 手动下载新版，并保留原来的 data 文件夹。</p>
        <div class="actions">
          <button class="secondary" :disabled="!!busy" @click="release = null">稍后</button>
          <button v-if="release.installed" class="primary" :disabled="!!busy" @click="installUpdate">
            {{ busy || '下载并安装' }}
          </button>
        </div>
      </Modal>
      <Modal
        v-if="help"
        title="广财校园工具箱"
        :description="'版本 ' + version + ' · Windows 桌面版'"
        @close="help = false"
      >
        <p>
          从左下角连接校园卡，在学校页面完成登录，然后选择宿舍。查询记录保存在本机，保留最近 365 天。
        </p>
        <p>开机、联网并保持程序运行才能定时刷新。关闭窗口后可从系统托盘重新打开或退出。</p>
        <p>本项目由个人维护，与学校及校园卡平台无隶属关系。</p>
      </Modal>
    </div>
    <Toaster position="bottom-center" :visible-toasts="2" :duration="2800" :offset="20" />
  </MotionConfig>
</template>
