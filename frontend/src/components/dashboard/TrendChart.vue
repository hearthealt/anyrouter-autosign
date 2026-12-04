<template>
  <div class="trend-shell" v-if="hasTrend">
    <div ref="chartRef" class="trend-chart-container" role="img" aria-label="签到成功、失败次数及奖励趋势"></div>
    <div class="trend-legend">
      <span class="legend-item"><span class="dot success"></span>成功</span>
      <span class="legend-item"><span class="dot fail"></span>失败</span>
      <span v-if="hasReward" class="legend-item"><span class="dot reward"></span>美元奖励</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { init, use, type ComposeOption, type ECharts } from 'echarts/core'
import { BarChart, LineChart, type BarSeriesOption, type LineSeriesOption } from 'echarts/charts'
import { GridComponent, TooltipComponent, type GridComponentOption, type TooltipComponentOption } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

import type { DailyTrend } from '../../types'
import { escapeHtml, formatRewardTotals } from '../../utils'
import { motionReduced } from '../../design/useMotionPreference'

use([BarChart, LineChart, GridComponent, TooltipComponent, CanvasRenderer])
type SignChartOption = ComposeOption<BarSeriesOption | LineSeriesOption | GridComponentOption | TooltipComponentOption>

const props = defineProps<{
  data: DailyTrend[]
  isDark?: boolean
}>()

const chartRef = ref<HTMLElement | null>(null)
let chart: ECharts | null = null
let resizeObserver: ResizeObserver | null = null

const hasTrend = computed(() => props.data.length > 0)
const hasReward = computed(() => props.data.some(day => Number(day.reward || 0) > 0))

// 获取图表主题配置
const getChartTheme = () => {
  const styles = getComputedStyle(document.documentElement)
  const token = (name: string) => styles.getPropertyValue(name).trim()
  return {
    backgroundColor: 'transparent',
    textColor: token('--ink-muted'),
    axisLineColor: token('--line'),
    splitLineColor: token('--line-faint'),
    tooltipBg: token('--surface-overlay'),
    tooltipBorder: token('--line'),
    successColor: token('--signal'),
    failColor: props.isDark ? '#eda6a9' : '#d48289',
    rewardColor: props.isDark ? '#e3bd7b' : '#a3712d'
  }
}

const formatReward = (quota: number | undefined | null): string => {
  const value = Number(quota || 0)
  const usd = value / 500000
  if (usd > 0 && usd < 0.01) return `$${usd.toFixed(4)}`
  return `$${usd.toFixed(2)}`
}

const getRewardDisplay = (day?: DailyTrend): string => {
  if (!day) return ''
  const hasTotals = Object.values(day.reward_totals || {}).some(value => Number(value) !== 0)
  if (hasTotals) return formatRewardTotals(day.reward_totals, '')
  if (Number(day.reward || 0) <= 0) return ''
  return day.reward_display || formatReward(day.reward)
}

// 格式化短日期
const formatShortDate = (dateStr: string): string => {
  const parts = dateStr.split('-')
  return parts.length >= 3 ? `${parts[1]}/${parts[2]}` : dateStr
}

// 初始化图表
const initChart = () => {
  if (chart || !chartRef.value || !props.data?.length) return

  chart = init(chartRef.value, null, {
    useDirtyRect: true,
    useCoarsePointer: true,
    renderer: 'canvas'
  })
  updateChart()
  resizeObserver = new ResizeObserver(handleResize)
  resizeObserver.observe(chartRef.value)
}

