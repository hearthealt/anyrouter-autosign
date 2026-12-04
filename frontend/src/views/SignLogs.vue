<template>
  <div class="sign-logs-page list-page">
    <header class="work-heading">
      <h1>签到记录</h1>
      <div class="work-actions">
        <UiButton :loading="loading" @click="loadLogs(pagination.page)">
          <template #icon><RefreshCw :size="15" /></template>
          刷新
        </UiButton>
      </div>
    </header>
    <section class="logs-card work-panel" aria-label="签到记录列表">
      <div class="list-toolbar">
        <div class="logs-filter-fields" role="group" aria-label="筛选签到记录">
          <UiSelect
            v-model:value="filters.account_id"
            :options="accountOptions"
            placeholder="全部账号"
            aria-label="按账号筛选"
            size="small"
            clearable
            filterable
            @update:value="loadLogs(1)"
          />
          <UiSelect
            v-model:value="filters.status"
            :options="statusOptions"
            placeholder="全部状态"
            aria-label="按签到结果筛选"
            size="small"
            clearable
            @update:value="loadLogs(1)"
          />
          <UiDateRange
            v-model:value="filters.dateRange"
            size="small"
            clearable
            placeholder="全部日期"
            aria-label="签到日期"
            class="logs-date-filter"
            @update:value="loadLogs(1)"
          />
          <UiButton v-if="hasActiveFilters" size="small" quaternary class="list-clear logs-clear" @click="clearFilters">清除筛选</UiButton>
        </div>
        <div v-if="!loadError" class="list-summary" aria-live="polite" :aria-busy="loading">
          <span>{{ hasActiveFilters ? '匹配' : '共' }} <strong>{{ pagination.itemCount }}</strong> 条</span>
          <span v-if="filters.status === null" class="is-success">成功 <strong>{{ summary.success_count }}</strong></span>
          <span v-if="filters.status === null && summary.already_signed_count">已签到 <strong>{{ summary.already_signed_count }}</strong></span>
          <span v-if="filters.status === null" class="is-error">失败 <strong>{{ summary.fail_count }}</strong></span>
        </div>
      </div>
      <div v-if="loadError && !loading" class="empty-state" role="status">
        <div class="empty-title">{{ loadError }}</div>
        <UiButton size="small" @click="loadLogs(failedPage)">重试</UiButton>
      </div>
      <div v-else-if="loading || logs.length > 0" class="table-wrap">
        <DataGrid
          :columns="columns"
          :data="logs"
          :compact="{ title: 'username', preview: ['status', 'sign_time'] }"
          :row-key="(row: SignLogRow) => row.id"
          :loading="loading"
          :pagination="false"
          :single-line="false"
          :remote="true"
          size="small"
          :scroll-x="1040"
          @update:sorter="handleSorterChange"
        />
      </div>

      <div v-else class="empty-state">
        <FileText :size="32" />
        <div class="empty-title">{{ hasActiveFilters ? '没有匹配的签到记录' : '暂无签到记录' }}</div>
      </div>

      <div v-if="pagination.itemCount > 0 && !loadError" class="pagination-wrap">
        <UiPagination
          v-model:page="pagination.page"
          v-model:page-size="pagination.pageSize"
          :item-count="pagination.itemCount"
          :page-sizes="pagination.pageSizes"
          :show-total="false"
          :disabled="loading"
          @update:page="handlePageChange"
          @update:page-size="handlePageSizeChange"
        />
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, computed, h, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { DataGrid, UiButton, UiDateRange, UiPagination, UiSelect, UiTag, type GridColumns, type GridSortState, type SortOrder } from '../ui'
import { FileText, RefreshCw } from 'lucide-vue-next'
import { signApi, accountApi } from '../api'
import { useFormat, useViewRefresh } from '../composables'
import { formatRewardAmount } from '../utils'
import ExternalLink from '../components/common/ExternalLink.vue'
import type { Account, SignLog } from '../types'
import { apiError } from '../utils/apiError'

const { formatDate, formatDateTime } = useFormat()
const route = useRoute()
const router = useRouter()

type SignLogRow = SignLog & { username?: string }
type Status = NonNullable<SignLog['status']>

const loading = ref(true)
let logsRequest = 0
let failedPage = 1
const loadError = ref('')
const logs = ref<SignLogRow[]>([])
const accounts = ref<Account[]>([])
const summary = ref({
  success_count: 0,
  fail_count: 0,
  already_signed_count: 0
})

const filters = ref({
  account_id: null as number | null,
  status: null as Status | null,
  dateRange: null as [number, number] | null
})

const hasActiveFilters = computed(() => filters.value.account_id !== null || filters.value.status !== null || filters.value.dateRange !== null)

const pagination = ref({
  page: 1,
  pageSize: 10,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50, 100]
})
type LogSortKey = 'username' | 'platform' | 'status' | 'reward' | 'sign_time'

const sortState = ref<{ columnKey: LogSortKey; order: SortOrder }>({
  columnKey: 'sign_time',
  order: 'descend'
})

