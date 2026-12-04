<!--
  UiDateRange —— 替代 n-date-picker type="daterange"（SignLogs / Statistics / AuditLogs 三处）。

  值格式与 Naive 一致：[起始毫秒, 结束毫秒] | null。
  取用户的本地日历日（00:00:00 至 23:59:59.999）。接口日期请用本地格式化，不要转成 UTC。

  双月并排 + 左侧快捷区间。范围内的日期用 signal 色淡底连成一条，
  端点实心 —— 一眼能看出选了多长一段。
-->
<template>
  <div
    v-bind="rootAttrs"
    class="dr"
    :class="[{ 'is-disabled': disabled }, rootAttrs.class]"
    :style="rootAttrs.style"
  >
    <div ref="anchor" class="dr__field" :class="`dr__field--${size}`">
      <button
        type="button"
        ref="triggerButton"
        class="dr__trigger"
        :disabled="disabled"
        :aria-expanded="open"
        aria-haspopup="dialog"
        :aria-label="ariaLabel ? (value ? `${ariaLabel}：${label}` : ariaLabel) : undefined"
        :title="value ? label : undefined"
        @click="toggle"
      >
        <CalendarDays :size="14" class="dr__icon" aria-hidden="true" />
        <span v-if="value" class="dr__text tabular">{{ label }}</span>
        <span v-else class="dr__placeholder">{{ placeholder }}</span>
      </button>
      <button
        v-if="clearable && value && !disabled"
        class="dr__clear"
        type="button"
        aria-label="清空日期"
        @click="clear"
      >
        <X :size="12" />
      </button>
    </div>

    <Teleport to="body">
      <Transition name="ui-layer">
        <div
          v-if="open"
          ref="layer"
          class="dr__layer"
          role="dialog"
          :aria-label="ariaLabel || placeholder"
          @keydown="onLayerKeydown"
          :style="{ top: `${position.top}px`, left: `${position.left}px`, maxHeight: position.maxHeight ? `${position.maxHeight}px` : undefined, visibility: positioned ? undefined : 'hidden' }"
        >
          <aside class="dr__presets">
            <button
              v-for="preset in presets"
              :key="preset.label"
              class="dr__preset"
              type="button"
              @click="applyPreset(preset)"
            >{{ preset.label }}</button>
          </aside>

          <div class="dr__cals">
            <header class="dr__nav">
              <UiButton size="tiny" quaternary aria-label="上一月" @click="shiftMonth(-1)">
                <template #icon><ChevronLeft :size="14" /></template>
              </UiButton>
              <span class="dr__nav-label tabular">{{ viewYear }} 年 {{ viewMonth + 1 }} 月</span>
              <span class="dr__nav-label dr__next-month tabular">{{ nextView.year }} 年 {{ nextView.month + 1 }} 月</span>
              <UiButton size="tiny" quaternary aria-label="下一月" @click="shiftMonth(1)">
                <template #icon><ChevronRight :size="14" /></template>
              </UiButton>
            </header>

            <div class="dr__grids">
              <table v-for="(month, mi) in [{ year: viewYear, month: viewMonth }, nextView]" :key="mi" class="dr__grid" :class="{ 'dr__next-month': mi === 1 }" :aria-label="`${month.year} 年 ${month.month + 1} 月`">
                <thead>
                  <tr>
                    <th v-for="d in WEEKDAYS" :key="d" class="dr__wd">{{ d }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(week, wi) in monthMatrix(month.year, month.month)" :key="wi">
                    <td v-for="(day, di) in week" :key="di" class="dr__cell">
                      <button
                        v-if="day"
                        :class="['dr__day', {
                          'is-start': isStart(day),
                          'is-end': isEnd(day),
                          'is-inside': isInside(day),
                          'is-today': isToday(day),
                          'is-outside': day.getMonth() !== month.month,
                        }]"
                        type="button"
                        :aria-label="fmt(day.getTime())"
                        :aria-current="isToday(day) ? 'date' : undefined"
                        @click="pick(day)"
                        @mouseenter="hover = day.getTime()"
                      >{{ day.getDate() }}</button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, useAttrs, watch } from 'vue'
