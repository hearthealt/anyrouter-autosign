<!--
  DataGrid —— 替代 n-data-table。

  列定义 API 刻意和 Naive 保持一致，让 5 处调用点的 columns 几乎原样保留：
    title / key / width / minWidth / align
    render(row, index)      返回 VNode 或字符串
    type: 'selection'       选择列
    sorter: 'default'       + sortOrder（受控远程排序）
    ellipsis: { tooltip }   截断并用 tooltip 显示全文

  视觉上按"分区艺术指导"的数据页标准做：等宽数字、极细分隔、
  行悬停时左缘亮起一条 signal 色，动效只做确认反馈不做装饰。
-->
<template>
  <div ref="grid" class="grid" :class="[`grid--${size}`, { 'is-loading': loading }]" :aria-busy="loading">
    <div v-if="compactLayout && compactTitle">
      <div v-if="hasSelection || sortChoices.length > 1" class="grid__compact-tools">
        <UiCheckbox v-if="hasSelection" size="small" :checked="allChecked" :indeterminate="someChecked" :disabled="!data.length" @update:checked="toggleAll">
          全选本页
        </UiCheckbox>
        <UiSelect v-if="sortChoices.length > 1" class="grid__compact-sort" size="small" :value="currentSort" :options="sortChoices" aria-label="记录排序" @update:value="selectSort" />
      </div>
      <ul v-if="data.length" class="grid__records">
        <li v-for="(row, index) in data" :key="keyOf(row, index)" class="grid-record"
          :class="[rowClassName?.(row, index), { 'is-checked': isChecked(keyOf(row, index)) }]">
          <div class="grid-record__head">
            <UiCheckbox v-if="hasSelection" class="grid-record__check" size="small" :checked="isChecked(keyOf(row, index))"
              @update:checked="value => toggleRow(keyOf(row, index), value)">
              <span class="grid__sr-only">选择第 {{ index + 1 }} 条记录</span>
            </UiCheckbox>
            <div class="grid-record__title"><RenderCell :node="cell(compactTitle, row, index)" /></div>
            <button v-if="compactDetails.length" type="button" class="grid-record__more"
              :aria-expanded="expandedKey === keyOf(row, index)"
              :aria-label="expandedKey === keyOf(row, index) ? '收起记录详情' : '展开记录详情'"
              @click="toggleDetails(keyOf(row, index))">
              <ChevronDown :size="16" aria-hidden="true" />
            </button>
          </div>
          <dl v-if="compactPreview.length" class="grid-record__preview">
            <div v-for="col in compactPreview" :key="col.key" class="grid-record__fact">
              <dt>{{ col.title }}</dt>
              <dd><RenderCell :node="cell(col, row, index)" /></dd>
            </div>
          </dl>
          <dl v-if="expandedKey === keyOf(row, index)" class="grid-record__details">
            <div v-for="col in compactDetails" :key="col.key || col.title" class="grid-record__fact">
              <dt>{{ col.title }}</dt>
              <dd><RenderCell :node="cell(col, row, index)" /></dd>
            </div>
          </dl>
          <div v-if="compactActions" class="grid-record__actions"><RenderCell :node="cell(compactActions, row, index)" /></div>
        </li>
      </ul>
      <ul v-else-if="loading" class="grid__records" aria-hidden="true">
        <li v-for="n in skeletonRows" :key="n" class="grid-record grid-record--skeleton">
          <UiSkeleton text width="48%" /><UiSkeleton text width="70%" />
        </li>
      </ul>
    </div>
    <div v-else class="grid__scroll">
      <table class="grid__table" :style="{ minWidth: scrollX ? `${scrollX}px` : undefined }">
        <colgroup>
          <col v-for="(col, i) in normalized" :key="`c-${i}`" :style="colStyle(col)" />
        </colgroup>

        <thead class="grid__head">
          <tr>
            <th
              v-for="(col, i) in normalized"
              :key="`h-${i}`"
              :class="['grid__th', col.align && `is-${col.align}`, {
                'is-sortable': !!col.sorter,
                'is-sorted': !!col.sortOrder,
                'is-selection': col.type === 'selection',
              }]"
              :aria-sort="ariaSort(col)"
              @click="col.sorter && toggleSort(col)"
            >
              <UiCheckbox
                v-if="col.type === 'selection'"
                size="small"
                :checked="allChecked"
                :indeterminate="someChecked"
                :disabled="!data.length"
                @update:checked="toggleAll"
              />
              <template v-else>
                <span class="grid__th-label">{{ col.title }}</span>
                <span v-if="col.sorter" class="grid__sort" aria-hidden="true">
                  <ChevronUp v-if="col.sortOrder === 'ascend'" :size="12" />
                  <ChevronDown v-else-if="col.sortOrder === 'descend'" :size="12" />
                  <ChevronsUpDown v-else :size="12" class="grid__sort-idle" />
                </span>
              </template>
            </th>
          </tr>
        </thead>

        <tbody class="grid__body">
          <!-- 加载时用骨架行而不是遮罩转圈：布局不跳，也能看出会有几行 -->
          <template v-if="loading && !data.length">
            <tr v-for="n in skeletonRows" :key="`sk-${n}`" class="grid__row is-skeleton">
              <td v-for="i in normalized.length" :key="`sk-${n}-${i}`" class="grid__td">
                <UiSkeleton text :width="i === 1 ? '60%' : '80%'" />
              </td>
            </tr>
          </template>

          <tr
            v-for="(row, index) in data"
            :key="keyOf(row, index)"
            :class="['grid__row', rowClassName?.(row, index), {
              'is-checked': isChecked(keyOf(row, index)),
            }]"
          >
            <td
              v-for="(col, i) in normalized"
              :key="`${keyOf(row, index)}-${i}`"
              :class="['grid__td', col.align && `is-${col.align}`, {
                'is-selection': col.type === 'selection',
                'is-ellipsis': !!col.ellipsis,
              }]"
            >
              <UiCheckbox
                v-if="col.type === 'selection'"
                size="small"
                :checked="isChecked(keyOf(row, index))"
                @update:checked="value => toggleRow(keyOf(row, index), value)"
              />

              <UiTooltip v-else-if="col.ellipsis" :content="plainText(col, row, index)" :disabled="!ellipsisTooltip(col)" placement="top">
                <span class="grid__clip"><RenderCell :node="cell(col, row, index)" /></span>
              </UiTooltip>

              <RenderCell v-else :node="cell(col, row, index)" />
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="!loading && !data.length" class="grid__empty">
      <slot name="empty">
        <p class="grid__empty-title">暂无数据</p>
        <p class="grid__empty-desc">调整筛选条件后重试</p>
      </slot>
    </div>

    <!-- 已有数据时的刷新：顶部一条进度轨，不遮挡内容 -->
    <span v-if="loading && data.length" class="grid__refresh" aria-hidden="true" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, type VNodeChild } from 'vue'
