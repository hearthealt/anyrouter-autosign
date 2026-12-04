<template>
  <section class="work-panel sign-history" aria-labelledby="detail-history-title">
    <header class="history-head work-panel-head">
      <h2 id="detail-history-title">签到记录</h2>
      <div class="history-filters" role="group" aria-label="按日期筛选签到记录">
        <button v-for="filter in filters" :key="filter.days" type="button" :aria-pressed="range === filter.days" @click="setRange(filter.days)">
          {{ filter.label }}
        </button>
      </div>
      <RouterLink class="history-link" :to="{ name: 'sign-logs', query: { account_id: props.accountId } }" aria-label="在签到记录页查看此账号">
        完整记录 <ChevronRight :size="14" aria-hidden="true" />
      </RouterLink>
    </header>

    <div class="history-week" :aria-busy="weekLoading">
      <span class="week-label">近 7 天</span>
      <ol class="week-days" aria-label="每日签到状态">
        <li v-for="day in week" :key="day.key" :class="`day--${day.status}`" :title="`${day.key} · ${day.label}`">
          <component :is="day.icon" :size="12" aria-hidden="true" />
          <time :datetime="day.key">{{ day.short }}</time>
          <span class="sr-only">{{ day.label }}</span>
        </li>
      </ol>
    </div>

    <div class="history-body" :aria-busy="loading">
      <div v-if="logError && !loading" class="history-state" role="status">
        <span>{{ logError }}</span>
        <UiButton size="small" @click="loadLogs(failedPage)">重试</UiButton>
      </div>
      <div v-else-if="loading && !rows.length" class="history-state" role="status">
        <UiSpinner :size="15" aria-hidden="true" /> 正在加载签到记录
      </div>
      <div v-else-if="rows.length" :class="{ 'is-updating': loading }">
        <div class="history-columns" aria-hidden="true"><span>状态</span><span>签到时间</span><span>结果</span><span>奖励</span></div>
        <ul class="history-list" aria-label="签到记录">
          <li v-for="row in rows" :key="row.id" class="history-row">
            <span class="row-status" :class="`row-status--${row.status}`">
              <component :is="row.icon" :size="13" aria-hidden="true" /> {{ row.label }}
            </span>
            <time class="row-time" :datetime="row.sign_time">{{ formatDateTime(row.sign_time) }}</time>
            <span class="row-message" :class="{ 'is-blank': !row.message }">{{ row.message || '—' }}</span>
            <span class="row-reward" :class="{ 'has-reward': row.reward }">{{ row.reward || '—' }}</span>
          </li>
        </ul>
      </div>
      <div v-else class="history-state" role="status">{{ range ? '所选时段没有签到记录' : '暂无签到记录' }}</div>
    </div>

    <footer v-if="total" class="history-footer">
      <span class="history-count">共 <strong>{{ total }}</strong> 条</span>
      <UiPagination :page="page" :page-size="pageSize" :item-count="total" :page-sizes="[10, 20, 50]" :show-total="false" :disabled="loading" :siblings="0"
        @update:page="loadLogs" @update:page-size="setPageSize" />
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { Check, ChevronRight, CircleCheck, Minus, X } from 'lucide-vue-next'
import { accountApi, signApi } from '../../api'
import { useFormat } from '../../composables'
import type { SignLog } from '../../types'
import { UiButton, UiPagination, UiSpinner } from '../../ui'
import { formatRewardAmount } from '../../utils'

const props = defineProps<{ accountId: number }>()
const { formatDate, formatDateTime } = useFormat()
const filters = [
  { label: '全部', days: 0 },
  { label: '近 7 天', days: 7 },
  { label: '近 30 天', days: 30 },
]
const states = {
  success: { label: '成功', icon: Check, priority: 3 },
  already_signed: { label: '已签到', icon: CircleCheck, priority: 2 },
  failed: { label: '失败', icon: X, priority: 1 },
  empty: { label: '无记录', icon: Minus, priority: 0 },
  unavailable: { label: '记录未加载', icon: Minus, priority: 0 },
}
const range = ref(0)
const page = ref(1)
const pageSize = ref(10)
const total = ref(0)
const loading = ref(true)
const logError = ref('')
const logs = ref<SignLog[]>([])
const weekLoading = ref(true)
const weekData = ref<{ items: SignLog[]; total: number } | null>(null)
const now = ref(new Date())
let logRequest = 0
let weekRequest = 0
let failedPage = 1

function daysAgo(days: number) {
  // The sign-log API filters by calendar date rather than rolling 24-hour windows.
  const date = new Date(now.value)
  date.setDate(date.getDate() - days)
  return formatDate(date.getTime())
}

