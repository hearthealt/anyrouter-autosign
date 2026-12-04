<template>
  <div class="account-detail-page">
    <header class="work-heading detail-header">
      <div class="identity">
        <RouterLink class="back-link" :to="{ name: 'accounts' }" aria-label="返回账号列表" title="返回账号列表">
          <ArrowLeft :size="17" aria-hidden="true" />
        </RouterLink>
        <div v-if="account" class="identity-mark" aria-hidden="true">{{ accountInitial }}</div>
        <div class="identity-text">
          <div class="identity-title">
            <h1>{{ account?.username || '账号详情' }}</h1>
            <span v-if="account" class="detail-badge" :class="{ 'is-ok': account.is_active }">
              <i aria-hidden="true"></i>{{ account.is_active ? '已启用' : '已禁用' }}
            </span>
          </div>
          <div v-if="account" class="identity-meta">
            <ExternalLink :href="platformUrl" :label="account.platform?.name || platformUrl || '未配置平台'" />
            <span v-if="userId !== null" class="identity-id">ID {{ userId }}</span>
          </div>
        </div>
      </div>
      <div v-if="account" class="detail-actions" aria-label="账号操作" role="group">
        <UiButton :disabled="refreshing" @click="showEditModal = true">
          <template #icon><Pencil :size="15" aria-hidden="true" /></template>
          编辑
        </UiButton>
        <UiButton :loading="refreshing" :disabled="signing || checking" @click="handleRefresh">
          <template #icon><RefreshCw :size="15" aria-hidden="true" /></template>
          刷新
        </UiButton>
        <UiButton type="primary" :loading="signing" :disabled="refreshing || checking" @click="handleSign">
          <template #icon><CalendarCheck :size="15" aria-hidden="true" /></template>
          立即签到
        </UiButton>
      </div>
    </header>

    <template v-if="account">
      <section v-if="supportsAccountInfo" class="work-panel quota-strip" aria-label="额度概览">
        <dl class="quota-metrics" :aria-busy="infoLoading">
          <div class="quota-metric quota-metric--balance">
            <dt>剩余额度</dt>
            <dd>
              {{ quota.remaining }}
              <div v-if="quota.percent !== null" class="quota-meter">
                <progress :value="quota.percent" max="100" aria-label="剩余额度占比"></progress>
                <span aria-hidden="true">{{ quota.percent }}%</span>
              </div>
            </dd>
          </div>
          <div class="quota-metric">
            <dt>已用额度</dt>
            <dd>{{ quota.used }}</dd>
          </div>
          <div class="quota-metric">
            <dt>总请求数</dt>
            <dd>{{ accountInfo?.request_count?.toLocaleString() ?? '—' }}</dd>
          </div>
        </dl>
      </section>

      <div class="detail-grid">
        <AccountSignHistory :key="account.id" ref="historyRef" :account-id="account.id" />

        <aside class="work-panel detail-sidebar" aria-label="账号资料与连接">
          <section class="detail-section" aria-labelledby="detail-profile-title">
            <header class="detail-section__head"><h2 id="detail-profile-title">账号资料</h2></header>
            <dl class="detail-facts">
              <div v-if="displayName && displayName !== account.username">
                <dt>显示名</dt><dd>{{ displayName }}</dd>
              </div>
              <div><dt>所属分组</dt><dd>{{ account.group?.name || '未分组' }}</dd></div>
              <div v-if="accountInfo?.group"><dt>平台用户组</dt><dd>{{ accountInfo.group }}</dd></div>
              <div><dt>凭证方式</dt><dd>{{ credentialLabel }}</dd></div>
              <div v-if="account.login_username"><dt>登录账号</dt><dd>{{ account.login_username }}</dd></div>
              <div v-if="supportsAccountInfo"><dt>自动重登</dt><dd>{{ account.has_login_credentials ? '已配置' : '未配置' }}</dd></div>
              <div v-if="account.note"><dt>备注</dt><dd class="detail-note">{{ account.note }}</dd></div>
              <div v-if="account.updated_at">
                <dt>最后更新</dt><dd><time :datetime="account.updated_at">{{ formatDateTime(account.updated_at) }}</time></dd>
              </div>
            </dl>
          </section>

          <section class="detail-section" aria-labelledby="detail-connection-title">
            <header class="detail-section__head">
              <h2 id="detail-connection-title">连接与代理</h2>
              <UiButton v-if="supportsAccountInfo" class="section-action" size="small" :loading="checking" :disabled="refreshing || signing" @click="handleHealthCheck">
                <template #icon><Activity :size="14" aria-hidden="true" /></template>
                健康检查
              </UiButton>
            </header>
            <dl class="detail-facts">
              <div v-if="platformUrl"><dt>平台地址</dt><dd><ExternalLink :href="platformUrl" wrap /></dd></div>
              <div>
                <dt>代理出口</dt>
                <dd>{{ account.proxy_mode === 'custom' ? '自定义代理' : '直连' }}
                  <span v-if="account.proxy_mode === 'custom' && account.proxy_url_masked" class="proxy-address">{{ account.proxy_url_masked }}</span>
                </dd>
              </div>
              <div>
                <dt>连接状态</dt>
                <dd><span class="detail-badge" :class="health.tone"><i aria-hidden="true"></i>{{ health.label }}</span></dd>
              </div>
              <div v-if="supportsAccountInfo && account.last_health_check">
                <dt>最近检查</dt>
                <dd><time :datetime="account.last_health_check">{{ formatDateTime(account.last_health_check) }}</time></dd>
              </div>
            </dl>
            <p v-if="supportsAccountInfo && account.health_status !== 'healthy' && account.health_message" class="connection-message">
              {{ account.health_message }}
            </p>
          </section>

          <section v-if="accountInfo && (referralUrl || accountInfo.aff_count || accountInfo.aff_history_quota)" class="detail-section" aria-labelledby="detail-referral-title">
            <header class="detail-section__head">
              <h2 id="detail-referral-title">{{ referralUrl ? '推广链接' : '推广' }}</h2>
              <UiButton v-if="referralUrl" class="section-action" size="small" @click="copyReferral">
                <template #icon><Copy :size="14" aria-hidden="true" /></template>
                复制
              </UiButton>
            </header>
            <ExternalLink v-if="referralUrl" class="referral-link" :href="referralUrl" mono wrap />
            <dl class="detail-facts">
              <div><dt>邀请人数</dt><dd>{{ accountInfo.aff_count ?? 0 }}</dd></div>
              <div><dt>累计奖励</dt><dd>{{ quotaValue(accountInfo.aff_history_quota_display, accountInfo.aff_history_quota) }}</dd></div>
            </dl>
          </section>
        </aside>
      </div>

      <AccountModal ref="accountModalRef" v-model:show="showEditModal" :account="account" :groups="groups" @submit="handleAccountSubmit" />
    </template>

    <div v-else class="work-panel detail-placeholder" :role="loading ? 'status' : undefined">
      <UiSpinner v-if="loading" :size="16" aria-hidden="true" />
      <span>{{ loading ? '正在加载账号' : loadError }}</span>
      <UiButton v-if="!loading" size="small" @click="loadProfile()">重试</UiButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { Activity, ArrowLeft, CalendarCheck, Copy, Pencil, RefreshCw } from 'lucide-vue-next'
