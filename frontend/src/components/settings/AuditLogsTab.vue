<template>
  <div class="settings-pane audit-pane">
    <header class="pane-head">
      <h2 class="pane-title">审计日志</h2>
      <div class="pane-actions">
        <UiButton size="small" :loading="exporting" :disabled="loading || !!loadError" @click="exportAuditLogs">
          <template #icon><Download :size="14" aria-hidden="true" /></template>
          导出
        </UiButton>
        <UiButton size="small" type="error" ghost @click="showCleanup = true">
          <template #icon><Trash2 :size="14" aria-hidden="true" /></template>
          清理
        </UiButton>
      </div>
    </header>

    <section class="audit-panel work-panel" aria-label="审计日志列表">
      <form class="list-toolbar audit-filters" aria-label="审计日志筛选" @submit.prevent="applyFilters">
        <UiInput v-model:value="filters.keyword" placeholder="搜索关键词" aria-label="关键词" clearable size="small" class="audit-keyword" />
        <UiSelect v-model:value="filters.action" :options="actionOptions" placeholder="全部操作" aria-label="操作类型" clearable size="small" />
        <UiDateRange v-model:value="filters.dateRange" placeholder="全部日期" aria-label="日期范围" clearable size="small" class="audit-date" />
        <div class="audit-actions">
          <UiButton size="small" native-type="submit" type="primary">
            <template #icon><Search :size="14" aria-hidden="true" /></template>
            查询
          </UiButton>
          <UiButton v-if="canClear" size="small" quaternary @click="clearFilters">清除</UiButton>
        </div>
      </form>

      <div v-if="loadError && !loading" class="audit-state" role="status">
        <span>{{ loadError }}</span> <UiButton size="small" @click="load(failedPage)">重试</UiButton>
      </div>
      <DataGrid v-else-if="loading || logs.length" :columns="columns" :data="logs" :row-key="row => row.id"
        :compact="{ title: 'action_name', preview: ['username', 'created_at'] }" :loading="loading" :bordered="false" :scroll-x="900" size="small" />
      <div v-else class="audit-state" role="status">{{ hasAppliedFilters ? '没有匹配的审计日志' : '暂无审计日志' }}</div>

      <footer v-if="pagination.total && !loadError" class="audit-footer">
        <UiPagination :page="pagination.page" :page-size="pagination.size" :item-count="pagination.total" :page-sizes="[10, 20, 50, 100]"
          :disabled="loading" @update:page="load" @update:page-size="changePageSize" />
      </footer>
    </section>

    <UiModal v-model:show="showCleanup" title="清理审计日志" size="sm" :closable="!cleaning" :close-on-esc="!cleaning" :mask-closable="false">
      <div class="cleanup-body">
        <label class="cleanup-field">
          <span>清理范围</span>
          <UiSelect v-model:value="cleanupScope" :options="cleanupOptions" size="small" aria-label="清理范围" :disabled="cleaning" />
        </label>
        <p class="cleanup-impact" role="status">
          <template v-if="previewError">无法统计影响范围。 <UiButton size="tiny" @click="loadCleanupPreview">重试</UiButton></template>
          <template v-else-if="cleanupPreview === null">正在统计影响范围…</template>
          <template v-else-if="cleanupPreview === 0">该范围内没有记录。</template>
          <template v-else>预计删除 <strong>{{ cleanupPreview.toLocaleString() }}</strong> 条记录，不可撤销。</template>
        </p>
      </div>
      <template #footer>
        <UiButton size="small" :disabled="cleaning" @click="showCleanup = false">取消</UiButton>
        <UiButton size="small" type="error" :disabled="!cleanupPreview || previewError" :loading="cleaning" @click="confirmCleanup">确认清理</UiButton>
      </template>
    </UiModal>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Download, Search, Trash2 } from 'lucide-vue-next'
import { auditApi } from '../../api'
import { useFormat, useViewRefresh } from '../../composables'
import type { AuditLog } from '../../types'
import { DataGrid, UiButton, UiDateRange, UiInput, UiModal, UiPagination, UiSelect, type GridColumns } from '../../ui'
import { apiError } from '../../utils/apiError'
import { getToken } from '../../utils/auth'

type AuditRow = AuditLog & { action_name: string }
type Filters = Pick<NonNullable<Parameters<typeof auditApi.getLogs>[0]>, 'action' | 'keyword' | 'start_date' | 'end_date'>
const emptyFilters = () => ({ action: null as string | null, dateRange: null as [number, number] | null, keyword: '' })
const { formatDate } = useFormat()
const loading = ref(true)
const exporting = ref(false)
const loadError = ref('')
const logs = ref<AuditRow[]>([])
const filters = ref(emptyFilters())
const appliedFilters = ref<Filters>({})
const hasAppliedFilters = computed(() => Object.keys(appliedFilters.value).length > 0)
const canClear = computed(() => hasAppliedFilters.value || filters.value.action || filters.value.dateRange || filters.value.keyword)
const pagination = ref({ page: 1, size: 10, total: 0 })
const actionOptions = ref<{ label: string; value: string }[]>([])
let listRequest = 0
let failedPage = 1

