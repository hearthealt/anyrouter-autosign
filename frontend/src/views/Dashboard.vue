<template>
  <div class="dashboard">
    <header class="work-heading">
      <h1>签到总览</h1>
      <div class="work-actions">
        <UiButton :loading="refreshing" aria-label="刷新总览" title="刷新总览" @click="refreshData">
          <template #icon><RefreshCw :size="15" /></template>
        </UiButton>
        <UiButton @click="showAddModal">
          <template #icon><Plus :size="15" /></template>
          添加账号
        </UiButton>
        <UiButton type="primary" :loading="batchSigning" @click="handleBatchSign">
          <template #icon><Zap :size="15" /></template>
          一键签到
        </UiButton>
      </div>
    </header>

    <section class="work-panel report-sheet" aria-label="签到报表">
      <section class="trend-panel" aria-labelledby="trend-title">
        <header class="work-panel-head">
          <h2 id="trend-title">签到趋势</h2>
          <UiSegment v-model:value="trendDays" size="small" :options="[{ label: '7 天', value: 7 }, { label: '30 天', value: 30 }, { label: '60 天', value: 60 }]" />
        </header>
        <div class="overview" aria-label="签到与额度概况" :aria-busy="initialLoading">
          <RouterLink class="measure measure--today" :to="{ path: '/logs', query: { today: '1' } }">
            <div class="measure-label">今日签到</div>
            <div v-if="!initialLoading" class="measure-value">{{ dashboard?.today_sign_success ?? 0 }} <small>/ {{ dashboard?.today_sign_count ?? 0 }}</small></div>
            <UiSkeleton v-else :width="75" :height="25" />
            <span class="measure-note" :class="{ 'measure-note--signal': todayRate !== null }">{{ todayRate === null ? '暂无签到' : `成功率 ${todayRate}%` }}</span>
          </RouterLink>
          <RouterLink class="measure" to="/accounts">
            <div class="measure-label">账号总数</div>
            <strong v-if="!initialLoading" class="measure-value">{{ dashboard?.account_count ?? accounts.length }}</strong>
            <UiSkeleton v-else :width="54" :height="25" />
            <span class="measure-note">{{ normalCount }} 个正常</span>
          </RouterLink>
          <RouterLink class="measure" to="/statistics">
            <div class="measure-label">本月奖励</div>
            <strong v-if="!initialLoading" class="measure-value">{{ monthRewardDisplay }}</strong>
            <UiSkeleton v-else :width="84" :height="25" />
          </RouterLink>
          <RouterLink class="measure" to="/accounts">
            <div class="measure-label">剩余额度</div>
            <strong v-if="!initialLoading" class="measure-value">{{ dashboard?.total_quota_display || '$0.00' }}</strong>
            <UiSkeleton v-else :width="84" :height="25" />
          </RouterLink>
        </div>
        <div class="trend-body">
          <TrendChart v-if="visibleTrend.length" :data="visibleTrend" :is-dark="isDarkMode" />
          <div v-else class="work-empty trend-empty"><Activity :size="20" />{{ initialLoading ? '正在加载趋势' : '暂无趋势数据' }}</div>
        </div>
      </section>

      <section class="activity-panel" aria-labelledby="activity-title">
        <header class="work-panel-head">
          <h2 id="activity-title">最近签到</h2>
          <RouterLink to="/logs" class="panel-link">查看记录 <ChevronRight :size="14" /></RouterLink>
        </header>
        <ul v-if="recentActivities.length" class="activity-list">
          <li v-for="activity in recentActivities" :key="activity.id" class="activity-item">
            <span class="activity-icon" :class="activity.type" aria-hidden="true">
              <Check v-if="activity.type === 'success'" :size="15" /><X v-else :size="15" />
            </span>
            <RouterLink :to="`/account/${activity.id}`" class="activity-user" :title="activity.account">{{ activity.account }}</RouterLink>
            <time :datetime="activity.timestamp">{{ activity.time }}</time>
            <span class="activity-result" :class="activity.type">{{ activity.action }}</span>
          </li>
        </ul>
        <div v-else class="work-empty"><Clock :size="20" />暂无签到记录</div>
      </section>

    </section>

    <div v-if="lowQuotaAccounts.length" class="quota-warning" role="status">
      <TriangleAlert :size="16" />
      <span>{{ lowQuotaAccounts.length }} 个账号剩余额度低于 ${{ quotaWarningThreshold.toFixed(2) }}</span>
      <RouterLink to="/accounts">查看账号 <ChevronRight :size="14" /></RouterLink>
    </div>

    <div class="board">
      <section class="work-panel accounts-panel" aria-labelledby="overview-accounts-title">
        <header class="work-panel-head account-panel-head">
          <h2 id="overview-accounts-title">账号状态</h2>
          <div class="status-filters" role="group" aria-label="筛选总览账号">
            <button type="button" class="status-filter" :aria-pressed="statusFilter === null" @click="statusFilter = null">全部 <span class="status-filter__count">{{ accounts.length }}</span></button>
            <button type="button" class="status-filter" :aria-pressed="statusFilter === 'normal'" @click="filterByStatus('normal')"><i class="status-filter__dot is-success" aria-hidden="true" />正常 <span class="status-filter__count">{{ normalCount }}</span></button>
            <button type="button" class="status-filter" :aria-pressed="statusFilter === 'unhealthy'" @click="filterByStatus('unhealthy')"><i class="status-filter__dot is-error" aria-hidden="true" />异常 <span class="status-filter__count">{{ unhealthyCount }}</span></button>
            <button type="button" class="status-filter" :aria-pressed="statusFilter === 'disabled'" @click="filterByStatus('disabled')"><i class="status-filter__dot" aria-hidden="true" />禁用 <span class="status-filter__count">{{ disabledCount }}</span></button>
          </div>
          <RouterLink to="/accounts" class="panel-link">全部账号 <ChevronRight :size="14" /></RouterLink>
        </header>
        <DataGrid v-if="displayAccounts.length" class="account-summary-grid"
          :columns="summaryColumns" :data="displayAccounts.slice(0, 6)"
          :compact="{ title: 'username', preview: ['state', 'quota', 'last_sign'], actions: 'actions', maxWidth: 520 }"
        />
        <div v-else class="work-empty"><Users :size="20" />{{ initialLoading ? '正在加载账号' : accounts.length ? '没有匹配的账号' : '还没有账号' }}</div>
      </section>

      <div class="details-column">
        <section class="work-panel" aria-labelledby="quota-title">
          <header class="work-panel-head"><h2 id="quota-title">额度分布</h2></header>
          <QuotaPieChart :accounts="accounts" />
        </section>
        <section class="work-panel" aria-labelledby="endpoints-title">
          <header class="work-panel-head endpoints-head">
            <h2 id="endpoints-title">API 节点</h2>
            <div class="row-actions">
              <UiSelect v-model:value="selectedPlatformId" :options="platformOptions" size="tiny" placeholder="平台" :loading="loadingPlatforms" class="platform-select" />
              <UiButton size="tiny" :loading="syncingEndpoints" @click="handleSyncEndpoints">
                <template #icon><RefreshCcw :size="12" /></template>同步
              </UiButton>
            </div>
          </header>
          <ul v-if="apiEndpoints.length" class="endpoints-list">
            <li v-for="ep in apiEndpoints" :key="ep.id" class="endpoint-row">
              <div class="endpoint-main"><strong>{{ ep.route }}</strong><ExternalLink class="endpoint-url" :href="ep.url" mono /></div>
              <UiButton size="tiny" quaternary aria-label="复制节点地址" title="复制节点地址" @click="copyEndpoint(ep.url)">
                <template #icon><Copy :size="14" /></template>
              </UiButton>
            </li>
          </ul>
          <div v-else class="work-empty">{{ selectedPlatformId ? '暂无节点，可手动同步' : '请先配置平台' }}</div>
        </section>
      </div>
    </div>

    <AccountModal
      ref="accountModalRef"
      v-model:show="showAccountModal"
      :account="editingAccount"
      :groups="groups"
      @submit="handleAccountSubmit"
    />

    <TokensModal
      v-model:show="showTokensVisible"
      :account="tokenAccount"
      :tokens="tokens"
      :loading="loadingTokens"
      :syncing="syncingTokens"
      :deleting-id="deletingTokenId"
      @sync="handleSyncTokens"
      @delete="handleDeleteToken"
      @create="handleCreateToken"
      @edit="handleEditToken"
    />
  </div>