import { accountApi, groupsApi, notifyApi, signApi } from '../api'
import ExternalLink from '../components/common/ExternalLink.vue'
import { AccountModal } from '../components/dashboard'
import AccountSignHistory from '../components/dashboard/AccountSignHistory.vue'
import { useEventStream, useFormat, useViewRefresh } from '../composables'
import type { Account, AccountAuthType, AccountGroup } from '../types'
import { UiButton, UiSpinner } from '../ui'
import { copyToClipboard, formatQuota, normalizeExternalUrl } from '../utils'
import { buildAccountUpdate, getAccountCredentialMethod, type AccountFormSubmit } from '../utils/accountEdit'

interface AccountInfo {
  id?: number
  display_name?: string
  group?: string
  quota?: number
  used_quota?: number
  request_count?: number
  quota_display?: string
  used_quota_display?: string
  quota_percent?: string
  aff_code?: string
  aff_count?: number
  aff_history_quota?: number
  aff_history_quota_display?: string
}

const route = useRoute()
const accountId = computed(() => Number(route.params.id))
const account = ref<Account | null>(null)
const accountInfo = ref<AccountInfo | null>(null)
const groups = ref<AccountGroup[]>([])
const loading = ref(true)
const loadError = ref('')
const infoLoading = ref(false)
const refreshing = ref(false)
const signing = ref(false)
const checking = ref(false)
const showEditModal = ref(false)
const accountModalRef = ref<InstanceType<typeof AccountModal> | null>(null)
const historyRef = ref<InstanceType<typeof AccountSignHistory> | null>(null)
const { formatDateTime } = useFormat()