const accountOptions = ref<{ label: string; value: number }[]>([])

const statusOptions = [
  { label: '成功', value: 'success' },
  { label: '已签到', value: 'already_signed' },
  { label: '失败', value: 'failed' }
]

const buildTodayRange = (): [number, number] => {
  const start = new Date()
  start.setHours(0, 0, 0, 0)

  const end = new Date()
  end.setHours(23, 59, 59, 999)

  return [start.getTime(), end.getTime()]
}

const buildDateRangeFromQuery = (startDate?: string, endDate?: string): [number, number] | null => {
  if (!startDate || !endDate) return null

  const start = new Date(`${startDate}T00:00:00`)
  const end = new Date(`${endDate}T23:59:59.999`)
  if (formatDate(start.getTime()) !== startDate || formatDate(end.getTime()) !== endDate || start > end) {
    return null
  }

  return [start.getTime(), end.getTime()]
}

const syncFiltersFromRoute = () => {
  const accountId = Number(route.query.account_id)
  filters.value.account_id = Number.isInteger(accountId) && accountId > 0 ? accountId : null

  const status = route.query.status
  filters.value.status = status === 'success' || status === 'already_signed' || status === 'failed'
    ? status
    : route.query.success === 'true' ? 'success' : route.query.success === 'false' ? 'failed' : null

  if (route.query.today) {
    filters.value.dateRange = buildTodayRange()
    return
  }

  const startDate = typeof route.query.start_date === 'string' ? route.query.start_date : undefined
  const endDate = typeof route.query.end_date === 'string' ? route.query.end_date : undefined
  filters.value.dateRange = buildDateRangeFromQuery(startDate, endDate)
}

const clearFilters = () => {
  const query = { ...route.query }
  const keys = ['today', 'account_id', 'status', 'success', 'start_date', 'end_date']
  if (keys.some(key => query[key] !== undefined)) {
    keys.forEach(key => { delete query[key] })
    // The route watcher re-applies the filters and loads the first page.
    void router.replace({ query, hash: route.hash })
    return
  }
  filters.value = { account_id: null, status: null, dateRange: null }
  void loadLogs(1)
}

const effectiveStatus = (row: SignLog) => row.status || (row.success ? 'success' : 'failed')

const getStatusTagType = (status?: string): 'success' | 'info' | 'error' => {
  switch (status) {
    case 'success':
      return 'success'
    case 'already_signed':
      return 'info'
    case 'failed':
      return 'error'
    default:
      return 'error'
  }
}

const getStatusLabel = (status?: string): string => {
  switch (status) {
    case 'success':
      return '成功'
    case 'already_signed':
      return '已签到'
    case 'failed':
      return '失败'
    default:
      return '失败'
  }
}

const getRewardDisplay = (row: SignLogRow) => {
  const reward = Number(row.reward_quota || 0)
  if (!reward) return '—'
  return `${reward > 0 ? '+' : ''}${formatRewardAmount(reward, row.reward_unit, row.reward_display)}`
}

const getPlatformName = (row: SignLogRow) => row.platform?.name || row.platform_name || '未配置平台'
const getPlatformUrl = (row: SignLogRow) => row.platform?.base_url || ''
const getSortOrder = (columnKey: LogSortKey): SortOrder =>
  sortState.value.columnKey === columnKey ? sortState.value.order : false

const columns = computed<GridColumns<SignLogRow>>(() => [
  {
    title: '账号',
    key: 'username',
    width: 190,
    ellipsis: { tooltip: true },
    sorter: 'default',
    sortOrder: getSortOrder('username'),
    render: row => h('div', { class: 'log-account-cell' }, [
      h('span', { class: 'log-account-name' }, row.username || `账号${row.account_id ?? '-'}`),
      h('span', { class: 'log-account-meta' }, `ID ${row.account_id ?? '-'}`)
    ])
  },
  {
    title: '平台',
    key: 'platform',
    width: 230,
    ellipsis: { tooltip: true },
    sorter: 'default',
    sortOrder: getSortOrder('platform'),
    render: row => h(ExternalLink, {
      href: getPlatformUrl(row),
      label: getPlatformUrl(row) || getPlatformName(row),
      mono: true
    })
  },
  {
    title: '状态',
    key: 'status',
    width: 100,
    align: 'center',
    sorter: 'default',
    sortOrder: getSortOrder('status'),
    render: row =>
      h(
        UiTag,
        {
          type: getStatusTagType(effectiveStatus(row)),
          size: 'small',
          bordered: false,
          round: false
        },
        { default: () => getStatusLabel(effectiveStatus(row)) }
      )
  },
  {
    title: '奖励',
    key: 'reward',
    width: 120,
    align: 'right',
    sorter: 'default',
    sortOrder: getSortOrder('reward'),
    render: row => h('span', { class: 'reward-value' }, getRewardDisplay(row))
  },
  {
    title: '结果',
    key: 'message',
    width: 230,
    ellipsis: { tooltip: true },
    render: row => row.message || '-'
  },
  {
    title: '时间',
    key: 'sign_time',
    width: 170,
    sorter: 'default',
    sortOrder: getSortOrder('sign_time'),
    render: row => (row.sign_time ? formatDateTime(row.sign_time) : '-')
  }
])

