<template>
  <div class="statistics-page">
    <header class="work-heading">
      <h1>数据统计</h1>
      <div class="work-actions">
        <UiButton :loading="refreshing" @click="refreshStatistics">
          <template #icon><RefreshCw :size="15" aria-hidden="true" /></template>
          刷新
        </UiButton>
      </div>
    </header>

    <section class="work-panel stats-summary" aria-label="统计概要" :aria-busy="overview.busy">
      <dl class="stats-metrics">
        <div><dt>本月签到</dt><dd>{{ overview.data?.month_success ?? '—' }}<small v-if="overview.data"> / {{ overview.data.month_total }}</small></dd></div>
        <div><dt>本月奖励</dt><dd>{{ monthReward }}</dd></div>
        <div><dt>累计奖励</dt><dd>{{ totalReward }}</dd></div>
        <div><dt>总成功率</dt><dd>{{ overview.data ? `${overview.data.success_rate}%` : '—' }}</dd></div>
      </dl>
      <div v-if="overview.error" class="stats-error" role="status">
        {{ overview.error }} <UiButton size="small" @click="loadOverview">重试</UiButton>
      </div>
    </section>

    <div class="stats-grid">
      <section class="work-panel stats-section" aria-labelledby="stats-trend-title" :aria-busy="trend.busy">
        <header class="work-panel-head stats-head">
          <h2 id="stats-trend-title">签到趋势</h2>
          <div class="status-filters" role="group" aria-label="趋势范围">
            <button v-for="days in trendRanges" :key="days" type="button" class="status-filter" :aria-pressed="trendDays === days" @click="trendDays = days">{{ days }} 天</button>
          </div>
        </header>
        <div v-if="trend.busy || trend.error || !hasTrend" class="stats-state" role="status">
          <UiSpinner v-if="trend.busy" aria-hidden="true" />
          {{ trend.busy ? '正在加载趋势' : trend.error || '暂无签到数据' }}
          <UiButton v-if="trend.error" size="small" @click="loadTrend">重试</UiButton>
        </div>
        <div v-else class="stats-chart"><TrendChart :data="trend.data || []" :is-dark="isDark" /></div>
      </section>

      <section class="work-panel stats-section" aria-labelledby="stats-monthly-title" :aria-busy="monthly.busy">
        <header class="work-panel-head stats-head">
          <h2 id="stats-monthly-title">月度统计</h2>
          <span class="stats-meta">近 6 个月</span>
        </header>
        <div v-if="monthly.busy || monthly.error || !hasMonthly" class="stats-state" role="status">
          <UiSpinner v-if="monthly.busy" aria-hidden="true" />
          {{ monthly.busy ? '正在加载月度统计' : monthly.error || '暂无月度数据' }}
          <UiButton v-if="monthly.error" size="small" @click="loadMonthly">重试</UiButton>
        </div>
        <div v-else class="monthly-body">
          <div class="monthly-key" aria-hidden="true"><span>月份</span><span>签到次数 <i class="legend-dot is-ok"></i>成功 <i class="legend-dot is-bad"></i>失败</span><span>成功率</span></div>
          <ul class="monthly-list" aria-label="近 6 个月签到统计">
            <li v-for="item in monthly.data" :key="item.month" class="month-row">
              <time :datetime="item.month">{{ item.month.replace('-', '.') }}</time>
              <div class="month-result">
                <span class="month-track" aria-hidden="true">
                  <i class="is-ok" :style="{ width: `${100 * item.success / peakMonthTotal}%` }"></i>
                  <i class="is-bad" :style="{ width: `${100 * item.fail / peakMonthTotal}%` }"></i>
                </span>
                <span :title="`成功 ${item.success} 次，失败 ${item.fail} 次`">{{ item.total }}<span class="sr-only"> 次，成功 {{ item.success }} 次，失败 {{ item.fail }} 次</span></span>
              </div>
              <div class="month-rate">
                <strong>{{ item.total ? `${item.success_rate}%` : '—' }}</strong>
                <small v-if="item.reward || Object.keys(item.reward_totals || {}).length">{{ formatRewardTotals(item.reward_totals, item.reward_display) }}</small>
              </div>
            </li>
          </ul>
        </div>
      </section>

      <section class="work-panel stats-section" aria-labelledby="stats-rank-title" :aria-busy="ranking.busy">
        <header class="work-panel-head stats-head">
          <h2 id="stats-rank-title">账号排行</h2>
          <UiSelect v-model:value="rankSort" :options="sortOptions" size="small" class="rank-sort" aria-label="账号排行排序" />
        </header>
        <div v-if="ranking.busy || ranking.error || !ranking.data?.items.length" class="stats-state stats-state--compact" role="status">
          <UiSpinner v-if="ranking.busy" aria-hidden="true" />
          {{ ranking.busy ? '正在加载排行' : ranking.error || '暂无排行数据' }}
          <UiButton v-if="ranking.error" size="small" @click="loadRanking(rankPage)">重试</UiButton>
        </div>
        <template v-else>
          <DataGrid :columns="rankColumns" :data="ranking.data.items" :row-key="row => row.account_id"
            :compact="{ title: 'username', preview: ['rank', 'success_count', 'success_rate'], maxWidth: 590 }" :scroll-x="590" size="small" />
          <footer class="stats-pager">
            <UiPagination :page="ranking.data.page" :page-size="rankSize" :item-count="ranking.data.total" :page-sizes="[10, 20, 50]"
              @update:page="loadRanking" @update:page-size="changeRankSize" />
          </footer>
        </template>
      </section>

      <section class="work-panel stats-section" aria-labelledby="stats-calendar-title" :aria-busy="calendar.busy">
        <header class="work-panel-head stats-head">
          <h2 id="stats-calendar-title">签到日历</h2>
          <div class="month-controls" role="group" aria-label="切换月份">
            <UiButton size="small" quaternary aria-label="上一个月" @click="changeMonth(-1)">
              <template #icon><ChevronLeft :size="15" aria-hidden="true" /></template>
            </UiButton>
            <span>{{ visibleMonth }}</span>
            <UiButton size="small" quaternary aria-label="下一个月" :disabled="visibleMonth >= today.slice(0, 7)" @click="changeMonth(1)">
              <template #icon><ChevronRight :size="15" aria-hidden="true" /></template>
            </UiButton>
          </div>
        </header>
        <div v-if="calendar.busy || calendar.error" class="stats-state" role="status">
          <UiSpinner v-if="calendar.busy" aria-hidden="true" />
          {{ calendar.busy ? '正在加载日历' : calendar.error }}
          <UiButton v-if="calendar.error" size="small" @click="loadCalendar">重试</UiButton>
        </div>
        <div v-else class="calendar-body">
          <div class="calendar-legend">
            <span><i class="legend-dot is-ok"></i>全部成功</span><span><i class="legend-dot is-mixed"></i>部分成功</span>
            <span><i class="legend-dot is-bad"></i>全部失败</span><span><i class="legend-dot"></i>无记录</span>
          </div>
          <div class="calendar-week" aria-hidden="true"><span v-for="day in weekdays" :key="day">{{ day }}</span></div>
          <ol class="calendar-days" :aria-label="`${visibleMonth} 签到日历`">
            <li v-for="(day, index) in monthDays" :key="day?.date || index" :aria-hidden="!day || undefined">
              <RouterLink v-if="day && day.total > 0" class="calendar-day" :class="calendarTone(day)" :aria-label="day.label" :title="day.label"
                :aria-current="day.date === today ? 'date' : undefined" :to="{ name: 'sign-logs', query: { start_date: day.date, end_date: day.date } }">
                <time :datetime="day.date">{{ day.number }}</time><span class="day-count">{{ day.success }}/{{ day.total }}</span>
              </RouterLink>
              <span v-else-if="day" class="calendar-day" :class="{ 'is-future': day.date > today }" :title="day.label" :aria-current="day.date === today ? 'date' : undefined">
                <time :datetime="day.date">{{ day.number }}</time><span class="sr-only">{{ day.label }}</span>
              </span>
            </li>
          </ol>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-vue-next'