function getStatus(log: SignLog) {
  return log.status || (log.success ? 'success' : 'failed')
}

const rows = computed(() => logs.value.map(log => {
  const status = getStatus(log)
  const amount = Number(log.reward_quota || 0)
  return {
    ...log,
    status,
    ...states[status],
    reward: amount ? `${amount > 0 ? '+' : ''}${formatRewardAmount(amount, log.reward_unit, log.reward_display)}` : '',
  }
}))

const week = computed(() => {
  const data = weekData.value
  const items = data?.items || []
  const byDay = new Map<string, keyof typeof states>()
  for (const log of items) {
    const key = formatDate(log.sign_time)
    const status = getStatus(log)
    if (states[status].priority > states[byDay.get(key) || 'empty'].priority) byDay.set(key, status)
  }
  // The query is bounded; don't present unsampled older days as confirmed empty.
  const oldest = data && data.total > items.length && items.length ? formatDate(items[items.length - 1].sign_time) : ''
  return Array.from({ length: 7 }, (_, index) => {
    const key = daysAgo(6 - index)
    const status = byDay.get(key) || (!data || (oldest && key <= oldest) ? 'unavailable' : 'empty')
    return { key, short: key.slice(5).replace('-', '/'), status, ...states[status] }
  })
})

async function loadLogs(targetPage = 1, reset = false) {
  const request = ++logRequest
  const id = props.accountId
  const days = range.value
  const size = pageSize.value
  const getPage = (number: number) => days
    ? signApi.getAllLogs({ account_id: id, start_date: daysAgo(days - 1), page: number, size })
    : accountApi.getSignLogs(id, number, size)
  loading.value = true
  logError.value = ''
  if (reset) {
    logs.value = []
    total.value = 0
    page.value = 1
  }
  try {
    let { data } = await getPage(targetPage)
    if (request !== logRequest) return false
    const lastPage = Math.max(1, Math.ceil((data?.total || 0) / size))
    if (targetPage > lastPage) {
      targetPage = lastPage
      if (data?.total) ({ data } = await getPage(targetPage))
      if (request !== logRequest) return false
    }
    logs.value = data?.items || []
    total.value = data?.total || 0
    page.value = targetPage
    return true
  } catch (error) {
    if (request === logRequest) {
      failedPage = targetPage
      logError.value = error instanceof Error ? error.message || '加载签到记录失败' : '加载签到记录失败'
    }
    return false
  } finally {
    if (request === logRequest) loading.value = false
  }
}

async function loadWeek() {
  const request = ++weekRequest
  weekLoading.value = true
  try {
    const { data } = await signApi.getAllLogs({ account_id: props.accountId, start_date: daysAgo(6), page: 1, size: 100 })
    if (request === weekRequest) weekData.value = { items: data?.items || [], total: data?.total || 0 }
  } catch {
    if (request === weekRequest) weekData.value = null
  } finally {
    if (request === weekRequest) weekLoading.value = false
  }
}

function setRange(days: number) {
  if (days === range.value) return
  range.value = days
  now.value = new Date()
  void loadLogs(1, true)
}

function setPageSize(size: number) {
  pageSize.value = size
  void loadLogs(1, true)
}

async function refresh(resetPage = false) {
  now.value = new Date()
  const [loaded] = await Promise.all([loadLogs(resetPage ? 1 : page.value), loadWeek()])
  return loaded
}

defineExpose({ refresh })
watch(() => props.accountId, () => {
  range.value = 0
  page.value = 1
  weekData.value = null
  void refresh(true)
}, { immediate: true })
onBeforeUnmount(() => { logRequest++; weekRequest++ })
</script>

<style scoped>
.sign-history { --history-pad: clamp(10px, 1.15vw, 17px); container-type: inline-size; }
.history-head { justify-content: flex-start; min-height: 52px; padding: 9px var(--history-pad); flex-wrap: wrap; }
.history-head h2 { margin-right: auto; white-space: nowrap; color: var(--ink-max); }
.history-filters {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, auto);
  gap: 2px;
  min-width: 0;
  padding: 2px;
  border: 1px solid var(--line-faint);
  border-radius: 7px;
  background: var(--surface-inset);
}
.history-filters button {
  min-height: 28px;
  padding: 3px 8px;
  border: 1px solid transparent;
  border-radius: 5px;
  background: transparent;
  color: var(--ink-muted);
  font-size: var(--fn-sm);
  font-weight: 550;
  white-space: nowrap;
}
.history-filters button:hover { color: var(--ink-max); background: var(--surface-hover); }
.history-filters button[aria-pressed='true'] { color: var(--signal-deep); background: var(--signal-wash); }
.history-link { display: inline-flex; align-items: center; gap: 2px; min-height: 32px; color: var(--signal-deep); font-size: var(--fn-sm); white-space: nowrap; }
.history-link:hover { text-decoration: underline; }

