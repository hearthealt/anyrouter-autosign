<template>
  <main class="wechat-detail" aria-label="微信通知详情" :aria-busy="loading">
    <RouterLink to="/logs" class="detail-back"><ChevronLeft :size="16" /> 签到日志</RouterLink>
    <p v-if="loading" role="status" class="detail-status">正在加载…</p>
    <p v-else-if="error" role="alert" class="detail-status">{{ error }}</p>
    <article v-else-if="detail" class="detail-sheet">
      <div class="detail-bar" :class="barClass" />
      <header class="detail-head">
        <h1>{{ detail.title }}</h1>
        <p v-if="detail.subtitle" class="detail-sub">{{ detail.subtitle }}</p>
        <time v-else :datetime="detail.sent_at">{{ detail.sent_at.replace('T', ' ') }}</time>
      </header>
      <p v-if="detail.content" class="detail-copy">{{ detail.content }}</p>
      <template v-if="detail.summary">
        <dl class="detail-counts" aria-label="签到汇总">
          <div><dt>账号</dt><dd>{{ detail.summary.total }}</dd></div>
          <div><dt>成功</dt><dd class="is-ok">{{ detail.summary.success }}</dd></div>
          <div><dt>已签</dt><dd>{{ detail.summary.already_signed }}</dd></div>
          <div :class="{ failed: detail.summary.failed }"><dt>失败</dt><dd>{{ detail.summary.failed }}</dd></div>
        </dl>
        <div class="detail-reward"><span>签到奖励</span><strong>{{ detail.summary.reward }}</strong></div>
      </template>
      <ul v-if="detail.facts?.length" class="detail-facts">
        <li v-for="(fact, idx) in detail.facts" :key="idx">
          <span class="fact-k">{{ fact.label }}</span>
          <strong class="fact-v" :class="fact.emphasis">{{ fact.value }}</strong>
        </li>
      </ul>
      <ul v-if="accounts.length" class="detail-accounts" aria-label="账号签到结果">
        <li v-for="(account, index) in accounts" :key="index">
          <div class="account-line">
            <strong>{{ account.name }}</strong>
            <span v-if="account.platform" class="account-chip">{{ account.platform }}</span>
            <span v-if="account.retry_count" class="account-chip">重试 {{ account.retry_count }} 次</span>
            <span class="account-status" :class="account.status">{{ statusLabel[account.status] }}</span>
          </div>
          <div v-if="(account.status === 'success' && account.message) || account.balance" class="account-meta">
            <span v-if="account.status === 'success' && account.message" class="is-ok">奖励 {{ account.message }}</span>
            <span v-if="account.balance">余额 {{ account.balance }}</span>
          </div>
          <p v-if="account.status === 'failed' && account.message" class="detail-message is-err">{{ account.message }}</p>
          <p v-else-if="account.status !== 'success' && account.message" class="detail-message">{{ account.message }}</p>
        </li>
        <li v-if="detail.omitted_accounts" class="detail-omitted">
          其余 {{ detail.omitted_accounts }} 个账号请前往签到日志查看
        </li>
      </ul>
      <div v-if="detail.suggestion" class="detail-tip">
        <strong>处理建议</strong>
        <span>{{ detail.suggestion }}</span>
      </div>
      <footer v-if="detail.footer" class="detail-foot">{{ detail.footer }}</footer>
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
const barClass = computed(() => {
  const summary = detail.value?.summary
  if (summary) {
    if (summary.failed === 0) return 'is-ok'
    return summary.success + summary.already_signed === 0 ? 'is-bad' : 'is-warn'
  }
  return detail.value?.accounts?.length ? 'is-ok' : 'is-bad'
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
.detail-sheet { margin-top: var(--s2); border: 1px solid var(--line); border-radius: var(--r-lg); background: var(--surface-raised); overflow: hidden; }
.detail-bar { height: 4px; background: var(--ok); }
.detail-bar.is-warn { background: var(--warn); }
.detail-bar.is-bad { background: var(--bad); }
.detail-head { padding: var(--s4); border-bottom: 1px solid var(--line-faint); }
.detail-head h1 { margin: 0 0 var(--s1); color: var(--ink-max); font-size: 1.2rem; overflow-wrap: anywhere; }
.detail-head time, .detail-sub, .detail-status { margin: 0; color: var(--ink-muted); font-size: var(--fn-sm); }
.detail-head time, .detail-counts dd { font-variant-numeric: tabular-nums; }
.detail-copy { margin: 0; padding: var(--s3) var(--s4); border-bottom: 1px solid var(--line-faint); color: var(--ink); font-size: var(--fn-sm); white-space: pre-wrap; }
.detail-counts { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin: 0; border-bottom: 1px solid var(--line); background: var(--surface-inset); }
.detail-counts div { min-width: 0; padding: var(--s2) var(--s1); text-align: center; }
.detail-counts div + div { border-inline-start: 1px solid var(--line); }
.detail-counts dt { font-size: var(--fn-xs); color: var(--ink-muted); }
.detail-counts dd { margin: 0; color: var(--ink-max); font-size: 1.25rem; font-weight: 700; overflow-wrap: anywhere; }
.detail-counts dd.is-ok, .account-meta .is-ok { color: var(--ok); font-weight: 600; }
.detail-counts .failed dd { color: var(--bad); }
.detail-reward { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--s1) var(--s3); padding: var(--s2) var(--s4); background: var(--ok-wash); color: var(--ok); font-size: var(--fn-sm); font-weight: 600; border-bottom: 1px solid var(--line-faint); }
.detail-reward strong { font-size: var(--fn-md); overflow-wrap: anywhere; }
.detail-facts { list-style: none; margin: 0; padding: 0; }
.detail-facts li { display: flex; justify-content: space-between; gap: var(--s3); padding: var(--s2) var(--s4); border-bottom: 1px solid var(--line-faint); font-size: var(--fn-sm); }
.fact-k { color: var(--ink-muted); flex: none; }
.fact-v { color: var(--ink-strong); text-align: right; overflow-wrap: anywhere; }
.fact-v.danger { color: var(--bad); }
.fact-v.success { color: var(--ok); }
.detail-accounts { list-style: none; padding: 0; margin: 0; }
.detail-accounts li { padding: var(--s3) var(--s4); border-top: 1px solid var(--line-faint); }
.detail-accounts li:first-child { border-top: 0; }
.account-line { display: flex; flex-wrap: wrap; align-items: center; gap: 6px var(--s2); min-width: 0; color: var(--ink-strong); overflow-wrap: anywhere; }
.account-chip { padding: 1px 7px; border-radius: var(--r-full); background: var(--surface-inset); border: 1px solid var(--line-faint); color: var(--ink-muted); font-size: var(--fn-2xs); }
.account-status { flex: none; margin-left: auto; padding: 1px 8px; border-radius: var(--r-full); background: var(--surface-inset); color: var(--ink-muted); font-size: var(--fn-xs); font-weight: 600; }
.account-status.success { background: var(--ok-wash); color: var(--ok); }
.account-status.failed { background: var(--bad-wash); color: var(--bad); }
.account-meta { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 4px; color: var(--ink-muted); font-size: var(--fn-xs); }
.detail-message { margin: var(--s1) 0 0; color: var(--ink-muted); font-size: var(--fn-sm); white-space: pre-wrap; overflow-wrap: anywhere; }
.detail-message.is-err { padding: 6px 9px; border-radius: var(--r-sm); background: var(--bad-wash); color: var(--bad); }
.detail-omitted { text-align: center; color: var(--ink-muted); font-size: var(--fn-xs); }
.detail-tip { margin: var(--s3) var(--s4); padding: var(--s3); border-radius: var(--r-md); background: var(--warn-wash); color: var(--warn); font-size: var(--fn-sm); white-space: pre-wrap; }
.detail-tip strong { display: block; margin-bottom: 3px; }
.detail-foot { padding: var(--s2) var(--s4); background: var(--surface-inset); border-top: 1px solid var(--line-faint); color: var(--ink-faint); font-size: var(--fn-xs); text-align: center; }
</style>
