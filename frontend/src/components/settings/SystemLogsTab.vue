<template>
  <UiLoading :show="loading">
    <div class="settings-pane system-logs">
      <header class="pane-head">
        <h2 class="pane-title">系统日志</h2>
        <div class="pane-actions">
          <UiCheckbox v-model:checked="autoRefresh" size="small">自动刷新</UiCheckbox>
          <UiButton size="small" :loading="loading" @click="refresh">
            <template #icon><RefreshCw :size="14" /></template>
            刷新
          </UiButton>
        </div>
      </header>

      <form class="log-toolbar" role="search" aria-label="筛选系统日志" @submit.prevent="loadLogs()">
        <UiSelect
          v-model:value="filters.file"
          :options="fileOptions"
          class="log-file-filter"
          aria-label="日志文件"
          size="small"
        />
        <UiSelect
          v-model:value="filters.level"
          :options="levelOptions"
          placeholder="全部级别"
          aria-label="日志级别"
          clearable
          class="log-level-filter"
          size="small"
        />
        <UiInput
          :value="filters.keyword"
          placeholder="搜索关键词"
          aria-label="搜索日志"
          enterkeyhint="search"
          clearable
          size="small"
          class="log-search"
          @update:value="updateKeyword"
        >
          <template #suffix>
            <UiButton size="tiny" quaternary native-type="submit" aria-label="查询日志" title="查询日志">
              <template #icon><Search :size="14" /></template>
            </UiButton>
          </template>
        </UiInput>
        <div class="log-file-actions">
          <UiDropdown :options="fileActions" @select="handleFileAction" v-slot="{ expanded }">
            <UiButton class="log-menu-button" size="small" aria-label="日志文件操作" title="日志文件操作" aria-haspopup="menu" :aria-expanded="expanded">
              <template #icon><Ellipsis :size="17" /></template>
            </UiButton>
          </UiDropdown>
        </div>
      </form>

      <section class="log-panel" aria-label="日志列表" :aria-busy="loading || loadingMore">
        <div ref="logViewport" class="log-viewport" tabindex="0" role="region" aria-label="日志内容">
          <div v-if="rows.length" class="log-columns" aria-hidden="true">
            <span>时间（UTC+8）</span><span>级别</span><span>来源</span><span>内容</span>
          </div>
          <ul v-if="rows.length" class="log-list">
            <li v-for="(log, index) in rows" :key="`${log.time}-${log.logger}-${log.message.slice(0, 96)}-${index}`" class="log-entry" :data-level="log.level">
              <time v-if="log.dateTime" class="log-time" :datetime="log.dateTime">{{ log.time }}</time>
              <span v-else class="log-time">{{ log.time || '—' }}</span>
              <span class="log-level" :title="log.level">{{ log.level }}</span>
              <span class="log-source" :title="log.logger">{{ log.logger || '—' }}</span>
              <div class="log-body">
                <span class="log-message">{{ log.message }}</span>
                <details v-if="log.context || log.exception" class="log-details">
                  <summary>{{ log.exception ? '异常详情' : '上下文' }}</summary>
                  <pre v-if="log.exception">{{ log.exception }}</pre>
                  <pre v-if="log.context">{{ log.context }}</pre>
                </details>
              </div>
            </li>
          </ul>
          <p v-else class="log-empty">{{ loading ? '加载中…' : loadError || (activeQuery?.level || activeQuery?.keyword ? '没有匹配的日志' : '暂无日志') }}</p>
        </div>
        <footer class="log-status">
          <span class="log-status-count" aria-live="polite">{{ rows.length }} / {{ total }} 条</span>
          <UiButton v-if="hasMore" size="small" quaternary :loading="loadingMore" :disabled="loading" @click="loadMore">
            加载更多
            <template #icon><ChevronDown :size="14" /></template>
          </UiButton>
        </footer>
      </section>
    </div>

    <UiModal
      :show="clearTarget !== null"
      title="清空日志文件"
      size="sm"
      negative-text="取消"
      positive-text="确认清空"
      positive-tone="error"
      :positive-loading="clearing"
      :closable="!clearing"
      :close-on-esc="!clearing"
      :mask-closable="!clearing"
      @update:show="value => { if (!value && !clearing) clearTarget = null }"
      @positive-click="clearFile"
    >
      <p class="cleanup-impact">清空 <strong>{{ clearTarget }}</strong> 的内容后无法恢复。</p>
    </UiModal>

    <UiModal
      v-model:show="showCleanup"
      title="批量清理日志"
      size="sm"
      negative-text="取消"
      positive-text="确认清理"
      positive-tone="error"
      :positive-loading="cleaning"
      @positive-click="confirmCleanup"
    >
      <div class="cleanup-body">
        <div class="cleanup-field">
          <span class="cleanup-label">清理范围</span>
          <UiSelect
            v-model:value="cleanupScope"
            :options="cleanupOptions"
            size="small"
            aria-label="清理范围"
          />
        </div>
        <p class="cleanup-impact">
          <template v-if="cleanupPreview.count === 0">该范围内没有归档文件。</template>
          <template v-else>
            将删除 <strong>{{ cleanupPreview.count }}</strong> 个归档文件，释放约
            <strong>{{ formatBytes(cleanupPreview.bytes) }}</strong>。
          </template>
        </p>
        <p class="cleanup-note">
          <template v-if="cleanupScope === 0">
            同时清空正在写入的日志，文件保留，清空后无法恢复。
          </template>
          <template v-else>
            仅清理超过保留天数的归档，不影响正在写入的日志。
          </template>
        </p>
      </div>
    </UiModal>
  </UiLoading>