</template>

<script setup lang="ts">
import { DataGrid, UiButton, UiSegment, UiSelect, UiSkeleton, type GridColumns } from '../ui'
import { ref, computed, h, onMounted, onUnmounted, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { TrendChart, AccountModal, QuotaPieChart, TokensModal } from '../components/dashboard'
import ExternalLink from '../components/common/ExternalLink.vue'
import { accountApi, dashboardApi, notifyApi, apiEndpointsApi, groupsApi, signApi, statisticsApi, platformApi, settingsApi } from '../api'
import type { Account, AccountGroup, ApiToken, DashboardData, DailyTrend, ApiEndpoint, CreateTokenParams, Platform, SelectOption } from '../types'
import { buildAccountUpdate, type AccountFormSubmit } from '../utils/accountEdit'
import { Activity, Check, ChevronRight, Clock, Copy, KeyRound, Plus, RefreshCcw, RefreshCw, TriangleAlert, Users, X, Zap } from 'lucide-vue-next'
import { useEventStream, useFormat } from '../composables'
import { useClipboard } from '../composables/useClipboard'
import { useViewRefresh } from '../composables'
import type { SystemSettings } from '../types'
import { formatRewardTotals, getAccountStatus } from '../utils'

const { formatRelativeTime } = useFormat()
const { copy } = useClipboard()

const isDarkMode = ref(document.documentElement.dataset.theme === 'dark')
const themeObserver = new MutationObserver(() => {
  isDarkMode.value = document.documentElement.dataset.theme === 'dark'
})
onMounted(() => themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] }))
onUnmounted(() => {
  themeObserver.disconnect()
  if (eventRefreshTimer !== null) window.clearTimeout(eventRefreshTimer)
})