let viewRevision = 0
let profileRequest = 0
const supportsInfo = (profile: Account | null) => !!profile?.platform && profile.platform.adapter_type !== 'http'
const supportsAccountInfo = computed(() => supportsInfo(account.value))
const platformUrl = computed(() => account.value?.platform?.base_url || '')
const accountInitial = computed(() => Array.from(account.value?.username.trim() || 'U')[0].toUpperCase())
const displayName = computed(() => accountInfo.value?.display_name || account.value?.display_name)
const userId = computed(() => account.value?.external_user_id || accountInfo.value?.id || account.value?.anyrouter_user_id || null)
const quotaValue = (label?: string, value?: number) => label || (value == null ? '—' : formatQuota(value))
const quota = computed(() => {
  const info = accountInfo.value
  const profile = account.value
  const percent = Number.parseFloat(info?.quota_percent || profile?.quota_percent || '')
  return {
    remaining: quotaValue(info?.quota_display || profile?.quota_display, info?.quota ?? profile?.cached_quota),
    used: quotaValue(info?.used_quota_display, info?.used_quota ?? profile?.cached_used_quota),
    percent: Number.isFinite(percent) ? Math.max(0, Math.min(100, Math.round(percent))) : null,
  }
})
const referralUrl = computed(() => {
  const base = normalizeExternalUrl(platformUrl.value)
  const code = accountInfo.value?.aff_code
  return base && code ? `${base.replace(/\/+$/, '')}/register?aff=${encodeURIComponent(code)}` : ''
})
const credentialLabel = computed(() => {
  const http = account.value?.platform?.adapter_type === 'http'
  const labels: Record<AccountAuthType, string> = {
    none: http ? '无认证' : account.value?.has_login_credentials ? '账号密码' : 'Session Cookie',
    bearer: http ? 'Bearer Token' : '系统访问令牌',
    new_api_refresh: 'Refresh Token',
    cookie: 'Cookie',
    basic: 'Basic Auth',
    header: '自定义 Header',
    custom: '自定义 JSON',
  }
  return account.value?.platform ? labels[getAccountCredentialMethod(account.value)] : '—'
})
const health = computed(() => {
  if (!supportsAccountInfo.value) return { label: account.value?.platform ? '不支持检查' : '未配置平台', tone: '' }
  if (account.value?.health_status === 'healthy') return { label: '正常', tone: 'is-ok' }
  if (account.value?.health_status === 'unhealthy') return { label: '异常', tone: 'is-bad' }
  return { label: account.value?.last_health_check ? '未知' : '未检查', tone: '' }
})

function errorMessage(error: unknown, fallback: string) {
  return error instanceof Error && error.message ? error.message : fallback
}

async function loadProfile(live = false) {
  const id = accountId.value
  const revision = viewRevision
  const request = ++profileRequest
  const current = () => revision === viewRevision && request === profileRequest
  if (!account.value) loading.value = true
  infoLoading.value = false
  try {
    if (!Number.isSafeInteger(id) || id < 1) throw new Error('账号不存在')
    const { data }: { data: Account } = await accountApi.get(id)
    if (!current()) return false
    if (account.value?.platform?.id !== data.platform?.id) accountInfo.value = null
    account.value = data
    loading.value = false
    if (!supportsInfo(data)) return true

    infoLoading.value = true
    const result = await (live ? accountApi.getInfo(id) : accountApi.getCachedInfo(id))
    if (!current()) return false
    accountInfo.value = result.data
    return true
  } catch (error) {
    if (!current()) return false
    const message = errorMessage(error, '加载账号信息失败')
    if (!account.value) loadError.value = message
    else if (live) window.$notify(message, 'error')
    return false
  } finally {
    if (current()) {
      loading.value = false
      infoLoading.value = false
    }
  }
}

async function handleRefresh() {
  if (refreshing.value || !account.value) return
  const revision = viewRevision
  refreshing.value = true
  try {
    const [updated, logsUpdated] = await Promise.all([loadProfile(true), historyRef.value?.refresh()])
    if (revision === viewRevision && updated && logsUpdated !== false) window.$notify('账号详情已刷新', 'success')
  } finally {
    if (revision === viewRevision) refreshing.value = false
  }
}