</template>

<script setup lang="ts">
import { ref, computed, shallowRef, watch, onMounted, onUnmounted } from 'vue'
import { UiButton, UiCheckbox, UiDropdown, UiInput, UiLoading, UiModal, UiSelect } from '../../ui'
import { Archive, ChevronDown, Download, Ellipsis, RefreshCw, Search, Trash2 } from 'lucide-vue-next'
import { logsApi } from '../../api'
import { getToken } from '../../utils/auth'
import { apiError } from '../../utils/apiError'

interface LogItem {
  timestamp: string
  level: string
  logger: string
  message: string
  extra?: Record<string, unknown>
}

interface LogFile {
  name: string
  size: number
  size_display: string
  modified: string
}

interface LogQuery {
  file: string
  level?: string
  keyword?: string
}

/** 与后端 app/services/log_cleanup.py 的 ACTIVE_LOG_FILES 保持一致 */
const ACTIVE_LOG_FILES = ['app.log', 'error.log', 'app.daily.log']
const PAGE_SIZE = 100

const loading = ref(false)
const loadingMore = ref(false)
const logs = shallowRef<LogItem[]>([])
const total = ref(0)
const hasMore = ref(false)
const loadError = ref('')
const files = ref<LogFile[]>([])
const autoRefresh = ref(false)
const logViewport = ref<HTMLElement | null>(null)
const activeQuery = shallowRef<LogQuery>()
let requestId = 0
let timer: number | null = null
let polling = false

const showCleanup = ref(false)
const cleaning = ref(false)
const clearTarget = ref<string | null>(null)
const clearing = ref(false)

const logClock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Shanghai', hourCycle: 'h23',
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
})

function formatLogTime(timestamp: string) {
  // Older backends still return ISO timestamps with fractional seconds and a numeric offset.
  const match = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(?:\.\d+)?(Z|[+-]\d{2}:\d{2})?$/.exec(timestamp)
  if (!match) return { time: timestamp, dateTime: undefined }
  const [, date, clock, offset] = match
  let time = `${date} ${clock}`
  if (offset && offset !== '+08:00') {
    const instant = new Date(`${date}T${clock}${offset}`)
    if (Number.isNaN(instant.getTime())) return { time: timestamp, dateTime: undefined }
    const parts = Object.fromEntries(logClock.formatToParts(instant).map(({ type, value }) => [type, value]))
    time = `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`
  }
  return { time, dateTime: `${time.replace(' ', 'T')}+08:00` }
}