.history-week {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  min-width: 0;
  margin: 0 var(--history-pad) 11px;
  padding: 6px 8px;
  border: 1px solid var(--line-faint);
  border-radius: 7px;
  background: var(--surface-inset);
}
.week-label { padding-inline: 4px; color: var(--ink-muted); font-size: var(--fn-sm); white-space: nowrap; }
.week-days { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; margin: 0; padding: 0; list-style: none; }
.week-days li { display: flex; align-items: center; justify-content: center; gap: 4px; min-width: 0; min-height: 27px; border-radius: 4px; color: var(--ink-muted); background: var(--surface-sunken); }
.week-days li svg { flex: none; }
.week-days time { font-size: var(--fn-xs); font-variant-numeric: tabular-nums; white-space: nowrap; }
.week-days .day--success { background: var(--ok-wash); color: var(--ok); }
.week-days .day--already_signed { background: var(--info-wash); color: var(--info); }
.week-days .day--failed { background: var(--bad-wash); color: var(--bad); }
.week-days .day--unavailable { background: transparent; }

.history-columns, .history-row {
  display: grid;
  grid-template-columns: 66px 132px minmax(0, 1fr) minmax(68px, 13%);
  align-items: start;
  gap: 8px;
  padding-inline: var(--history-pad);
}
.history-columns { padding-block: 7px; border-block: 1px solid var(--line-faint); color: var(--ink-muted); background: var(--surface-inset); font-size: var(--fn-xs); font-weight: 600; }
.history-columns > :last-child { text-align: right; }
.history-list { margin: 0; padding: 0; list-style: none; }
.history-row { min-height: 42px; padding-block: 10px; color: var(--ink-strong); font-size: var(--fn-sm); line-height: 20px; }
.history-row + .history-row { border-top: 1px solid var(--line-faint); }
.history-row:hover { background: var(--surface-hover); }
.row-status { display: inline-flex; width: fit-content; max-width: 100%; align-items: center; gap: 3px; padding-inline: 5px; border-radius: 4px; font-size: var(--fn-xs); font-weight: 620; white-space: nowrap; }
.row-status svg { flex: none; }
.row-status--success { color: var(--ok); background: var(--ok-wash); }
.row-status--already_signed { color: var(--info); background: var(--info-wash); }
.row-status--failed { color: var(--bad); background: var(--bad-wash); }
.row-time, .row-reward { color: var(--ink-muted); font-variant-numeric: tabular-nums; }
.row-message, .row-reward, .row-time, .history-state { overflow-wrap: anywhere; }
.row-message { white-space: pre-wrap; }
.row-message.is-blank { color: var(--ink-muted); }
.row-reward { text-align: right; }
.row-reward.has-reward { color: var(--ink-max); font-weight: 630; }
.is-updating { opacity: .6; }
.history-state { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 7px; min-height: 88px; padding: 14px; border-top: 1px solid var(--line-faint); color: var(--ink-muted); font-size: var(--fn-sm); text-align: center; }
.history-footer { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 6px 10px; min-height: 43px; padding: 7px var(--history-pad); border-top: 1px solid var(--line-faint); }
.history-count { color: var(--ink-muted); font-size: var(--fn-sm); white-space: nowrap; }
.history-count strong { color: var(--ink-strong); font-weight: 620; }

@container (max-width: 530px) {
  .week-days li { flex-direction: column; gap: 1px; min-height: 35px; }
  .history-filters button { min-height: 34px; }
  .history-columns { display: none; }
  .history-list { border-top: 1px solid var(--line-faint); }
  .history-row { grid-template-columns: minmax(0, 1fr) fit-content(50%); gap: 3px 9px; }
  .row-time { text-align: right; }
  .row-message.is-blank, .row-reward:not(.has-reward) { display: none; }
  .row-reward.has-reward { grid-column: 2; }
}
@container (max-width: 390px) {
  .history-head { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 5px 8px; }
  .history-link { grid-area: 1 / 2; justify-self: end; }
  .history-filters { grid-column: 1 / -1; grid-auto-columns: minmax(0, 1fr); }
  .history-filters button { min-height: 36px; }
  .history-week { grid-template-columns: minmax(0, 1fr); gap: 4px; padding: 5px; }
  .week-days { gap: 2px; }
}
</style>