import { statisticsApi } from '../api'
import TrendChart from '../components/dashboard/TrendChart.vue'
import { useFormat, useViewRefresh } from '../composables'
import type { AccountStatistics, DailyStatistics, MonthlyStatistics, StatisticsOverview } from '../types'
import { DataGrid, UiButton, UiPagination, UiSelect, UiSpinner, type GridColumns } from '../ui'
import { formatRewardTotals } from '../utils'

// Each section loads independently; a slow response for an old filter must not replace the current results.
function useSection<T>() {
  const state = shallowRef<{ data?: T; busy: boolean; error: string }>({ busy: true, error: '' })
  let sequence = 0
  onBeforeUnmount(() => { sequence++ })
  async function load(fetchData: () => Promise<{ success?: boolean; data?: T }>, errorLabel: string) {
    const request = ++sequence
    state.value = { data: state.value.data, busy: true, error: '' }
    try {
      const result = await fetchData()
      if (result.success === false) throw new Error(errorLabel)
      if (request === sequence) state.value = { data: result.data, busy: false, error: '' }
    } catch {
      if (request === sequence) state.value = { busy: false, error: errorLabel }
    }
  }
  return { state, load }
}

const { formatDate } = useFormat()
const refreshing = ref(false)
const { state: overview, load: readOverview } = useSection<StatisticsOverview>()
const { state: trend, load: readTrend } = useSection<DailyStatistics[]>()
const { state: monthly, load: readMonthly } = useSection<MonthlyStatistics[]>()
const { state: calendar, load: readCalendar } = useSection<DailyStatistics[]>()
const { state: ranking, load: readRanking } = useSection<{ items: AccountStatistics[]; total: number; page: number }>()
const trendRanges = [7, 30, 60]
const trendDays = ref(7)
const hasTrend = computed(() => trend.value.data?.some(day => day.total > 0))
const hasMonthly = computed(() => monthly.value.data?.some(item => item.total > 0))
const peakMonthTotal = computed(() => Math.max(1, ...(monthly.value.data || []).map(item => item.total)))
const monthReward = computed(() => overview.value.data ? formatRewardTotals(overview.value.data.month_reward_totals, overview.value.data.month_reward_display) : '—')
const totalReward = computed(() => overview.value.data ? formatRewardTotals(overview.value.data.total_reward_totals, overview.value.data.total_reward_display) : '—')