import { ChevronDown, ChevronsUpDown, ChevronUp } from 'lucide-vue-next'
import RenderCell from './RenderCell'
import UiCheckbox from './UiCheckbox.vue'
import UiSkeleton from './UiSkeleton.vue'
import UiSelect from './UiSelect.vue'
import UiTooltip from './UiTooltip.vue'

export type SortOrder = false | 'ascend' | 'descend'

export interface GridColumn<T = any> {
  title?: string
  key?: string
  type?: 'selection'
  width?: number | string
  minWidth?: number | string
  align?: 'left' | 'center' | 'right'
  sorter?: 'default' | boolean
  sortOrder?: SortOrder
  ellipsis?: boolean | { tooltip?: boolean }
  render?: (row: T, index: number) => VNodeChild
}

export interface GridSortState {
  columnKey: string
  order: SortOrder
}

/**
 * 列定义数组。对齐 Naive 的 `DataTableColumns<T>` 语义 ——
 * 那个类型名本身就是数组，调用点写 `computed<GridColumns<Account>>(...)` 才成立。
 */
export type GridColumns<T = any> = GridColumn<T>[]

interface GridCompactOptions {
  title: string
  preview?: string[]
  actions?: string
  maxWidth?: number
}

const COMPACT_WIDTH = 760
const props = withDefaults(defineProps<{
  columns?: GridColumn[]
  data?: any[]
  rowKey?: (row: any) => string | number
  checkedRowKeys?: Array<string | number>
  loading?: boolean
  size?: 'small' | 'medium'
  scrollX?: number
  compact?: GridCompactOptions
  rowClassName?: (row: any, index: number) => string | undefined
  skeletonRows?: number
}>(), {
  columns: () => [],
  data: () => [],
  checkedRowKeys: () => [],
  size: 'small',
  skeletonRows: 6,
})