const accounts = ref<Account[]>([])
const groups = ref<AccountGroup[]>([])
const dashboard = ref<DashboardData | null>(null)
const apiEndpoints = ref<ApiEndpoint[]>([])
const platforms = ref<Platform[]>([])
const selectedPlatformId = ref<number | null>(null)
const loadingPlatforms = ref(false)
const initialLoading = ref(true)
const trendDays = ref(7)
const trend = ref<DailyTrend[] | null>(null)
const visibleTrend = computed(() => trend.value ?? dashboard.value?.daily_trend ?? [])
let trendRequest = 0
type AccountStatusFilter = 'normal' | 'unhealthy' | 'disabled'

const statusNames: Record<AccountStatusFilter, string> = { normal: '正常', unhealthy: '异常', disabled: '已禁用' }
const summaryColumns: GridColumns<Account> = [
  {
    title: '账号', key: 'username',
    render: account => h(RouterLink, { to: `/account/${account.id}`, class: 'account-link' }, () => [
      h('span', { class: 'account-avatar', 'aria-hidden': 'true' }, (account.username || 'U')[0].toUpperCase()),
      h('span', { class: 'account-name', title: account.username }, account.username || '未命名账号'),
    ]),
  },
  {
    title: '状态', key: 'state', width: 68,
    render: account => {
      const status = getAccountStatus(account)
      return h('span', { class: ['account-state', status] }, [h('i', { 'aria-hidden': 'true' }), statusNames[status]])
    },
  },
  {
    title: '剩余额度', key: 'quota', width: 96,
    render: account => h('span', { class: ['account-number', { 'is-warning': isLowQuota(account) }] }, account.quota_display || '$0.00'),
  },
  {
    title: '上次签到', key: 'last_sign', width: 96,
    render: account => account.last_sign ? formatRelativeTime(account.last_sign.time) : '未签到',
  },
  {
    title: '操作', key: 'actions', width: 113, align: 'right',
    render: account => h('div', { class: 'row-actions' }, [
      h(UiButton, { size: 'tiny', quaternary: true, 'aria-label': '签到', title: '签到', loading: signingId.value === account.id, disabled: !account.is_active, onClick: () => handleSign(account) }, { icon: () => h(Zap, { size: 14 }) }),
      h(UiButton, { size: 'tiny', quaternary: true, 'aria-label': '健康检查', title: '健康检查', loading: checkingId.value === account.id, onClick: () => handleHealthCheck(account) }, { icon: () => h(Activity, { size: 14 }) }),
      h(UiButton, { size: 'tiny', quaternary: true, 'aria-label': '令牌', title: '令牌', onClick: () => showTokens(account) }, { icon: () => h(KeyRound, { size: 14 }) }),
    ]),
  },
]
const todayRate = computed(() => {
  const total = dashboard.value?.today_sign_count ?? 0
  return total > 0 ? Math.round((dashboard.value?.today_sign_success ?? 0) / total * 1000) / 10 : null
})