const today = ref(formatDate(Date.now()))
const currentMonth = ref(new Date(new Date().getFullYear(), new Date().getMonth(), 1))
const visibleMonth = computed(() => formatDate(currentMonth.value.getTime(), 'YYYY-MM'))
const weekdays = ['一', '二', '三', '四', '五', '六', '日']
type CalendarDay = { date: string; number: number; total: number; success: number; fail: number; label: string }
const monthDays = computed(() => {
  const first = currentMonth.value
  const offset = (first.getDay() + 6) % 7
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()
  const items = new Map((calendar.value.data || []).map(day => [day.date, day]))
  const days = Array<CalendarDay | null>(offset).fill(null)
  for (let number = 1; number <= last; number++) {
    const date = `${visibleMonth.value}-${String(number).padStart(2, '0')}`
    const stat = items.get(date)
    const { total = 0, success = 0, fail = 0 } = stat || {}
    const label = total ? `${date}，成功 ${success} 次，失败 ${fail} 次` : `${date}，${date > today.value ? '未到日期' : '无签到记录'}`
    days.push({ date, number, total, success, fail, label })
  }
  return days
})
const calendarTone = (day: CalendarDay) => day.fail ? (day.success ? 'is-mixed' : 'is-bad') : 'is-ok'
function changeMonth(delta: number) {
  const first = currentMonth.value
  const next = new Date(first.getFullYear(), first.getMonth() + delta, 1)
  if (formatDate(next.getTime(), 'YYYY-MM') <= today.value.slice(0, 7)) currentMonth.value = next
}

const rankPage = ref(1)
const rankSize = ref(10)
const rankSort = ref('success_count')
const sortOptions = [
  { label: '成功次数', value: 'success_count' }, { label: '连签天数', value: 'streak_days' },
  { label: '成功率', value: 'success_rate' }, { label: '累计奖励', value: 'total_reward' },
]
const rankColumns: GridColumns<AccountStatistics> = [
  { title: '排名', key: 'rank', width: 54, render: (_, index) => ((ranking.value.data?.page || 1) - 1) * rankSize.value + index + 1 },
  {
    title: '账号', key: 'username',
    render: row => h('div', { class: 'rank-identity' }, [
      h(RouterLink, { class: 'rank-account', to: { name: 'account-detail', params: { id: row.account_id } } }, () => row.username || `账号 ${row.account_id}`),
      row.is_active === false
        ? h('span', { class: 'rank-status' }, '禁用')
        : row.health_status === 'unhealthy' ? h('span', { class: 'rank-status is-bad' }, '异常') : null,
    ]),
  },
  { title: '连签', key: 'streak_days', width: 62, align: 'right', render: row => row.streak_days ? `${row.streak_days} 天` : '—' },
  { title: '成功', key: 'success_count', width: 60, align: 'right' },
  { title: '成功率', key: 'success_rate', width: 78, align: 'right', render: row => row.total_signs ? `${row.success_rate}%` : '—' },
  { title: '累计奖励', key: 'total_reward_display', width: 112, align: 'right', render: row => formatRewardTotals(row.reward_totals, row.total_reward_display) },
]
const isDark = ref(false)
let themeObserver: MutationObserver | undefined