import { CalendarDays, ChevronLeft, ChevronRight, X } from 'lucide-vue-next'
import UiButton from './UiButton.vue'
import { useAnchoredLayer } from './useAnchoredLayer'
import { exitLayerOnTab, useEscapeKey, useOutsidePointer } from './useOverlay'

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']

const props = withDefaults(defineProps<{
  value?: [number, number] | null
  size?: 'tiny' | 'small' | 'medium'
  ariaLabel?: string
  placeholder?: string
  clearable?: boolean
  disabled?: boolean
}>(), {
  size: 'small',
  placeholder: '选择日期范围',
  clearable: true,
})

const emit = defineEmits<{ 'update:value': [value: [number, number] | null] }>()

defineOptions({ inheritAttrs: false })
const attrs = useAttrs()
const rootAttrs = computed(() => ({ class: attrs.class, style: attrs.style as import('vue').StyleValue }))

const anchor = ref<HTMLElement | null>(null)
const triggerButton = ref<HTMLButtonElement | null>(null)
const layer = ref<HTMLElement | null>(null)
const open = ref(false)
/** 只选了起点、等待第二次点击时的悬停预览 */
const pendingStart = ref<number | null>(null)
const hover = ref<number | null>(null)

const today = ref(startOfDay(new Date()))
const viewYear = ref(today.value.getFullYear())
const viewMonth = ref(today.value.getMonth())

const { position, positioned, track, untrack, update } = useAnchoredLayer(anchor, layer, {
  placement: 'bottom-start',
  offset: 6,
  limitHeight: true,
})

useEscapeKey(open, () => close(true))
useOutsidePointer(open, [anchor, layer], () => close())

watch([positioned, open], ([ready, expanded]) => {
  if (ready && expanded) layer.value?.querySelector<HTMLElement>('.dr__preset')?.focus({ preventScroll: true })
}, { flush: 'post' })

function onLayerKeydown(event: KeyboardEvent) {
  if (layer.value) exitLayerOnTab(event, layer.value, () => close(true))
}

/* ── 日期工具 */

function startOfDay(date: Date): Date {
  const d = new Date(date)
  d.setHours(0, 0, 0, 0)
  return d
}

function endOfDayMs(date: Date): number {
  const d = new Date(date)
  d.setHours(23, 59, 59, 999)
  return d.getTime()
}