const loadAccounts = async () => {
  try {
    const res = await accountApi.getList()
    accounts.value = res.data || []
    accountOptions.value = accounts.value.map(account => ({
      label: account.username || `账号${account.id}`,
      value: account.id
    }))
  } catch (e: any) {
    window.$notify(e.message, 'error')
  }
}

const loadLogs = async (page = 1) => {
  const request = ++logsRequest
  loading.value = true
  loadError.value = ''
  try {
    const params: NonNullable<Parameters<typeof signApi.getAllLogs>[0]> = {
      page,
      size: pagination.value.pageSize
    }

    if (filters.value.account_id) {
      params.account_id = filters.value.account_id
    }
    if (filters.value.status !== null) {
      params.status = filters.value.status
    }
    if (filters.value.dateRange) {
      params.start_date = formatDate(filters.value.dateRange[0])
      params.end_date = formatDate(filters.value.dateRange[1])
    }
    params.sort_by = sortState.value.columnKey
    params.sort_order = sortState.value.order === 'ascend' ? 'asc' : 'desc'

    let res = await signApi.getAllLogs(params)
    if (request !== logsRequest) return
    const lastPage = Math.max(1, Math.ceil((res.data?.total || 0) / (params.size || 10)))
    if (page > lastPage) {
      page = lastPage
      if (res.data?.total) res = await signApi.getAllLogs({ ...params, page })
    }
    if (request !== logsRequest) return
    logs.value = res.data?.items || []
    pagination.value.itemCount = res.data?.total || 0
    pagination.value.page = page
    summary.value.success_count = res.data?.success_count || 0
    summary.value.fail_count = res.data?.fail_count || 0
    summary.value.already_signed_count = res.data?.already_signed_count || 0
  } catch (e: any) {
    if (request === logsRequest) {
      failedPage = page
      loadError.value = apiError(e, '加载签到记录失败')
    }
  } finally {
    if (request === logsRequest) loading.value = false
  }
}

const handlePageChange = (page: number) => {
  loadLogs(page)
}

const handlePageSizeChange = (pageSize: number) => {
  pagination.value.pageSize = pageSize
  loadLogs(1)
}

const handleSorterChange = (sorter: GridSortState | GridSortState[] | null) => {
  const nextSorter = Array.isArray(sorter) ? (sorter[0] ?? null) : sorter

  if (!nextSorter?.columnKey || !nextSorter.order) {
    sortState.value = {
      columnKey: 'sign_time',
      order: 'descend'
    }
    loadLogs(1)
    return
  }

  sortState.value = {
    columnKey: String(nextSorter.columnKey) as LogSortKey,
    order: nextSorter.order
  }
  loadLogs(1)
}

onMounted(() => {
  loadAccounts()
  syncFiltersFromRoute()
  loadLogs()
})

watch(
  () => [
    route.query.today,
    route.query.account_id,
    route.query.status,
    route.query.success,
    route.query.start_date,
    route.query.end_date
  ],
  () => {
    syncFiltersFromRoute()
    loadLogs(1)
  }
)

useViewRefresh(() => loadLogs(pagination.value.page))
</script>

<style scoped>
.logs-card { min-width: 0; container: sign-logs / inline-size; }
.logs-filter-fields {
  display: grid;
  grid-template-columns: 176px 116px 224px max-content;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
}
.logs-filter-fields > * { min-width: 0; }
.logs-date-filter :deep(.dr__field) { display: flex; width: 100%; }
/* Break against the actual table width, not the browser viewport. */
@container sign-logs (max-width: 642px) {
  .logs-filter-fields { grid-template-columns: minmax(0, 1fr) 106px minmax(0, 222px) max-content; width: 100%; }
}
@container sign-logs (max-width: 536px) {
  .logs-filter-fields { grid-template-columns: minmax(0, 1fr) minmax(96px, max-content); }
  .logs-date-filter { grid-column: 1 / -1; }
  .logs-date-filter:has(+ .logs-clear) { grid-column: 1; }
  .logs-clear { justify-self: end; }
}
.pagination-wrap {
  display: flex;
  justify-content: flex-end;
  padding: 10px 14px;
  border-top: 1px solid var(--line-faint);
}
.empty-state {
  display: grid;
  justify-items: center;
  gap: 8px;
  padding: 30px 16px;
  text-align: center;
  overflow-wrap: anywhere;
}

.sign-logs-page :deep(.reward-value) {
  font-weight: var(--font-semibold);
  color: var(--primary-color);
  font-family: var(--font-mono);
}

.sign-logs-page :deep(.log-account-cell) {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.sign-logs-page :deep(.log-account-name) {
  min-width: 0;
  overflow: hidden;
  color: var(--text-primary);
  font-weight: var(--font-medium);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sign-logs-page :deep(.log-account-meta) {
  color: var(--text-tertiary);
  font-family: var(--font-mono);
  font-size: 10px;
}

</style>