const rows = computed(() => logs.value.map(log => {
  const { exception, ...context } = log.extra ?? {}
  if (exception != null && typeof exception !== 'string') Object.assign(context, { exception })
  return {
    ...formatLogTime(log.timestamp || ''),
    level: (log.level || 'INFO').replace(/\x1b\[[0-9;]*m/g, '').trim().toUpperCase() || 'INFO',
    logger: log.logger || '',
    message: String(log.message ?? ''),
    exception: typeof exception === 'string' ? exception : '',
    context: Object.keys(context).length ? JSON.stringify(context, null, 2) : '',
  }
}))

/** 0 表示清空全部 */
const cleanupScope = ref(30)
const cleanupOptions = [
  { label: '保留最近 7 天', value: 7 },
  { label: '保留最近 30 天', value: 30 },
  { label: '保留最近 90 天', value: 90 },
  { label: '清空全部', value: 0 }
]

const formatBytes = (size: number) => {
  let value = size
  for (const unit of ['B', 'KB', 'MB', 'GB']) {
    if (value < 1024) return `${value.toFixed(1)} ${unit}`
    value /= 1024
  }
  return `${value.toFixed(1)} TB`
}

/**
 * 预估影响直接从已加载的 files 本地算，不额外请求后端。
 * 判定规则要和 log_cleanup.cleanup_log_files 一致：只看归档文件的修改时间。
 */
const cleanupPreview = computed(() => {
  const archived = files.value.filter(f => !ACTIVE_LOG_FILES.includes(f.name))
  if (cleanupScope.value === 0) {
    return { count: archived.length, bytes: archived.reduce((sum, f) => sum + (f.size || 0), 0) }
  }
  const cutoff = Date.now() - cleanupScope.value * 86400_000
  const hit = archived.filter(f => new Date(f.modified.replace(' ', 'T')).getTime() < cutoff)
  return { count: hit.length, bytes: hit.reduce((sum, f) => sum + (f.size || 0), 0) }
})

const confirmCleanup = async () => {
  cleaning.value = true
  try {
    const res = await logsApi.cleanup({ before_days: cleanupScope.value || null })
    window.$notify(res.message || '清理完成', 'success')
    showCleanup.value = false
    await loadFiles()
    if (files.value.some(file => file.name === filters.value.file) || filters.value.file === 'app.log') {
      await loadLogs()
    } else {
      filters.value.file = 'app.log'
    }
  } catch (e) {
    window.$notify(apiError(e), 'error')
  } finally {
    cleaning.value = false
  }
}

const filters = ref<{ file: string; level: string | null; keyword: string }>({
  file: 'app.log',
  level: null,
  keyword: ''
})
const fileOptions = computed(() => {
  const options = files.value.map(file => ({ label: `${file.name} (${file.size_display})`, value: file.name }))
  if (!options.some(option => option.value === filters.value.file)) {
    options.unshift({ label: filters.value.file, value: filters.value.file })
  }
  return options
})

const fileActions = [
  { label: '下载当前文件', key: 'download', icon: Download },
  { type: 'divider' as const },
  { label: '清空当前文件', key: 'clear', icon: Trash2, tone: 'error' as const },
  { label: '批量清理', key: 'cleanup', icon: Archive, tone: 'error' as const },
]

const levelOptions = [
  { label: 'DEBUG', value: 'DEBUG' },
  { label: 'INFO', value: 'INFO' },
  { label: 'WARNING', value: 'WARNING' },
  { label: 'ERROR', value: 'ERROR' },
  { label: 'CRITICAL', value: 'CRITICAL' }
]

const buildQuery = (): LogQuery => ({
  file: filters.value.file,
  level: filters.value.level || undefined,
  keyword: filters.value.keyword.trim() || undefined,
})

function updateKeyword(value: string) {
  filters.value.keyword = value
  if (!value && activeQuery.value?.keyword) void loadLogs()
}

const loadFiles = async () => {
  try {
    const res = await logsApi.getFiles()
    files.value = res.data ?? []
  } catch (e) {
    console.error('Failed to load log files:', e)
  }
}

const loadLogs = async (query = buildQuery(), quiet = false) => {
  const previous = activeQuery.value
  const id = ++requestId
  if (!previous || previous.file !== query.file || previous.level !== query.level || previous.keyword !== query.keyword) {
    logs.value = []
    total.value = 0
    hasMore.value = false
  }
  activeQuery.value = query
  loading.value = !quiet
  loadingMore.value = false
  if (!quiet) loadError.value = ''
  try {
    const res = await logsApi.getLogs({ ...query, lines: PAGE_SIZE, offset: 0 })
    if (id !== requestId || (quiet && (!autoRefresh.value || !canRefreshLatest()))) return
    logs.value = res.data?.logs ?? []
    total.value = res.data?.total ?? logs.value.length
    hasMore.value = !!res.data?.has_more
    loadError.value = ''
    if (!quiet && logViewport.value) logViewport.value.scrollTop = 0
  } catch (e) {
    if (id === requestId && !quiet) {
      loadError.value = '加载日志失败'
      window.$notify(apiError(e), 'error')
    }
  } finally {
    if (id === requestId) loading.value = false
  }
}

const loadMore = async () => {
  const query = activeQuery.value
  if (!query || !hasMore.value || loading.value || loadingMore.value) return
  const id = ++requestId
  loadingMore.value = true
  try {
    const res = await logsApi.getLogs({ ...query, lines: PAGE_SIZE, offset: logs.value.length })
    if (id !== requestId) return
    logs.value = [...logs.value, ...(res.data?.logs ?? [])]
    total.value = res.data?.total ?? logs.value.length
    hasMore.value = !!res.data?.has_more
  } catch (e) {
    if (id === requestId) window.$notify(apiError(e), 'error')
  } finally {
    if (id === requestId) loadingMore.value = false
  }
}

function handleFileAction(key: string | number) {
  if (key === 'download') void downloadFile(filters.value.file)
  else if (key === 'clear') clearTarget.value = filters.value.file
  else if (key === 'cleanup') showCleanup.value = true
}

async function downloadFile(filename: string) {
  try {
    const response = await fetch(logsApi.download(filename), { headers: { Authorization: `Bearer ${getToken()}` } })
    if (!response.ok) throw new Error('下载失败')
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch {
    window.$notify('下载失败', 'error')
  }
}

const clearFile = async () => {
  const filename = clearTarget.value
  if (!filename || clearing.value) return
  clearing.value = true
  try {
    await logsApi.clear(filename)
    clearTarget.value = null
    window.$notify('日志已清空', 'success')
    await Promise.all([loadFiles(), loadLogs()])
  } catch (e) {
    window.$notify(apiError(e), 'error')
  } finally {
    clearing.value = false
  }
}

watch([() => filters.value.file, () => filters.value.level], () => { void loadLogs() })

function canRefreshLatest() {
  const viewport = logViewport.value
  return !!viewport && !document.hidden && !showCleanup.value && !clearTarget.value &&
    viewport.scrollTop <= 4 && !viewport.querySelector('details[open]')
}

async function refreshLatest() {
  const query = activeQuery.value
  // Do not jump back to newest while older rows or context are being read.
  if (!query || polling || loading.value || loadingMore.value || !canRefreshLatest()) return
  polling = true
  try {
    await loadLogs(query, true)
  } finally {
    polling = false
  }
}

watch(autoRefresh, (val) => {
  if (val) {
    timer = window.setInterval(refreshLatest, 5000)
  } else if (timer !== null) {
    clearInterval(timer)
    timer = null
  }
})

function refresh() {
  void Promise.all([loadFiles(), loadLogs()])
}

onMounted(refresh)

onUnmounted(() => {
  requestId++
  if (timer !== null) clearInterval(timer)
})

defineExpose({ refresh })
</script>

<style scoped>
.cleanup-body {
  display: flex;
  flex-direction: column;
  gap: var(--s3);
}

.cleanup-field {
  display: flex;
  flex-direction: column;
  gap: var(--s2);
}

.cleanup-label {
  color: var(--ink);
  font-size: var(--fn-sm);
  font-weight: var(--weight-medium);
}

.cleanup-impact {
  color: var(--ink-strong);
  font-size: var(--fn-sm);
  line-height: var(--leading-loose);
}

.cleanup-impact strong {
  color: var(--bad);
  font-weight: var(--weight-semibold);
  font-variant-numeric: tabular-nums;
}

.cleanup-note {
  color: var(--ink-faint);
  font-size: var(--fn-xs);
  line-height: var(--leading-loose);
}

.system-logs { min-width: 0; container: system-logs / inline-size; }

.log-toolbar {
  display: grid;
  grid-template: 'file level search actions' / minmax(130px, 198px) minmax(102px, 120px) minmax(126px, 1fr) auto;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.log-toolbar > * { min-width: 0; }
.log-file-filter { grid-area: file; }
.log-level-filter { grid-area: level; }
.log-search { grid-area: search; padding-inline-end: 3px; }
.log-file-actions { grid-area: actions; justify-self: end; }
.log-menu-button.ui-btn { width: 34px; padding-inline: 0; }

.log-panel {
  --log-tracks: 140px 66px minmax(88px, 17%) minmax(0, 1fr);
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface-raised);
}

.log-viewport {
  max-height: min(62dvh, 620px);
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}
.log-viewport:focus-visible { outline-offset: -2px; }

.log-columns,
.log-entry {
  display: grid;
  grid-template-columns: var(--log-tracks);
  align-items: baseline;
  gap: 4px 10px;
  padding-inline: 12px;
}
.log-columns {
  position: sticky;
  inset-block-start: 0;
  z-index: 1;
  padding-block: 7px;
  padding-inline-start: 14px;
  border-bottom: 1px solid var(--line-faint);
  background: var(--surface-inset);
  color: var(--ink-muted);
  font-size: var(--fn-xs);
  font-weight: var(--weight-semibold);
}
.log-list { margin: 0; padding: 0; list-style: none; }
.log-entry {
  --level-color: var(--ink-muted);
  --level-bg: var(--surface-inset);
  grid-template-areas: 'time level source body';
  padding-block: 6px;
  border-inline-start: 2px solid transparent;
  color: var(--ink-strong);
  font-size: var(--fn-sm);
  line-height: 1.55;
}
.log-entry + .log-entry { border-top: 1px solid var(--line-faint); }
.log-entry:hover, .log-entry:focus-within { background: var(--surface-hover); }
.log-entry[data-level='DEBUG'] { --level-color: var(--info); --level-bg: var(--info-wash); }
.log-entry[data-level='WARNING'] { --level-color: var(--warn); --level-bg: var(--warn-wash); border-inline-start-color: var(--warn); }
.log-entry:is([data-level='ERROR'], [data-level='CRITICAL']) { --level-color: var(--bad); --level-bg: var(--bad-wash); border-inline-start-color: var(--bad); }

.log-time, .log-source, .log-level {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.log-time { grid-area: time; color: var(--ink-muted); font-family: var(--font-mono); font-size: 11px; font-variant-numeric: tabular-nums; }
.log-level {
  grid-area: level;
  justify-self: start;
  max-width: 100%;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--level-bg);
  color: var(--level-color);
  font-size: 10px;
  font-weight: var(--weight-semibold);
  line-height: 1.6;
}
.log-source { grid-area: source; color: var(--ink-muted); font-family: var(--font-mono); font-size: 11px; }
.log-body { grid-area: body; min-width: 0; }
.log-message { white-space: pre-wrap; overflow-wrap: anywhere; }
.log-details { margin-top: 3px; }
.log-details summary {
  width: fit-content;
  max-width: 100%;
  padding: 2px 3px;
  border-radius: 4px;
  color: var(--ink-muted);
  font-size: var(--fn-xs);
  cursor: pointer;
}
.log-details summary:hover, .log-details[open] summary { color: var(--signal-deep); }
.log-details pre {
  max-height: 240px;
  margin: 4px 0 0;
  overflow: auto;
  padding: 7px 9px;
  border: 1px solid var(--line-faint);
  border-radius: var(--r-sm);
  background: var(--surface-inset);
  font: 11px/1.6 var(--font-mono);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.log-empty { margin: 0; padding: 26px 12px; color: var(--ink-muted); font-size: var(--fn-sm); text-align: center; }
.log-status {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 4px 10px;
  min-height: 34px;
  padding: 4px 11px;
  border-top: 1px solid var(--line-faint);
  background: var(--surface-inset);
}
.log-status-count { color: var(--ink-muted); font-size: var(--fn-xs); font-variant-numeric: tabular-nums; }

@container system-logs (max-width: 640px) {
  .log-columns { display: none; }
  .log-entry { grid-template: 'time level source' auto 'body body body' auto / 132px auto minmax(0, 1fr); padding-block: 7px; }
}
@container system-logs (max-width: 500px) {
  .log-toolbar { grid-template: 'file level level' auto 'search search actions' auto / minmax(0, 1fr) 68px 36px; }
  .log-toolbar :deep(.ui-select__field), .log-search, .log-menu-button.ui-btn { min-height: 36px; }
  .log-search :deep(input) { font-size: 16px; }
  .log-menu-button.ui-btn { width: 36px; }
  .log-entry { grid-template: 'time level' auto 'source source' auto 'body body' auto / minmax(0, 1fr) auto; gap: 2px 8px; padding-inline: 9px; }
  .log-entry .log-level { justify-self: end; }
  .log-source { font-size: 10px; }
}
</style>