async function handleSign() {
  if (signing.value || !account.value) return
  const revision = viewRevision
  signing.value = true
  try {
    const { data } = await signApi.sign(accountId.value)
    if (revision !== viewRevision) return
    const failed = data?.status === 'failed' || (!data?.status && data?.success === false)
    const fallback = failed ? '签到失败' : data?.status === 'already_signed' ? '今日已签到' : '签到成功'
    window.$notify(data?.message || fallback, failed ? 'error' : 'success')
    void loadProfile()
    void historyRef.value?.refresh(true)
  } catch (error) {
    if (revision === viewRevision) window.$notify(errorMessage(error, '签到失败'), 'error')
  } finally {
    if (revision === viewRevision) signing.value = false
  }
}

async function handleHealthCheck() {
  if (checking.value || !supportsAccountInfo.value) return
  const revision = viewRevision
  checking.value = true
  try {
    const { data } = await accountApi.healthCheck(accountId.value)
    if (revision !== viewRevision) return
    const healthy = data?.health_status === 'healthy'
    window.$notify(data?.health_message || (healthy ? '连接正常' : '连接未通过检查'), healthy ? 'success' : 'warning')
    await loadProfile()
  } catch (error) {
    if (revision === viewRevision) window.$notify(errorMessage(error, '健康检查失败'), 'error')
  } finally {
    if (revision === viewRevision) checking.value = false
  }
}

async function handleAccountSubmit(form: AccountFormSubmit) {
  if (!account.value) return
  const id = accountId.value
  const revision = viewRevision
  try {
    const patch = buildAccountUpdate(account.value, form)
    if (Object.keys(patch).length) await accountApi.update(id, patch)
    if (form.notify_changed) {
      await notifyApi.updateAccountNotify(id, {
        channels: form.notify_channel_ids.map(channel_id => ({ channel_id, is_enabled: true, notify_config: {} })),
      })
    }
    if (revision !== viewRevision) return
    window.$notify('账号信息已更新', 'success')
    showEditModal.value = false
    await loadProfile()
  } catch (error) {
    if (revision === viewRevision) window.$notify(errorMessage(error, '更新失败'), 'error')
  } finally {
    if (revision === viewRevision) accountModalRef.value?.setSubmitting(false)
  }
}

async function copyReferral() {
  if (!referralUrl.value) return
  try {
    await copyToClipboard(referralUrl.value)
    window.$notify('推广链接已复制', 'success')
  } catch {
    window.$notify('复制失败', 'error')
  }
}

watch(accountId, () => {
  viewRevision++
  account.value = null
  accountInfo.value = null
  showEditModal.value = false
  refreshing.value = signing.value = checking.value = false
  void loadProfile()
}, { immediate: true })
onBeforeUnmount(() => { viewRevision++ })
onMounted(async () => {
  try {
    const { data } = await groupsApi.getList()
    groups.value = data || []
  } catch (error) {
    console.error('获取账号分组失败:', error)
  }
})

useEventStream(event => {
  if (event.account_id !== accountId.value || !account.value) return
  if (!['sign_completed', 'health_changed', 'account_changed'].includes(event.type)) return
  if (!refreshing.value && !(signing.value && event.type === 'sign_completed') && !(checking.value && event.type === 'health_changed')) {
    void loadProfile()
    if (event.type === 'sign_completed') void historyRef.value?.refresh()
  }
})

useViewRefresh(async () => {
  if (!refreshing.value) await Promise.all([loadProfile(), historyRef.value?.refresh()])
})
</script>

<style scoped>
.account-detail-page {
  --detail-gap: clamp(12px, 1.2vw, 18px);
  display: grid;
  min-width: 0;
  gap: var(--detail-gap);
}
.detail-header { min-height: 54px; }
.identity, .identity-title, .identity-meta, .detail-actions { display: flex; align-items: center; min-width: 0; }
.identity { flex: 1 1 265px; gap: 10px; }
.back-link, .identity-mark {
  display: grid;
  flex: none;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.back-link { width: 36px; height: 36px; color: var(--ink-muted); background: var(--surface-raised); }
.back-link:hover { border-color: var(--line-strong); color: var(--ink-max); background: var(--surface-hover); }
.identity-mark {
  width: 44px;
  height: 44px;
  background: var(--signal-wash);
  color: var(--signal-deep);
  font-size: 20px;
  font-weight: 650;
  margin-inline-start: 2px;
}
.identity-text { display: grid; flex: 1; gap: 3px; min-width: 0; }
.identity-title, .identity-meta { flex-wrap: wrap; gap: 4px 8px; }
.identity-title h1 { min-width: 0; font-size: clamp(19px, 2.15vw, 27px); line-height: 1.15; overflow-wrap: anywhere; }
.identity-meta { color: var(--ink-muted); font-size: var(--fn-sm); }
.identity-id { padding-inline: 5px; border-radius: 4px; background: var(--surface-sunken); overflow-wrap: anywhere; }
.detail-actions { gap: 7px; }
.detail-actions :deep(.ui-btn) { min-height: 36px; border-radius: 7px; }
.detail-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 7px;
  border-radius: 5px;
  background: var(--surface-sunken);
  color: var(--ink-muted);
  font-size: var(--fn-xs);
  font-weight: 560;
  white-space: nowrap;
}
.detail-badge i { width: 5px; height: 5px; flex: none; border-radius: 50%; background: currentColor; }
.detail-badge.is-ok { color: var(--ok); background: var(--ok-wash); }
.detail-badge.is-bad { color: var(--bad); background: var(--bad-wash); }

