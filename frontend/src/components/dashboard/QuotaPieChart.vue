<template>
  <div v-if="segments.length" class="quota-distribution">
    <svg class="quota-ring" viewBox="0 0 104 104" aria-hidden="true">
      <circle cx="52" cy="52" r="43" fill="none" stroke="var(--surface-sunken)" stroke-width="12" />
      <circle
        v-for="segment in segments" :key="segment.id" cx="52" cy="52" r="43" pathLength="100"
        fill="none" :stroke="segment.color" stroke-width="12" transform="rotate(-90 52 52)"
        :stroke-dashoffset="-segment.offset" :stroke-dasharray="`${segment.arc} ${100 - segment.arc}`"
      />
    </svg>
    <ul class="quota-legend">
      <li v-for="segment in segments" :key="segment.id">
        <i :style="{ background: segment.color }" aria-hidden="true" />
        <span class="legend-name" :title="segment.name">{{ segment.name }}</span>
        <strong>{{ formatQuota(segment.value) }}</strong>
      </li>
    </ul>
  </div>
  <div v-else class="quota-empty"><Wallet :size="19" />暂无额度数据</div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Wallet } from 'lucide-vue-next'
import type { Account } from '../../types'
import { formatQuota } from '../../utils'

const props = defineProps<{ accounts: Account[] }>()
const colors = ['#25967c', '#70bbaa', '#547e99', '#a49566', '#708b68', '#99a6ae']

const segments = computed(() => {
  const positive = props.accounts
    .filter(account => (account.cached_quota ?? 0) > 0)
    .map(account => ({ id: account.id, name: account.username || `账号 ${account.id}`, value: account.cached_quota ?? 0 }))
    .sort((a, b) => b.value - a.value)
  const total = positive.reduce((sum, entry) => sum + entry.value, 0)
  const groups = positive.length <= colors.length ? positive : [
    ...positive.slice(0, colors.length - 1),
    { id: 'other', name: '其他账号', value: positive.slice(colors.length - 1).reduce((sum, entry) => sum + entry.value, 0) }
  ]
  let offset = 0
  return groups.map((group, index) => {
    const share = Math.min(100, group.value / total * 100)
    const segment = { ...group, offset, arc: groups.length === 1 ? 100 : share * .96, color: colors[index] }
    offset += share
    return segment
  })
})
</script>

<style scoped>
.quota-distribution { display: grid; grid-template-columns: 104px minmax(0, 1fr); align-items: center; gap: 13px; padding: 0 15px 15px; }
.quota-ring { display: block; width: 104px; height: 104px; }
.quota-legend { display: grid; gap: 4px; min-width: 0; margin: 0; padding: 0; list-style: none; font-size: 11px; }
.quota-legend li { display: grid; grid-template-columns: 7px minmax(0, 1fr) auto; align-items: center; gap: 6px; }
.quota-legend i { width: 7px; height: 7px; border-radius: 2px; }
.legend-name { overflow: hidden; color: var(--ink-muted); text-overflow: ellipsis; white-space: nowrap; }
.quota-legend strong { color: var(--ink-strong); font-weight: 600; font-variant-numeric: tabular-nums; }
.quota-empty { display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 90px; color: var(--ink-muted); }
</style>