const emit = defineEmits<{
  'update:sorter': [sorter: GridSortState | null]
  'update:checkedRowKeys': [keys: Array<string | number>]
}>()

const grid = ref<HTMLElement | null>(null)
const compactLayout = ref(false)
const expandedKey = ref<string | number | null>(null)
let observer: ResizeObserver | undefined

const normalized = computed(() => props.columns.filter(Boolean))
const hasSelection = computed(() => normalized.value.some(col => col.type === 'selection'))
const compactTitle = computed(() => props.compact && normalized.value.find(col => col.key === props.compact?.title))
const compactActions = computed(() => props.compact?.actions ? normalized.value.find(col => col.key === props.compact?.actions) : undefined)
const compactPreview = computed(() => (props.compact?.preview ?? []).flatMap(key => {
  const col = normalized.value.find(candidate => candidate.key === key)
  return col ? [col] : []
}))
const compactDetails = computed(() => normalized.value.filter(col =>
  col.type !== 'selection' && col !== compactTitle.value && col !== compactActions.value && !compactPreview.value.includes(col),
))

function measureWidth() {
  const width = grid.value?.clientWidth ?? 0
  if (width > 0) compactLayout.value = width <= (props.compact?.maxWidth ?? COMPACT_WIDTH)
}

onMounted(() => {
  if (!props.compact || !grid.value) return
  measureWidth()
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measureWidth)
    observer.observe(grid.value)
  } else {
    window.addEventListener('resize', measureWidth)
  }
})
onBeforeUnmount(() => {
  observer?.disconnect()
  if (props.compact && !observer) window.removeEventListener('resize', measureWidth)
})

function toggleDetails(key: string | number) {
  expandedKey.value = expandedKey.value === key ? null : key
}

function colStyle(col: GridColumn) {
  const width = col.width ?? col.minWidth
  if (width === undefined) return undefined
  const value = typeof width === 'number' ? `${width}px` : width
  // fixed table layout 只读取 col 的 width；scrollX 负责提供整表最小宽度，
  // 因此 minWidth 也必须转换为 width，长文本才不会反向撑开列。
  return { width: value }
}

function ellipsisTooltip(col: GridColumn): boolean {
  return typeof col.ellipsis === 'object' ? col.ellipsis.tooltip !== false : true
}

function keyOf(row: any, index: number): string | number {
  return props.rowKey ? props.rowKey(row) : (row?.id ?? index)
}

function cell(col: GridColumn, row: any, index: number): VNodeChild {
  if (col.render) return col.render(row, index)
  return col.key ? (row?.[col.key] ?? '-') : ''
}

/** ellipsis 的 tooltip 需要纯文本；VNode 列递归提取 children，提取不到时退回字段原值。 */
function plainValue(value: unknown): string {
  if (value === undefined || value === null) return ''
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return String(value)
  if (typeof value === 'object') {
    const record = value as Record<string, unknown>
    for (const key of ['base_url', 'name', 'label', 'username', 'message']) {
      const candidate = record[key]
      if (typeof candidate === 'string' || typeof candidate === 'number') return String(candidate)
    }
    try { return JSON.stringify(value) } catch { return '' }
  }
  return String(value)
}

function vnodeText(value: unknown): string {
  if (value === undefined || value === null || typeof value === 'boolean') return ''
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  if (typeof value === 'function') return vnodeText((value as () => unknown)())
  if (Array.isArray(value)) return value.map(vnodeText).filter(Boolean).join(' ')
  if (typeof value === 'object') {
    const record = value as Record<string, unknown>
    if ('children' in record) return vnodeText(record.children)
    if (typeof record.default === 'function') return vnodeText(record.default)
  }
  return ''
}

function plainText(col: GridColumn, row: any, index: number): string {
  const renderedText = vnodeText(col.render?.(row, index)).replace(/\s+/g, ' ').trim()
  if (renderedText) return renderedText
  return col.key ? plainValue(row?.[col.key]) : ''
}

/* ── 排序 */

function ariaSort(col: GridColumn): 'ascending' | 'descending' | 'none' | undefined {
  if (!col.sorter) return undefined
  if (col.sortOrder === 'ascend') return 'ascending'
  if (col.sortOrder === 'descend') return 'descending'
  return 'none'
}

/** 三态循环：无 → 升 → 降 → 无。和 Naive 的默认行为一致。 */
function toggleSort(col: GridColumn) {
  if (!col.key) return
  const next: SortOrder = col.sortOrder === 'ascend' ? 'descend' : col.sortOrder === 'descend' ? false : 'ascend'
  emit('update:sorter', next ? { columnKey: col.key, order: next } : null)
}