.quota-metrics {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) repeat(2, minmax(0, 1fr));
  padding: 4px;
  margin: 0;
}
.quota-metric { display: grid; align-content: center; gap: 4px; min-width: 0; padding: 11px clamp(12px, 1.7vw, 22px); }
.quota-metric + .quota-metric:not(:nth-child(2)) { border-inline-start: 1px solid var(--line-faint); }
.quota-metric--balance { border-radius: 6px; background: var(--signal-wash); }
.quota-metric dt { color: var(--ink-muted); font-size: var(--fn-sm); }
.quota-metric dd { margin: 0; color: var(--ink-max); font-size: clamp(17px, 2vw, 24px); font-weight: 660; line-height: 1.1; letter-spacing: -.025em; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.quota-metric--balance dd { color: var(--signal-deep); font-size: clamp(22px, 2.65vw, 33px); }
.quota-meter { display: flex; align-items: center; gap: 8px; max-width: 230px; margin-top: 6px; color: var(--ink-muted); font-size: var(--fn-xs); font-weight: 500; line-height: 1.25; letter-spacing: 0; font-variant-numeric: tabular-nums; }
.quota-meter progress { flex: 1; width: 0; min-width: 0; height: 4px; accent-color: var(--signal); }

.detail-grid { display: grid; align-items: start; gap: var(--detail-gap); grid-template-columns: minmax(0, 1fr) minmax(268px, 30%); }
.detail-section { min-width: 0; padding: 10px 14px 13px; }
.detail-section + .detail-section { border-top: 1px solid var(--line-faint); }
.detail-section__head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 5px 8px; min-height: 30px; margin-bottom: 3px; }
.detail-section__head h2 { color: var(--ink-max); font-size: var(--fn-md); font-weight: 660; }
.section-action { border-radius: 6px; }
.detail-facts { display: grid; gap: 0; min-width: 0; margin: 0; font-size: var(--fn-sm); }
.detail-facts > div { display: grid; grid-template-columns: 62px minmax(0, 1fr); align-items: start; gap: 8px; min-width: 0; padding-block: 5px; }
.detail-facts dt { color: var(--ink-muted); }
.detail-facts dd { min-width: 0; margin: 0; color: var(--ink-strong); overflow-wrap: anywhere; }
.detail-facts time { font-variant-numeric: tabular-nums; }
.detail-note, .connection-message { white-space: pre-wrap; }
.proxy-address { display: block; color: var(--ink-muted); font-family: var(--font-mono); font-size: var(--fn-xs); }
.referral-link, .connection-message { display: block; border-radius: 6px; background: var(--surface-inset); padding: 7px 9px; }
.referral-link { margin-block: 4px; }
.connection-message { margin-top: 6px; color: var(--ink-muted); font-size: var(--fn-sm); overflow-wrap: anywhere; }
.detail-placeholder { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 8px; min-height: 88px; padding: 12px; color: var(--ink-muted); font-size: var(--fn-md); overflow-wrap: anywhere; }

@media (max-width: 900px) {
  .detail-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 600px) {
  .detail-header { align-items: stretch; gap: 9px; }
  .identity { flex-basis: 100%; }
  .identity-mark { display: none; }
  .back-link { width: 40px; height: 42px; }
  .detail-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)) minmax(0, 1.25fr); width: 100%; }
  .detail-actions :deep(.ui-btn) { min-height: 42px; padding-inline: 6px; font-size: var(--fn-sm); }
  .detail-section { padding-inline: 11px; }
  .section-action { min-height: 36px; }
  .quota-metric { padding: 9px 8px; }
}
@media (max-width: 360px) {
  .quota-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .quota-metric--balance { grid-column: 1 / -1; }
}
</style>