const statusFilter = ref<AccountStatusFilter | null>(null)
const quotaWarningThreshold = ref(5)
let eventRefreshTimer: number | null = null

const platformOptions = computed<SelectOption<number>[]>(() =>
  platforms.value.map(platform => ({
    label: platform.is_default ? `${platform.name} (默认)` : platform.name,
    value: platform.id
  }))
)

const normalCount = computed(() => accounts.value.filter(a => getAccountStatus(a) === 'normal').length)
const unhealthyCount = computed(() => accounts.value.filter(a => getAccountStatus(a) === 'unhealthy').length)
const disabledCount = computed(() => accounts.value.filter(a => getAccountStatus(a) === 'disabled').length)
const lowQuotaAccounts = computed(() =>
  accounts.value.filter(account => account.is_active && isLowQuota(account))
)
const monthRewardDisplay = computed(() => formatRewardTotals(
  dashboard.value?.month_reward_totals,
  dashboard.value?.month_reward_display || '$0.00'
))

const displayAccounts = computed(() => {
  if (!statusFilter.value) return accounts.value

  if (statusFilter.value === 'disabled') {
    return accounts.value.filter(a => getAccountStatus(a) === 'disabled')
  }
  return accounts.value.filter(a => getAccountStatus(a) === statusFilter.value)
})

const recentActivities = computed(() => {
  const activities: Array<{ id: number; account: string; action: string; type: string; time: string; timestamp: string }> = []
  accounts.value.forEach(account => {
    if (account.last_sign) {
      activities.push({
        id: account.id,
        account: account.username || '未知账号',
        action: account.last_sign.success ? '签到成功' : '签到失败',
        type: account.last_sign.success ? 'success' : 'error',
        time: formatRelativeTime(account.last_sign.time), timestamp: account.last_sign.time
      })
    }
  })
  return activities.sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp)).slice(0, 5)
})


const filterByStatus = (status: AccountStatusFilter) => {
  statusFilter.value = statusFilter.value === status ? null : status
}

const isLowQuota = (account: Account) => account.is_active && (account.cached_quota || 0) < quotaWarningThreshold.value * 500000

const copyEndpoint = (url: string) => {
  copy(url)
}

const signingId = ref<number | null>(null)
const batchSigning = ref(false)
const checkingId = ref<number | null>(null)
const refreshing = ref(false)
const syncingEndpoints = ref(false)