function fmt(ms: number): string {
  const d = new Date(ms)
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${m}-${day}`
}

const label = computed(() => {
  if (!props.value) return ''
  const [start, end] = props.value.map(fmt)
  return start === end ? start : `${start} – ${end}`
})

const nextView = computed(() => {
  const month = viewMonth.value + 1
  return month > 11 ? { year: viewYear.value + 1, month: 0 } : { year: viewYear.value, month }
})

/**
 * 生成 6×7 的日期矩阵，周一起始。
 * 首尾补上相邻月份的日期（用 is-outside 淡化），避免格子空缺造成的视觉断裂。
 */
function monthMatrix(year: number, month: number): Array<Array<Date | null>> {
  const first = new Date(year, month, 1)
  // JS 的 getDay() 周日是 0，这里换成周一为 0
  const lead = (first.getDay() + 6) % 7
  const start = new Date(year, month, 1 - lead)

  const weeks: Array<Array<Date | null>> = []
  const cursor = new Date(start)
  for (let w = 0; w < 6; w++) {
    const week: Array<Date | null> = []
    for (let d = 0; d < 7; d++) {
      week.push(new Date(cursor))
      cursor.setDate(cursor.getDate() + 1)
    }
    weeks.push(week)
  }
  return weeks
}

/* ── 选区状态 */

const range = computed<[number, number] | null>(() => {
  if (pendingStart.value !== null) {
    const other = hover.value ?? pendingStart.value
    return pendingStart.value <= other ? [pendingStart.value, other] : [other, pendingStart.value]
  }
  return props.value ?? null
})

function isStart(day: Date) {
  const r = range.value
  return !!r && startOfDay(day).getTime() === startOfDay(new Date(r[0])).getTime()
}

function isEnd(day: Date) {
  const r = range.value
  return !!r && startOfDay(day).getTime() === startOfDay(new Date(r[1])).getTime()
}

function isInside(day: Date) {
  const r = range.value
  if (!r) return false
  const t = startOfDay(day).getTime()
  return t > startOfDay(new Date(r[0])).getTime() && t < startOfDay(new Date(r[1])).getTime()
}

function isToday(day: Date) {
  return startOfDay(day).getTime() === today.value.getTime()
}

/* ── 交互 */

function pick(day: Date) {
  const t = startOfDay(day).getTime()

  if (pendingStart.value === null) {
    pendingStart.value = t
    hover.value = t
    return
  }

  const [from, to] = pendingStart.value <= t ? [pendingStart.value, t] : [t, pendingStart.value]
  emit('update:value', [from, endOfDayMs(new Date(to))])
  pendingStart.value = null
  hover.value = null
  close(true)
}

interface Preset { label: string; days: number }

const presets: Preset[] = [
  { label: '今天', days: 0 },
  { label: '近 7 天', days: 6 },
  { label: '近 14 天', days: 13 },
  { label: '近 30 天', days: 29 },
  { label: '近 90 天', days: 89 },
]

function applyPreset(preset: Preset) {
  const end = new Date()
  const start = startOfDay(new Date())
  start.setDate(start.getDate() - preset.days)
  emit('update:value', [start.getTime(), endOfDayMs(end)])
  pendingStart.value = null
  close(true)
}

function shiftMonth(delta: number) {
  const next = new Date(viewYear.value, viewMonth.value + delta, 1)
  viewYear.value = next.getFullYear()
  viewMonth.value = next.getMonth()
  update()
}

function clear() {
  emit('update:value', null)
  if (open.value) close(true)
  else triggerButton.value?.focus({ preventScroll: true })
}

async function openLayer() {
  if (props.disabled) return
  positioned.value = false
  open.value = true
  pendingStart.value = null
  hover.value = null
  today.value = startOfDay(new Date())
  const start = props.value ? new Date(props.value[0]) : today.value
  viewYear.value = start.getFullYear()
  viewMonth.value = start.getMonth()
  await nextTick()
  if (open.value) track()
}

function close(restoreFocus = false) {
  if (!open.value) return
  open.value = false
  pendingStart.value = null
  hover.value = null
  untrack()
  if (restoreFocus) triggerButton.value?.focus({ preventScroll: true })
}

function toggle() {
  open.value ? close() : openLayer()
}

watch(() => props.value, () => { if (open.value) update() })
</script>

<style scoped>
.dr { position: relative; min-width: 0; }
.dr__field {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  max-width: 100%;
  border: 1px solid var(--line);
  border-radius: var(--r-sm);
  background: var(--surface-inset);
  color: var(--ink-max);
  white-space: nowrap;
}
.dr:not(.is-disabled) .dr__field:hover { border-color: var(--line-strong); }
.dr__field:focus-within { border-color: var(--signal-deep); }
.dr.is-disabled .dr__field { opacity: .5; }
.dr__field--tiny { min-height: 24px; font-size: var(--fn-xs); }
.dr__field--small { min-height: 30px; font-size: var(--fn-sm); }
.dr__field--medium { min-height: 34px; font-size: var(--fn-md); }
.dr__trigger { display: flex; align-items: center; flex: 1; align-self: stretch; gap: 7px; min-width: 0; padding: 0 8px; border: 0; border-radius: inherit; background: transparent; text-align: left; }
.dr__trigger:disabled { cursor: not-allowed; }
.dr__icon { flex: none; color: var(--ink-muted); }
.dr__text, .dr__placeholder { overflow: hidden; text-overflow: ellipsis; }
.dr__placeholder { color: var(--ink-ghost); }
.dr__clear { display: grid; flex: none; place-items: center; width: 22px; height: 23px; margin-right: 3px; padding: 0; border: 0; border-radius: 4px; background: transparent; color: var(--ink-muted); }
.dr__clear:hover { color: var(--ink-max); background: var(--surface-hover); }

.dr__layer {
  position: fixed;
  z-index: var(--z-layer);
  display: flex;
  width: max-content;
  max-width: calc(100vw - 24px);
  max-height: calc(100dvh - 20px);
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface-overlay);
  box-shadow: var(--lift-3);
}
.dr__presets { display: flex; flex: none; flex-direction: column; gap: 2px; padding: 9px 6px; border-right: 1px solid var(--line-faint); background: var(--surface-inset); }
.dr__preset { min-height: 29px; padding: 3px 9px; border: 0; border-radius: 5px; background: transparent; color: var(--ink); font-size: var(--fn-sm); text-align: left; white-space: nowrap; }
.dr__preset:hover { background: var(--signal-wash); color: var(--signal-deep); }
.dr__cals { flex: 1; min-width: 0; padding: 8px 10px 10px; }
.dr__nav { display: grid; grid-template-columns: auto 1fr 1fr auto; align-items: center; text-align: center; margin-bottom: 5px; }
.dr__nav-label { color: var(--ink-strong); font-size: var(--fn-sm); font-weight: var(--weight-semibold); white-space: nowrap; }
.dr__grids { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }

.dr__grid { width: 100%; table-layout: fixed; border-collapse: collapse; }

.dr__wd {
  padding-bottom: 4px;
  color: var(--ink-faint);
  font-size: var(--fn-2xs);
  font-weight: var(--weight-medium);
}

.dr__cell { padding: 0; }

.dr__day {
  position: relative;
  width: 100%;
  min-width: 0;
  height: 27px;
  border: 0;
  background: transparent;
  color: var(--ink-strong);
  font-size: var(--fn-xs);
  font-variant-numeric: tabular-nums;
  transition: background-color 0.1s ease, color 0.1s ease;
}

.dr__day:hover { background: var(--surface-hover); }
.dr__day.is-outside { color: var(--ink-ghost); }

.dr__day.is-today::after {
  content: "";
  position: absolute;
  left: 50%;
  bottom: 3px;
  width: 3px;
  height: 3px;
  margin-left: -1.5px;
  border-radius: 50%;
  background: var(--signal-deep);
}

/* 区间内：淡底连成一条 */
.dr__day.is-inside {
  background: var(--signal-wash);
  color: var(--signal-deep);
}

/* 端点：实心，两端外侧圆角 */
.dr__day.is-start,
.dr__day.is-end {
  background: var(--signal);
  color: var(--signal-ink);
  font-weight: var(--weight-semibold);
}

.dr__day.is-start { border-radius: var(--r-sm) 0 0 var(--r-sm); }
.dr__day.is-end { border-radius: 0 var(--r-sm) var(--r-sm) 0; }
.dr__day.is-start.is-end { border-radius: var(--r-sm); }

.dr__day.is-start.is-end::after,
.dr__day.is-start::after,
.dr__day.is-end::after { background: var(--signal-ink); }

.ui-layer-enter-active,
.ui-layer-leave-active {
  transition: opacity 0.14s ease, transform 0.18s cubic-bezier(0.2, 0.9, 0.3, 1);
}

.ui-layer-enter-from,
.ui-layer-leave-to {
  opacity: 0;
  transform: translateY(2px);
}

@media (min-width: 571px) { .dr__grid { min-width: 186px; } }
@media (max-width: 570px) {
  .dr__layer { flex-direction: column; width: min(330px, calc(100vw - 24px)); }
  .dr__presets { flex-direction: row; flex-wrap: wrap; gap: 3px; padding: 5px 8px; border-right: 0; border-bottom: 1px solid var(--line-faint); }
  .dr__nav { grid-template-columns: auto 1fr auto; }
  .dr__grids { grid-template-columns: minmax(0, 1fr); }
  .dr__next-month { display: none; }
}
@media (prefers-reduced-motion: reduce) { .ui-layer-enter-active, .ui-layer-leave-active { transition: none; } }
</style>