const sortChoices = computed(() => [
  { value: 'default', label: '默认排序', state: null },
  ...normalized.value.flatMap(col => {
    if (!col.sorter || !col.key) return []
    const key = col.key
    return (['ascend', 'descend'] as const).map(order => ({
      value: `${key}:${order}`,
      label: `${col.title || key} · ${order === 'ascend' ? '升序' : '降序'}`,
      state: { columnKey: key, order },
    }))
  }),
])

const currentSort = computed(() => {
  const col = normalized.value.find(option => option.key && option.sorter && option.sortOrder)
  return col ? `${col.key}:${col.sortOrder}` : 'default'
})

function selectSort(value: unknown) {
  const choice = sortChoices.value.find(option => option.value === value)
  if (choice) emit('update:sorter', choice.state)
}

/* ── 选择 */

const checkedSet = computed(() => new Set(props.checkedRowKeys))

function isChecked(key: string | number) {
  return checkedSet.value.has(key)
}

const allKeys = computed(() => props.data.map((row, index) => keyOf(row, index)))

const allChecked = computed(() => allKeys.value.length > 0 && allKeys.value.every(k => checkedSet.value.has(k)))

const someChecked = computed(
  () => !allChecked.value && allKeys.value.some(k => checkedSet.value.has(k)),
)

function toggleRow(key: string | number, checked: boolean) {
  const next = new Set(props.checkedRowKeys)
  checked ? next.add(key) : next.delete(key)
  emit('update:checkedRowKeys', Array.from(next))
}

/** 全选只影响当前页：跨页保留其他页已勾选的行。 */
function toggleAll(checked: boolean) {
  const next = new Set(props.checkedRowKeys)
  for (const key of allKeys.value) checked ? next.add(key) : next.delete(key)
  emit('update:checkedRowKeys', Array.from(next))
}
</script>

<style scoped>
.grid {
  position: relative;
  min-width: 0;
  border: 1px solid var(--line-faint);
  border-radius: var(--r-md);
  background: var(--surface-raised);
  overflow: hidden;
}

.grid__scroll {
  overflow-x: auto;
  overscroll-behavior-x: contain;
}

.grid__table {
  width: 100%;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  /* 数据表全域等宽数字：纵向对比数值的前提 */
  font-variant-numeric: tabular-nums;
}

/* ── 表头 */

.grid__head {
  position: sticky;
  top: 0;
  z-index: 2;
}

.grid__th {
  position: relative;
  padding: 0 var(--s3);
  height: 34px;
  border-bottom: 1px solid var(--line-faint);
  background: var(--surface-inset);
  color: var(--ink-faint);
  font-size: var(--fn-2xs);
  font-weight: var(--weight-semibold);
  letter-spacing: var(--track-caps);
  text-transform: uppercase;
  text-align: left;
  white-space: nowrap;
  user-select: none;
}

.grid__th.is-center { text-align: center; }
.grid__th.is-right { text-align: right; }

.grid__th.is-selection {
  width: 40px;
  padding-inline: var(--s3);
}

.grid__th.is-sortable { cursor: pointer; }
.grid__th.is-sortable:hover { color: var(--ink); }
.grid__th.is-sorted { color: var(--signal-deep); }

.grid__th-label { vertical-align: middle; }

.grid__sort {
  display: inline-flex;
  align-items: center;
  margin-left: 3px;
  vertical-align: middle;
}

.grid__sort-idle { opacity: 0; transition: opacity 0.14s ease; }
.grid__th.is-sortable:hover .grid__sort-idle { opacity: 0.5; }

/* ── 行 */

.grid__row { position: relative; }

.grid__td {
  position: relative;
  padding: 0 var(--s3);
  height: 40px;
  border-bottom: 1px solid var(--line-faint);
  color: var(--ink-strong);
  font-size: var(--fn-sm);
  vertical-align: middle;
}

.grid--medium .grid__td { height: 48px; }

.grid__td.is-center { text-align: center; }
.grid__td.is-right { text-align: right; }
.grid__td.is-selection { width: 40px; }

.grid__body tr:last-child .grid__td { border-bottom: 0; }

/* 悬停：底色提亮 + 左缘 signal 色竖条。竖条用第一个 td 的伪元素画 */
.grid__row:hover .grid__td { background: var(--surface-hover); }