const showAccountModal = ref(false)
const editingAccount = ref<Account | null>(null)
const accountModalRef = ref<InstanceType<typeof AccountModal> | null>(null)

const showTokensVisible = ref(false)
const tokenAccount = ref<Account | null>(null)
const tokens = ref<ApiToken[]>([])
const loadingTokens = ref(false)
const syncingTokens = ref(false)
const deletingTokenId = ref<number | null>(null)

const loadData = async () => {
  try {
    const [accountsRes, dashboardRes, settingsRes] = await Promise.all([
      accountApi.getList(),
      dashboardApi.get(),
      settingsApi.get()
    ])
    accounts.value = accountsRes.data || []
    dashboard.value = dashboardRes.data
    quotaWarningThreshold.value = (settingsRes.data as Partial<SystemSettings> | undefined)?.quota_warning_threshold ?? 5
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    initialLoading.value = false
  }
}

const loadTrendData = async (days: number) => {
  const request = ++trendRequest
  try {
    const res = await statisticsApi.getDaily(days)
    if (request === trendRequest && Array.isArray(res.data)) trend.value = res.data
  } catch (e: any) {
    console.error('Failed to load trend data:', e)
  }
}

const loadGroups = async () => {
  try {
    const res = await groupsApi.getList()
    groups.value = res.data || []
  } catch (e) {
    console.error('Failed to load groups:', e)
  }
}

const loadEndpoints = async () => {
  if (selectedPlatformId.value == null) {
    apiEndpoints.value = []
    return
  }
  try {
    const res = await apiEndpointsApi.getList(selectedPlatformId.value)
    apiEndpoints.value = res.data || []
  } catch (e) {
    console.error('Failed to load endpoints:', e)
  }
}

const loadPlatformsForEndpoints = async () => {
  loadingPlatforms.value = true
  try {
    const res: any = await platformApi.getList()
    const loaded = (res.data || []) as Platform[]
    platforms.value = [...loaded].sort((a, b) => {
      if (a.is_default === b.is_default) return 0
      return a.is_default ? -1 : 1
    })
    if (selectedPlatformId.value == null) {
      const defaultPlatform = platforms.value.find(p => p.is_default) ?? platforms.value[0]
      selectedPlatformId.value = defaultPlatform ? defaultPlatform.id : null
    } else if (!platforms.value.some(p => p.id === selectedPlatformId.value)) {
      selectedPlatformId.value = platforms.value[0]?.id ?? null
    }
  } catch (e) {
    console.error('Failed to load platforms:', e)
  } finally {
    loadingPlatforms.value = false
  }
}

const handleBatchSign = async () => {
  batchSigning.value = true
  try {
    const res: any = await signApi.batchSign()
    window.$notify(res.message || '批量签到完成', 'success')
    loadData()
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    batchSigning.value = false
  }
}

const refreshData = async () => {
  refreshing.value = true
  try {
    await loadData()
    window.$notify('数据已刷新', 'success')
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    refreshing.value = false
  }
}

const showAddModal = () => {
  editingAccount.value = null
  showAccountModal.value = true
}

const handleSyncEndpoints = async () => {
  if (selectedPlatformId.value == null) {
    window.$notify('请先选择平台', 'warning')
    return
  }
  syncingEndpoints.value = true
  try {
    const res: any = await apiEndpointsApi.sync(selectedPlatformId.value)
    window.$notify(res.message || '同步成功', 'success')
    loadEndpoints()
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    syncingEndpoints.value = false
  }
}

