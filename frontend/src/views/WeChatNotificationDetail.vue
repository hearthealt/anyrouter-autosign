<template>
  <main class="wechat-detail" aria-label="微信通知详情" :aria-busy="loading">
    <RouterLink to="/logs" class="detail-back"><ChevronLeft :size="16" /> 签到日志</RouterLink>
    <p v-if="loading" role="status" class="detail-status">正在加载…</p>
    <p v-else-if="error" role="alert" class="detail-status">{{ error }}</p>
    <article v-else-if="detail" class="detail-sheet">
      <header class="detail-head">
        <h1>{{ detail.title }}</h1>
        <time :datetime="detail.sent_at">{{ detail.sent_at.replace('T', ' ') }}</time>
      </header>
      <template v-if="detail.summary">
        <dl class="detail-counts" aria-label="签到汇总">
          <div><dt>账号</dt><dd>{{ detail.summary.total }}</dd></div>
          <div><dt>成功</dt><dd>{{ detail.summary.success }}</dd></div>
          <div><dt>已签</dt><dd>{{ detail.summary.already_signed }}</dd></div>
          <div :class="{ failed: detail.summary.failed }"><dt>失败</dt><dd>{{ detail.summary.failed }}</dd></div>
        </dl>
        <div class="detail-reward"><span>签到奖励</span><strong>{{ detail.summary.reward }}</strong></div>
      </template>
      <ul v-if="accounts.length" class="detail-accounts" aria-label="账号签到结果">
        <li v-for="(account, index) in accounts" :key="index">
          <div class="account-line">
            <strong>{{ account.name }}</strong>
            <span class="account-status" :class="account.status">{{ statusLabel[account.status] }}</span>
          </div>
          <p v-if="account.message" class="detail-message">{{ account.message }}</p>
        </li>
      </ul>
      <p v-if="detail.content" class="detail-copy detail-message">{{ detail.content }}</p>
    </article>
  </main>
</template>

<script setup lang="ts">
import { ChevronLeft } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { notifyApi } from '../api'
import type { WeChatNotificationDetail } from '../types'
import { apiError } from '../utils/apiError'

const route = useRoute()
const detail = ref<WeChatNotificationDetail | null>(null)
const loading = ref(true)
const error = ref('')
const statusLabel = { success: '成功', already_signed: '已签到', failed: '失败' }
const accounts = computed(() => {
  const rows = detail.value?.accounts || []
  return [...rows.filter(row => row.status === 'failed'), ...rows.filter(row => row.status !== 'failed')]
})

watch(() => route.params.id, async (id, _, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  detail.value = null
  error.value = ''
  loading.value = true
  try {
    const response = await notifyApi.getWeChatDetail(String(id))
    if (!response.success || !response.data) throw new Error(response.message || '通知详情不可用')
    if (active) detail.value = response.data
  } catch (e) {
    if (active) error.value = apiError(e, '通知详情暂不可用')
  } finally {
    if (active) loading.value = false
  }
}, { immediate: true })
</script>

<style scoped>
.wechat-detail { max-width: 42rem; margin-inline: auto; padding: var(--s4); }
.detail-back { display: inline-flex; align-items: center; gap: var(--s1); min-height: 36px; color: var(--signal-deep); font-size: var(--fn-sm); }
.detail-sheet { margin-top: var(--s2); border: 1px solid var(--line); border-radius: var(--r-lg); background: var(--surface-raised); }
.detail-head { padding: var(--s4); }
.detail-head h1 { margin: 0 0 var(--s1); color: var(--ink-max); font-size: 1.25rem; overflow-wrap: anywhere; }
.detail-head time, .detail-status { color: var(--ink-muted); font-size: var(--fn-sm); }
.detail-head time, .detail-counts dd { font-variant-numeric: tabular-nums; }
.detail-counts { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin: 0; border-block: 1px solid var(--line); background: var(--surface-inset); }
.detail-counts div { min-width: 0; padding: var(--s2) var(--s1); text-align: center; }
.detail-counts div + div { border-inline-start: 1px solid var(--line); }
.detail-counts dt { font-size: var(--fn-xs); color: var(--ink-muted); }
.detail-counts dd { margin: 0; color: var(--ink-max); font-size: 1.25rem; font-weight: 700; overflow-wrap: anywhere; }
.detail-counts .failed dd, .account-status.failed { color: var(--bad); }
.detail-reward { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--s1) var(--s3); padding: var(--s2) var(--s4); color: var(--ink-muted); font-size: var(--fn-sm); }
.detail-reward strong { color: var(--ink-strong); overflow-wrap: anywhere; }
.detail-accounts { list-style: none; padding: 0; margin: 0; }
.detail-accounts li { padding: var(--s3) var(--s4); border-top: 1px solid var(--line); }
.account-line { display: flex; justify-content: space-between; align-items: baseline; gap: var(--s2); min-width: 0; color: var(--ink-strong); overflow-wrap: anywhere; }
.account-status { flex: none; color: var(--ink-muted); font-size: var(--fn-xs); font-weight: 600; }
.account-status.success { color: var(--ok); }
.detail-message { margin: var(--s1) 0 0; color: var(--ink-muted); font-size: var(--fn-sm); white-space: pre-wrap; overflow-wrap: anywhere; }
.detail-copy { margin: 0; padding: 0 var(--s4) var(--s4); }
</style>