.grid__row .grid__td:first-child::before {
  content: "";
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 2px;
  background: var(--signal);
  transform: scaleY(0);
  transform-origin: center;
  transition: transform 0.16s cubic-bezier(0.2, 0.9, 0.3, 1);
}

.grid__row:hover .grid__td:first-child::before,
.grid__row.is-checked .grid__td:first-child::before {
  transform: scaleY(1);
}

.grid__row.is-checked .grid__td { background: var(--signal-wash); }

.grid__row.is-skeleton .grid__td { background: transparent; }

.grid__clip {
  display: block;
  width: 100%;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.grid__td.is-ellipsis { max-width: 0; overflow: hidden; }
.grid__td.is-ellipsis :deep(.ui-tip__anchor) { display: flex; width: 100%; min-width: 0; }
.grid__td.is-ellipsis :deep(.ui-tip__anchor > *) { display: block; min-width: 0; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* ── 空态与刷新 */

.grid__empty {
  display: grid;
  justify-items: center;
  gap: 4px;
  padding: var(--s16) var(--s5);
  text-align: center;
}

.grid__empty-title {
  color: var(--ink-strong);
  font-size: var(--fn-md);
  font-weight: var(--weight-semibold);
}

.grid__empty-desc {
  color: var(--ink-muted);
  font-size: var(--fn-sm);
}

/* 刷新指示：顶缘一条来回扫描的 signal 色轨 */
.grid__refresh {
  position: absolute;
  top: 0;
  left: 0;
  height: 2px;
  width: 32%;
  background: linear-gradient(90deg, transparent, var(--signal), transparent);
  animation: grid-scan 1.1s ease-in-out infinite;
  z-index: 3;
}

@keyframes grid-scan {
  0% { transform: translateX(-100%); }
  100% { transform: translateX(412%); }
}
/* Use the list's width rather than guessing the device from its screen size. */
.grid__compact-tools { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 6px 12px; padding: 7px 12px; border-bottom: 1px solid var(--line-faint); background: var(--surface-inset); }
.grid__compact-sort { width: min(100%, 154px); margin-inline-start: auto; }
.grid__compact-sort :deep(.ui-select__field) { min-height: 34px; }
.grid__records { display: grid; margin: 0; padding: 0; list-style: none; }
.grid-record { min-width: 0; padding: 8px 12px 9px; }
.grid-record + .grid-record { border-top: 1px solid var(--line-faint); }
.grid-record.is-checked { background: var(--signal-wash); }
.grid-record--skeleton { display: grid; gap: 7px; min-height: 62px; }
.grid-record__head { display: flex; align-items: center; min-height: 36px; gap: 8px; }
.grid-record__check { flex: none; padding-block: 8px; }
.grid-record__title { flex: 1; min-width: 0; overflow-wrap: anywhere; color: var(--ink-max); font-weight: 630; }
.grid-record__more { display: grid; flex: none; place-items: center; width: 42px; height: 42px; margin-inline-end: -3px; border: 0; border-radius: 6px; background: transparent; color: var(--ink-muted); }
.grid-record__more:hover, .grid-record__more[aria-expanded='true'] { color: var(--signal-deep); background: var(--surface-hover); }
.grid-record__more[aria-expanded='true'] svg { transform: rotate(180deg); }
.grid-record__preview { display: flex; flex-wrap: wrap; align-items: start; gap: 4px 16px; margin: 5px 0 0; }
.grid-record__fact { display: flex; align-items: baseline; gap: 6px; min-width: 0; max-width: 100%; font-size: var(--fn-xs); }
.grid-record__fact dt { flex: none; color: var(--ink-muted); white-space: nowrap; }
.grid-record__fact dd { min-width: 0; margin: 0; overflow-wrap: anywhere; color: var(--ink-strong); }
.grid-record__fact :deep(.external-link .link-text) { white-space: normal; overflow-wrap: anywhere; }
.grid-record__details { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 5px 12px; margin: 8px 0 0; padding-block: 8px 2px; border-top: 1px solid var(--line-faint); }
.grid-record__details .grid-record__fact { display: contents; }
.grid-record__actions { display: flex; justify-content: flex-end; margin-top: 6px; }
.grid-record__actions :deep(.actions), .grid-record__actions :deep(.row-actions) { flex-wrap: wrap; }
.grid-record__actions :deep(.ui-btn) { min-width: 36px; min-height: 36px; }
.grid__sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
</style>