const handleAccountSubmit = async (data: AccountFormSubmit) => {
  try {
    if (editingAccount.value) {
      const account = editingAccount.value
      const updateData = buildAccountUpdate(account, data)
      if (Object.keys(updateData).length > 0) await accountApi.update(account.id, updateData)
      if (data.notify_changed) {
        await notifyApi.updateAccountNotify(account.id, {
          channels: data.notify_channel_ids.map(id => ({ channel_id: id, is_enabled: true, notify_config: {} }))
        })
      }
      window.$notify('更新成功', 'success')
    } else {
      const isHttpTarget = data.adapter_type === 'http'
      const payload: any = {
        note: data.note.trim() || undefined,
        proxy_mode: data.proxy_mode,
        proxy_url: data.proxy_mode === 'custom' ? data.proxy_url.trim() || undefined : undefined,
        platform_id: data.platform_id as number,
        group_id: data.group_id || undefined
      }

      if (isHttpTarget) {
        payload.external_user_id = data.external_user_id.trim() || undefined
        payload.username = data.username.trim() || undefined
        payload.display_name = data.display_name.trim() || undefined
        payload.auth_type = data.auth_type
        payload.auth_data = data.auth_data
      } else {
        payload.session_cookie = data.session_cookie.trim() || undefined
        payload.user_id = data.user_id.trim() || undefined
        payload.login_username = data.login_username.trim() || undefined
        payload.login_password = data.login_password || undefined
      }

      const res = await accountApi.create(payload)
      if (data.notify_channel_ids.length > 0 && res.data?.id) {
        await notifyApi.updateAccountNotify(res.data.id, {
          channels: data.notify_channel_ids.map((id: number) => ({
            channel_id: id,
            is_enabled: true,
            notify_config: {}
          }))
        })
      }
      window.$notify('账号添加成功', 'success')
    }

    showAccountModal.value = false
    await loadData()
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    accountModalRef.value?.setSubmitting(false)
  }
}
const handleSign = async (account: Account) => {
  if (!account.is_active) {
    window.$notify('该账号已禁用，无法签到', 'warning', { route: `/account/${account.id}` })
    return
  }
  signingId.value = account.id
  try {
    const res = await signApi.sign(account.id)
    const failed = res.data?.status === 'failed'
    window.$notify(res.data?.message || (failed ? '签到失败' : '签到成功'), failed ? 'error' : 'success', { route: `/account/${account.id}` })
    loadData()
  } catch (e: any) {
    window.$notify(e.message, 'error', { route: `/account/${account.id}` })
  } finally {
    signingId.value = null
  }
}

const handleHealthCheck = async (account: Account) => {
  checkingId.value = account.id
  try {
    await accountApi.healthCheck(account.id)
    window.$notify('健康检查完成', 'success', { route: `/account/${account.id}` })
    loadData()
  } catch (e: any) {
    window.$notify(e.message, 'error', { route: `/account/${account.id}` })
  } finally {
    checkingId.value = null
  }
}

const showTokens = async (account: Account) => {
  tokenAccount.value = account
  showTokensVisible.value = true
  loadingTokens.value = true
  try {
    const res = await accountApi.getTokens(account.id)
    tokens.value = res.data || []
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    loadingTokens.value = false
  }
}

const handleSyncTokens = async () => {
  if (!tokenAccount.value) return
  syncingTokens.value = true
  try {
    await accountApi.syncTokens(tokenAccount.value.id)
    const res = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
    window.$notify('刷新成功', 'success')
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    syncingTokens.value = false
  }
}

const handleDeleteToken = async (token: ApiToken) => {
  if (!tokenAccount.value) return
  deletingTokenId.value = token.token_id
  try {
    await accountApi.deleteToken(tokenAccount.value.id, token.token_id)
    window.$notify('删除成功', 'success')
    const res = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
  } catch (e: any) {
    window.$notify(e.message, 'error')
  } finally {
    deletingTokenId.value = null
  }
}

const handleCreateToken = async (data: CreateTokenParams, done?: (success: boolean) => void) => {
  if (!tokenAccount.value) {
    done?.(false)
    return false
  }
  try {
    await accountApi.createToken(tokenAccount.value.id, data)
    window.$notify('令牌创建成功', 'success')
    const res = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
    done?.(true)
    return true
  } catch (e: any) {
    window.$notify(e.message, 'error')
    done?.(false)
    return false
  }
}