const loadOverview = () => readOverview(() => statisticsApi.getOverview(), '统计概览加载失败')
const loadTrend = () => readTrend(() => statisticsApi.getDaily(trendDays.value), '签到趋势加载失败')
const loadMonthly = () => readMonthly(() => statisticsApi.getMonthly(6), '月度统计加载失败')
function loadCalendar() {
  const first = currentMonth.value
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0)
  return readCalendar(() => statisticsApi.getDaily(31, `${visibleMonth.value}-01`, formatDate(last.getTime())), '签到日历加载失败')
}
function loadRanking(page: number) {
  rankPage.value = page
  return readRanking(async () => {
    const params = { page, size: rankSize.value, sort_by: rankSort.value }
    const result = await statisticsApi.getAccounts(params)
    const lastPage = Math.max(1, Math.ceil((result.data?.total || 0) / params.size))
    return page > lastPage && result.success !== false ? statisticsApi.getAccounts({ ...params, page: lastPage }) : result
  }, '账号排行加载失败')
}
function changeRankSize(size: number) {
  rankSize.value = size
  void loadRanking(1)
}
async function refreshStatistics() {
  if (refreshing.value) return
  refreshing.value = true
  today.value = formatDate(Date.now())
  try {
    await Promise.all([loadOverview(), loadTrend(), loadMonthly(), loadCalendar(), loadRanking(ranking.value.data?.page || rankPage.value)])
  } finally {
    refreshing.value = false
  }
}
watch(trendDays, loadTrend)
watch(currentMonth, loadCalendar)
watch(rankSort, () => loadRanking(1))
watch(() => ranking.value.data?.page, page => { if (page) rankPage.value = page })
onMounted(() => {
  const syncTheme = () => { isDark.value = document.documentElement.dataset.theme === 'dark' }
  syncTheme()
  if (typeof MutationObserver !== 'undefined') {
    themeObserver = new MutationObserver(syncTheme)
    themeObserver.observe(document.documentElement, { attributeFilter: ['data-theme'] })
  }
  void refreshStatistics()
})
onBeforeUnmount(() => themeObserver?.disconnect())
useViewRefresh(refreshStatistics)
</script>