const showCleanup = ref(false)
const cleaning = ref(false)
const cleanupScope = ref(30)
const cleanupPreview = ref<number | null>(null)
const previewError = ref(false)
let previewRequest = 0
const cleanupOptions = [
  { label: '保留最近 7 天', value: 7 }, { label: '保留最近 30 天', value: 30 },
  { label: '保留最近 90 天', value: 90 }, { label: '清空全部', value: 0 },
]
const columns: GridColumns<AuditRow> = [
  { title: '时间', key: 'created_at', width: 155, render: row => row.created_at?.replace('T', ' ').slice(0, 19) || '—' },
  { title: '操作类型', key: 'action_name', width: 110, ellipsis: true },
  { title: '操作用户', key: 'username', width: 110, ellipsis: true },
  { title: '目标', key: 'target', width: 150, ellipsis: true, render: row => row.target_name && row.target_name !== '-' ? row.target_name : row.target_type || '—' },
  { title: '详情', key: 'detail', ellipsis: { tooltip: true }, render: row => !row.detail ? '—' : typeof row.detail === 'string' ? row.detail : JSON.stringify(row.detail) },
  { title: 'IP 地址', key: 'ip_address', width: 130, ellipsis: true },
]

function applyFilters() {
  const { action, dateRange, keyword } = filters.value
  appliedFilters.value = {
    ...(action ? { action } : {}),
    ...(dateRange ? { start_date: formatDate(dateRange[0]), end_date: formatDate(dateRange[1]) } : {}),
    ...(keyword.trim() ? { keyword: keyword.trim() } : {}),
  }
  void load(1)
}
function clearFilters() {
  filters.value = emptyFilters()
  applyFilters()
}
async function load(page = pagination.value.page) {
  const request = ++listRequest
  const params = { ...appliedFilters.value, page, size: pagination.value.size }
  loading.value = true
  loadError.value = ''
  try {
    let res = await auditApi.getLogs(params)
    if (request !== listRequest) return
    if (!res.success) throw new Error(apiError(res, '加载审计日志失败'))
    const total = res.data?.total || 0
    const lastPage = Math.max(1, Math.ceil(total / params.size))
    if (page > lastPage) {
      page = lastPage
      if (total) res = await auditApi.getLogs({ ...params, page })
    }
    if (request !== listRequest) return
    if (!res.success) throw new Error(apiError(res, '加载审计日志失败'))
    logs.value = res.data?.items || []
    pagination.value.total = res.data?.total || 0
    pagination.value.page = page
  } catch (error) {
    if (request === listRequest) {
      failedPage = page
      loadError.value = apiError(error, '加载审计日志失败')
    }
  } finally {
    if (request === listRequest) loading.value = false
  }
}
function changePageSize(size: number) {
  pagination.value.size = size
  void load(1)
}

async function loadCleanupPreview() {
  const request = ++previewRequest
  cleanupPreview.value = null
  previewError.value = false
  try {
    const res = await auditApi.getLogs({ page: 1, size: 1, before_days: cleanupScope.value || undefined })
    if (typeof res.data?.total !== 'number') throw new Error('缺少清理预估')
    if (request === previewRequest) cleanupPreview.value = res.data.total
  } catch {
    if (request === previewRequest) previewError.value = true
  }
}
watch([showCleanup, cleanupScope], ([show]) => {
  if (show) void loadCleanupPreview()
  else previewRequest++
})
async function confirmCleanup() {
  if (cleaning.value || !cleanupPreview.value || previewError.value) return
  cleaning.value = true
  try {
    const res = await auditApi.cleanup({ before_days: cleanupScope.value || null })
    if (!res.success) throw new Error(res.message || '清理失败')
    window.$notify(res.message || '清理完成', 'success')
    showCleanup.value = false
    await load(1)
  } catch (error) {
    window.$notify(apiError(error, '清理失败'), 'error')
  } finally {
    cleaning.value = false
  }
}

async function exportAuditLogs() {
  if (exporting.value || loading.value || loadError.value) return
  exporting.value = true
  try {
    const token = getToken()
    const url = auditApi.export({ ...appliedFilters.value, format: 'csv' })
    const res = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
    if (!res.ok) {
      const detail = await res.json().catch(() => undefined)
      throw new Error(apiError(detail, `导出失败（HTTP ${res.status}）`))
    }
    const downloadUrl = URL.createObjectURL(await res.blob())
    const link = document.createElement('a')
    link.href = downloadUrl
    link.download = `audit_logs_${formatDate(Date.now())}.csv`
    document.body.appendChild(link)
    try { link.click() } finally {
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000)
    }
    window.$notify('导出成功', 'success')
  } catch (error) {
    window.$notify(apiError(error, '导出失败'), 'error')
  } finally {
    exporting.value = false
  }
}

onMounted(async () => {
  void load(1)
  try { actionOptions.value = (await auditApi.getActions()).data || [] } catch { /* 保留日期和关键词筛选 */ }
})
onBeforeUnmount(() => { listRequest++; previewRequest++ })
useViewRefresh(() => load())
defineExpose({ load })
</script>

<style scoped>
.audit-pane { min-width: 0; }
.audit-panel { container: audit / inline-size; }
.audit-filters { display: grid; grid-template-columns: minmax(100px, 1fr) minmax(100px, 124px) minmax(130px, 218px) auto; }
.audit-filters > * { min-width: 0; }
.audit-date :deep(.dr__field) { display: flex; width: 100%; }
.audit-actions { display: flex; gap: 5px; }
.audit-footer { padding: 8px 12px; border-top: 1px solid var(--line-faint); }
.audit-state { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 7px; min-height: 88px; padding: 12px; color: var(--ink-muted); font-size: var(--fn-sm); overflow-wrap: anywhere; }
.cleanup-body { display: grid; gap: 10px; }
.cleanup-field { display: grid; gap: 4px; font-size: var(--fn-sm); }
.cleanup-impact { padding: 8px 10px; border-radius: 6px; background: var(--surface-inset); color: var(--ink-muted); font-size: var(--fn-sm); }
.cleanup-impact strong { color: var(--bad); }
@container audit (max-width: 560px) {
  .audit-filters { grid-template-columns: minmax(0, 1fr) minmax(118px, 31%); gap: 6px; }
  .audit-actions { justify-content: end; }
}
</style>