const handleEditToken = async (tokenId: number, data: CreateTokenParams, done?: (success: boolean) => void) => {
  if (!tokenAccount.value) {
    done?.(false)
    return false
  }
  try {
    await accountApi.updateToken(tokenAccount.value.id, tokenId, data)
    window.$notify('令牌更新成功', 'success')
    const res = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
    done?.(true)
    return true
  } catch (e: any) {
    window.$notify(e.message, 'error')
    done?.(false)
    return false
  }
}

onMounted(async () => {
  loadData()
  loadGroups()
  await loadPlatformsForEndpoints()
  loadEndpoints()
  loadTrendData(trendDays.value)
})

useViewRefresh(async () => {
  await Promise.all([loadData(), loadEndpoints(), loadTrendData(trendDays.value)])
})

useEventStream((event) => {
  if (!['sign_completed', 'health_changed', 'account_changed'].includes(event.type)) return
  if (eventRefreshTimer !== null) return
  eventRefreshTimer = window.setTimeout(async () => {
    eventRefreshTimer = null
    await Promise.all([loadData(), loadEndpoints(), loadTrendData(trendDays.value)])
  }, 600)
})

watch(selectedPlatformId, () => {
  loadEndpoints()
})

watch(trendDays, (newDays) => {
  loadTrendData(newDays)
})
</script>