// 更新图表
const updateChart = () => {
  if (!chart || !props.data?.length) return

  const theme = getChartTheme()
  const data = props.data
  const showReward = hasReward.value

  const option: SignChartOption = {
    backgroundColor: theme.backgroundColor,
    animation: !motionReduced(),
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: { type: 'shadow' },
      backgroundColor: theme.tooltipBg,
      borderColor: theme.tooltipBorder,
      borderWidth: 1,
      padding: [10, 14],
      textStyle: {
        color: props.isDark ? '#fff' : '#333',
        fontSize: 12
      },
      formatter: (params: any) => {
        const date = String(params[0]?.axisValue || '')
        const dayData = data.find(d => d.date === date)
        let html = `<div style="font-weight: 600; margin-bottom: 6px;">${escapeHtml(date)}</div>`
        params.forEach((item: any) => {
          if (item.seriesName === '奖励') return
          const color = item.seriesName === '成功' ? theme.successColor : theme.failColor
          html += `<div style="display: flex; align-items: center; gap: 8px; margin: 3px 0;">
            <span style="width: 8px; height: 8px; border-radius: 2px; background: ${color};"></span>
            <span>${item.seriesName}: <b>${item.value}</b></span>
          </div>`
        })
        const rewardDisplay = getRewardDisplay(dayData)
        if (rewardDisplay) {
          html += `<div style="margin-top: 6px; padding-top: 6px; border-top: 1px solid ${theme.tooltipBorder}; color: ${theme.rewardColor};">
            奖励: <b>${escapeHtml(rewardDisplay)}</b>
          </div>`
        }
        return html
      }
    },
    grid: {
      left: 8,
      right: 8,
      bottom: 3,
      top: 12,
      containLabel: true
    },
    xAxis: {
      type: 'category',
      data: data.map(d => d.date),
      axisLine: { lineStyle: { color: theme.axisLineColor } },
      axisTick: { show: false },
      axisLabel: {
        color: theme.textColor,
        fontSize: 10,
        formatter: formatShortDate
      }
    },
    yAxis: [
      {
        type: 'value',
        minInterval: 1,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: theme.textColor, fontSize: 10 },
        splitLine: {
          lineStyle: { color: theme.splitLineColor }
        }
      },
      {
        type: 'value',
        show: showReward,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          color: theme.textColor,
          fontSize: 10,
          formatter: (value: number) => formatReward(value)
        },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: '成功',
        type: 'bar',
        stack: 'total',
        barWidth: '50%',
        barMaxWidth: 24,
        data: data.map(d => d.success),
        itemStyle: {
          color: theme.successColor,
          borderRadius: [0, 0, 0, 0]
        }
      },
      {
        name: '失败',
        type: 'bar',
        stack: 'total',
        barWidth: '50%',
        barMaxWidth: 24,
        data: data.map(d => d.fail),
        itemStyle: {
          color: theme.failColor,
          borderRadius: [3, 3, 0, 0]
        }
      },
      {
        name: '奖励',
        type: 'line',
        yAxisIndex: 1,
        data: data.map(d => d.reward || 0),
        smooth: true,
        symbol: 'circle',
        symbolSize: showReward ? 5 : 0,
        lineStyle: {
          color: theme.rewardColor,
          width: showReward ? 2 : 0
        },
        itemStyle: {
          color: theme.rewardColor,
          borderColor: props.isDark ? '#16181c' : '#fff',
          borderWidth: 2
        },
        emphasis: { disabled: !showReward }
      }
    ]
  }

  chart.setOption(option)
}

const handleResize = () => {
  chart?.resize()
}

function disposeChart() {
  resizeObserver?.disconnect()
  resizeObserver = null
  chart?.dispose()
  chart = null
}

watch([chartRef, () => props.data, () => props.isDark], ([element]) => {
  if (!element || (chart && chart.getDom() !== element)) disposeChart()
  if (!element) return
  if (chart) updateChart()
  else initChart()
}, { flush: 'post' })

onBeforeUnmount(disposeChart)
</script>

<style scoped>
.trend-shell {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: var(--spacing-2);
}

.trend-legend {
  display: flex;
  justify-content: center;
  gap: var(--spacing-3);
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  padding-top: var(--spacing-2);
  border-top: 1px solid var(--border-color-light);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.legend-item .dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
}

.legend-item .dot.success {
  background: var(--signal);
}

.legend-item .dot.fail {
  background: #d48289;
}

.legend-item .dot.reward {
  background: #a3712d;
}

.trend-chart-container {
  flex: 1;
  width: 100%;
  min-height: 220px;
}
</style>