<style scoped>
.statistics-page { display: grid; min-width: 0; gap: clamp(12px, 1.3vw, 18px); }
.stats-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin: 0; padding: 4px; }
.stats-metrics > div { min-width: 0; padding: 11px clamp(10px, 1.35vw, 20px); }
.stats-metrics > div:first-child { border-radius: 6px; background: var(--signal-wash); }
.stats-metrics > div:nth-child(n+3) { border-inline-start: 1px solid var(--line-faint); }
.stats-metrics dt, .stats-meta { color: var(--ink-muted); font-size: var(--fn-sm); }
.stats-metrics dd { margin: 4px 0 0; color: var(--ink-max); font-size: clamp(18px, 2vw, 27px); font-weight: 660; line-height: 1.2; letter-spacing: -.03em; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.stats-metrics > div:first-child dd { color: var(--signal-deep); }
.stats-metrics small { font-size: .58em; color: var(--ink-muted); }
.stats-grid { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(292px, 1fr); align-items: start; gap: clamp(12px, 1.3vw, 18px); }
.stats-section:nth-child(-n+2) { align-self: stretch; }
.stats-head { min-height: 49px; padding: 9px 14px; flex-wrap: wrap; border-bottom: 1px solid var(--line-faint); }
.stats-head h2 { color: var(--ink-max); }
.stats-chart { padding: 9px 14px 11px; }
.stats-chart :deep(.trend-chart-container) { min-height: clamp(204px, 19vw, 272px); }
.stats-state, .stats-error { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 8px; padding: 12px; color: var(--ink-muted); font-size: var(--fn-sm); text-align: center; }
.stats-state { min-height: 180px; }
.stats-state--compact { min-height: 96px; }
.stats-error { border-top: 1px solid var(--line-faint); }
.monthly-body { padding: 0 13px 8px; }
.monthly-key, .month-row { display: grid; grid-template-columns: 52px minmax(0, 1fr) 56px; align-items: center; column-gap: 9px; }
.monthly-key { min-height: 29px; color: var(--ink-muted); font-size: var(--fn-xs); }
.monthly-key > :last-child, .month-rate { text-align: right; }
.monthly-list { margin: 0; padding: 0; list-style: none; }
.month-row { min-height: 35px; padding-block: 5px; border-top: 1px solid var(--line-faint); color: var(--ink-strong); font-size: var(--fn-sm); font-variant-numeric: tabular-nums; }
.month-row time { white-space: nowrap; }
.month-rate { display: grid; gap: 2px; }
.month-rate small { color: var(--ink-muted); line-height: 1.15; overflow-wrap: anywhere; }
.month-result { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 6px; }
.month-track { display: flex; overflow: hidden; height: 6px; border-radius: 3px; background: var(--surface-sunken); }
.month-track i.is-ok { background: var(--ok); }
.month-track i.is-bad { background: var(--bad); }
.month-controls { display: flex; align-items: center; gap: 4px; color: var(--ink-strong); font-size: var(--fn-sm); font-variant-numeric: tabular-nums; white-space: nowrap; }
.month-controls :deep(.ui-btn) { padding-inline: 6px; }
.calendar-body { padding: 8px 13px 13px; }
.calendar-legend { display: flex; flex-wrap: wrap; gap: 3px 9px; padding-block: 1px 6px; color: var(--ink-muted); font-size: var(--fn-xs); }
.calendar-legend span { white-space: nowrap; }
.legend-dot { display: inline-block; width: 6px; height: 6px; margin-inline: 2px; border-radius: 50%; background: var(--line-strong); vertical-align: 1px; }
.legend-dot.is-ok { background: var(--ok); }
.legend-dot.is-mixed { background: var(--warn); }
.legend-dot.is-bad { background: var(--bad); }
.calendar-week, .calendar-days { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 3px; margin: 0; padding: 0; list-style: none; }
.calendar-week { margin-bottom: 4px; color: var(--ink-muted); text-align: center; font-size: var(--fn-xs); }
.calendar-day { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 0 4px; min-height: 35px; padding: 2px; border: 1px solid var(--line-faint); border-radius: 5px; background: var(--surface-inset); color: var(--ink-muted); font-size: var(--fn-xs); font-variant-numeric: tabular-nums; }
.calendar-day[aria-current='date'] { border-color: var(--signal); }
.calendar-day.is-future { background: transparent; opacity: .72; }
.calendar-day.is-ok { background: var(--ok-wash); color: var(--ok); }
.calendar-day.is-mixed { background: var(--warn-wash); color: var(--warn); }
.calendar-day.is-bad { background: var(--bad-wash); color: var(--bad); }
a.calendar-day:hover { border-color: currentColor; text-decoration: underline; }
.day-count { font-size: var(--fn-2xs); overflow-wrap: anywhere; }
.rank-sort { width: 122px; }
:deep(.rank-identity) { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; min-width: 0; }
:deep(.rank-account) { min-width: 0; color: var(--signal-deep); overflow-wrap: anywhere; }
:deep(.rank-status) { padding: 1px 5px; border-radius: 4px; background: var(--surface-sunken); color: var(--ink-muted); font-size: var(--fn-2xs); white-space: nowrap; }
:deep(.rank-status.is-bad) { background: var(--bad-wash); color: var(--bad); }
:deep(.rank-account:hover) { text-decoration: underline; }
.stats-pager { padding: 8px 12px; border-top: 1px solid var(--line-faint); }
@media (max-width: 920px) { .stats-grid { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 560px) {
  .stats-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stats-metrics > div:nth-child(n+3) { border-inline-start: 0; border-top: 1px solid var(--line-faint); }
  .stats-head { padding-inline: 10px; }
  .stats-chart { padding-inline: 7px; }
  .month-controls :deep(.ui-btn), .status-filter { min-height: 34px; }
}
</style>