<style scoped>
.dashboard { display: grid; gap: 23px; }
.report-sheet { display: grid; grid-template-columns: minmax(0, 2.65fr) minmax(275px, 1fr); }
.trend-panel, .activity-panel { min-width: 0; }
.activity-panel { border-left: 1px solid var(--line); border-radius: 0 9px 9px 0; background: var(--surface-inset); }
.overview { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin: 0 20px 10px; padding: 9px 0 13px; border-block: 1px solid var(--line-faint); }
.measure { display: grid; align-content: start; gap: 5px; min-width: 0; min-height: 70px; padding: 4px 10px 1px 16px; color: var(--ink-max); }
.measure:first-child { padding-left: 0; }
.measure + .measure { border-left: 1px solid var(--line-faint); }
.measure:hover .measure-label { color: var(--signal-deep); }
.measure-label, .measure-note { color: var(--ink-muted); font-size: 12px; }
.measure-label { font-weight: 570; }
.measure-value { font-size: clamp(19px, 2.3vw, 32px); line-height: 1.15; font-weight: 640; letter-spacing: -.048em; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.measure-value small { color: var(--ink-muted); font-size: .53em; font-weight: 540; letter-spacing: normal; white-space: nowrap; }
.measure--today .measure-value, .measure-note--signal { color: var(--signal-deep); }
.is-warning { color: var(--warn); }
.dot { display: inline-block; width: 6px; height: 6px; flex: none; border-radius: 50%; background: currentColor; }
.quota-warning { display: flex; align-items: center; gap: 8px; padding: 9px 13px; border: 1px solid color-mix(in srgb, var(--warn) 22%, var(--line)); border-radius: 8px; background: var(--warn-wash); color: var(--warn); }
.quota-warning > svg { flex: none; }
.quota-warning a { display: inline-flex; align-items: center; gap: 2px; margin-left: auto; color: inherit; white-space: nowrap; font-weight: 620; }
.board { display: grid; grid-template-columns: minmax(0, 2.65fr) minmax(275px, 1fr); gap: 18px; align-items: start; }
.trend-body { padding: 0 20px 15px; }
:deep(.trend-chart-container) { height: 203px; min-height: 203px; }
:deep(.trend-legend) { justify-content: flex-start; margin-inline: 0; }
.panel-link { display: inline-flex; align-items: center; gap: 3px; color: var(--signal-deep); font-size: 12px; font-weight: 600; white-space: nowrap; }
.panel-link:hover, .account-summary-grid :deep(.account-link:hover .account-name), .activity-user:hover { text-decoration: underline; text-underline-offset: 3px; }
.activity-list, .endpoints-list { list-style: none; margin: 0; padding: 0 15px; }
.activity-item { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; grid-template-rows: auto auto; align-items: center; gap: 0 8px; min-height: 45px; padding-block: 4px; }
.activity-item + .activity-item, .endpoint-row + .endpoint-row { border-top: 1px solid var(--line-faint); }
.activity-icon { display: grid; width: 28px; height: 28px; grid-row: 1 / 3; place-items: center; border-radius: 8px; }
.activity-icon.success { color: var(--ok); background: var(--ok-wash); }
.activity-icon.error { color: var(--bad); background: var(--bad-wash); }
.activity-user { min-width: 0; overflow: hidden; color: var(--ink-max); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.activity-item time { grid-column: 2; grid-row: 2; color: var(--ink-muted); font-size: 11px; }
.activity-result { grid-column: 3; grid-row: 1 / 3; font-size: 11px; }
.activity-result.success, .account-summary-grid :deep(.account-state.normal) { color: var(--ok); }
.activity-result.error, .account-summary-grid :deep(.account-state.unhealthy) { color: var(--bad); }
.account-panel-head { justify-content: flex-start; flex-wrap: wrap; }
.account-panel-head .panel-link { margin-left: auto; }
@media (max-width: 990px) and (min-width: 776px), (max-width: 535px) {
  .account-panel-head .status-filters { order: 1; flex-basis: 100%; }
}
.account-summary-grid { border: 0; border-top: 1px solid var(--line-faint); border-radius: 0 0 9px 9px; }
.account-summary-grid :deep(.account-link), .account-summary-grid :deep(.account-state) { display: flex; align-items: center; gap: 5px; white-space: nowrap; }
.account-summary-grid :deep(.account-avatar) { display: grid; width: 28px; height: 28px; flex: none; place-items: center; border-radius: 8px; background: var(--surface-active); color: var(--signal-deep); font-weight: 670; }
.account-summary-grid :deep(.account-name) { min-width: 0; overflow: hidden; color: var(--ink-max); font-weight: 620; text-overflow: ellipsis; }
.account-summary-grid :deep(.account-state i) { flex: none; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.account-summary-grid :deep(.account-state.disabled) { color: var(--ink-muted); }
.account-summary-grid :deep(.account-number) { font-variant-numeric: tabular-nums; }
.account-summary-grid :deep(.is-warning) { color: var(--warn); }
.row-actions, .account-summary-grid :deep(.row-actions) { display: flex; align-items: center; justify-content: flex-end; gap: 3px; }
.details-column { display: grid; gap: 18px; min-width: 0; }
.endpoints-head { flex-wrap: wrap; }
.platform-select { width: 103px; }
.endpoints-list { padding-bottom: 3px; }
.endpoint-row { display: flex; align-items: center; gap: 6px; padding-block: 7px; }
.endpoint-main { display: grid; flex: 1; min-width: 0; color: var(--ink-max); }
.endpoint-main strong { font-weight: 600; overflow-wrap: anywhere; }
.endpoint-url { font-size: 11px; }
.work-empty { display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 90px; padding: 12px 16px; color: var(--ink-muted); }
.trend-empty { min-height: 210px; }
@media (max-width: 775px) {
  .report-sheet, .board { grid-template-columns: minmax(0, 1fr); }
  .activity-panel { border-left: 0; border-top: 1px solid var(--line); border-radius: 0 0 9px 9px; padding-bottom: 4px; }
}
@media (max-width: 510px) {
  .dashboard { gap: 15px; }
  .overview { margin-inline: 14px; grid-template-columns: repeat(2, minmax(0, 1fr)); padding-bottom: 4px; row-gap: 7px; }
  .measure { min-height: 60px; }
  .measure:nth-child(3) { padding-left: 0; border-left: 0; }
  .measure:nth-child(n+3) { border-top: 1px solid var(--line-faint); padding-top: 8px; }
  .trend-body { padding-inline: 13px; }
}
</style>
