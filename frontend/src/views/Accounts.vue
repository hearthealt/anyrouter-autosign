<template>
  <div class="accounts-page list-page">
    <header class="work-heading">
      <h1>账号管理</h1>
      <div class="work-actions">
        <UiButton :loading="loading" aria-label="刷新账号" title="刷新账号" @click="handleRefresh">
          <template #icon><RefreshCw :size="15" /></template>
        </UiButton>
        <UiButton :loading="batchChecking" @click="handleBatchHealthCheck">
          <template #icon><Activity :size="15" /></template>批量检查
        </UiButton>
        <UiButton :loading="batchSigning" @click="handleBatchSign">
          <template #icon><Zap :size="15" /></template>一键签到
        </UiButton>
        <UiButton @click="showBatchImportModal = true">
          <template #icon><Upload :size="15" /></template>批量导入
        </UiButton>
        <UiButton type="primary" @click="showAddModal">
          <template #icon><Plus :size="15" /></template>添加账号
        </UiButton>
      </div>
    </header>

    <section class="work-panel accounts-card" aria-label="账号列表">
      <div class="list-toolbar accounts-toolbar">
        <div class="status-filters" role="group" aria-label="账号状态">
          <button
            v-for="pill in quickStatusPills"
            :key="pill.key"
            type="button"
            class="status-filter"
            :aria-pressed="selectedStatus === pill.value"
            @click="setStatusFilter(pill.value)"
          >
            <i v-if="pill.value" class="status-filter__dot" :class="`is-${pill.tone}`" aria-hidden="true" />
            {{ pill.label }} <span class="status-filter__count">{{ pill.count }}</span>
          </button>
        </div>
        <div class="list-filters" role="group" aria-label="筛选账号">
          <UiInput
            v-model:value="searchKeyword"
            size="small"
            clearable
            placeholder="搜索账号、平台或 ID"
            aria-label="搜索账号、平台或用户 ID"
            class="list-filter list-filter--search"
          >
            <template #prefix><Search :size="14" /></template>
          </UiInput>
          <UiSelect
            v-model:value="selectedPlatformId"
            :options="platformOptions"
            size="small"
            clearable
            filterable
            placeholder="全部平台"
            aria-label="按平台筛选"
            class="list-filter"
          />
          <UiSelect
            v-model:value="selectedGroupId"
            :options="groupOptions"
            size="small"
            clearable
            filterable
            placeholder="全部分组"
            aria-label="按分组筛选"
            class="list-filter"
          />
          <UiButton v-if="hasActiveFilters" size="small" quaternary class="list-clear" @click="resetFilters">清除筛选</UiButton>
        </div>
      </div>

      <div v-if="selectedAccounts.length > 0" class="bulk-bar">
        <div class="bulk-bar-info">
          已选择 <strong>{{ selectedAccounts.length }}</strong> 个账号
        </div>
        <div class="bulk-bar-actions">
          <UiButton size="small" :disabled="bulkDisabled" :loading="bulkLoading === 'sign'" @click="handleSelectedSign">
            批量签到
          </UiButton>
          <UiButton size="small" :disabled="bulkDisabled" :loading="bulkLoading === 'health'" @click="handleSelectedHealthCheck">
            健康检查
          </UiButton>
          <UiButton size="small" :disabled="bulkDisabled" :loading="bulkLoading === 'enable'" @click="handleBulkToggleActive(true)">
            启用
          </UiButton>
          <UiButton size="small" :disabled="bulkDisabled" :loading="bulkLoading === 'disable'" @click="handleBulkToggleActive(false)">
            禁用
          </UiButton>
          <UiSelect
            v-model:value="bulkTargetPlatformId"
            :options="platformOptions"
            size="small"
            placeholder="迁移平台"
            class="bulk-select"
            :disabled="bulkDisabled"
          />
          <UiButton size="small" :disabled="bulkDisabled || !bulkTargetPlatformId" :loading="bulkLoading === 'platform'" @click="handleBulkMovePlatform">
            应用平台
          </UiButton>
          <UiSelect
            v-model:value="bulkTargetGroupId"
            :options="groupOptions"
            size="small"
            clearable
            placeholder="加入分组"
            class="bulk-select"
            :disabled="bulkDisabled"
          />
          <UiButton size="small" :disabled="bulkDisabled" :loading="bulkLoading === 'group'" @click="handleBulkAssignGroup">
            应用分组
          </UiButton>
          <UiConfirm
            positive-text="删除"
            negative-text="取消"
            @positive-click="handleBulkDelete"
          >
            <template #trigger>
              <UiButton size="small" type="error" ghost :disabled="bulkDisabled" :loading="bulkLoading === 'delete'">
                批量删除
              </UiButton>
            </template>
            确定删除选中的 {{ selectedAccounts.length }} 个账号？
          </UiConfirm>
          <UiButton size="small" quaternary :disabled="bulkDisabled" @click="clearSelection">
            清空选择
          </UiButton>
        </div>
      </div>

      <div v-if="listError && !loading" class="empty-state" role="status">
        <div class="empty-title">{{ listError }}</div>
        <UiButton size="small" @click="loadData(failedPage)">重试</UiButton>
      </div>
      <div v-else-if="initialLoading || (loading && !accounts.length)" class="loading-state" role="status">
        <UiSpinner :size="16" aria-hidden="true" />
        <div class="loading-text">正在加载账号</div>
      </div>

      <div v-else-if="loading || accounts.length > 0" class="table-wrap">
        <DataGrid
          :columns="columns"
          :data="accounts"
          :compact="{ title: 'username', preview: ['health', 'quota'], actions: 'actions' }"
          :row-key="getAccountRowKey"
          :checked-row-keys="checkedRowKeys"
          :loading="loading"
          :pagination="false"
          :single-line="false"
          :remote="true"
          size="small"
          :scroll-x="940"
          :row-class-name="getRowClassName"
          @update:checked-row-keys="handleCheckedRowKeysChange"
          @update:sorter="handleSorterChange"
        />
      </div>

      <div v-else-if="!loading" class="empty-state">
        <Users :size="32" />
        <div class="empty-title">{{ hasActiveFilters ? '没有匹配的账号' : '还没有账号' }}</div>
        <div class="empty-actions">
          <UiButton v-if="hasActiveFilters" size="small" @click="resetFilters">清除筛选</UiButton>
          <UiButton v-else size="small" type="primary" @click="showAddModal">
            <template #icon><Plus :size="14" /></template>
            添加账号
          </UiButton>
        </div>
      </div>

      <div v-if="pagination.itemCount > 0 && !listError" class="pagination-wrap">
        <span class="list-summary">{{ hasActiveFilters ? `匹配 ${pagination.itemCount} 个账号` : `共 ${pagination.itemCount} 个账号` }}</span>
        <UiPagination
          v-model:page="pagination.page"
          v-model:page-size="pagination.pageSize"
          :item-count="pagination.itemCount"
          :page-sizes="pagination.pageSizes"
          :show-total="false"
          :disabled="loading"
          @update:page="handlePageChange"
          @update:page-size="handlePageSizeChange"
        />
      </div>
    </section>

    <UiModal
      :show="accountToDelete !== null"
      preset="dialog"
      size="sm"
      title="删除账号"
      :content="`确定删除账号「${accountToDelete?.username || '未命名账号'}」？`"
      positive-text="删除"
      negative-text="取消"
      positive-tone="error"
      @update:show="value => { if (!value) accountToDelete = null }"
      @positive-click="confirmDeleteAccount"
    />

    <AccountModal
      ref="accountModalRef"
      v-model:show="showAccountModal"
      :account="editingAccount"
      :groups="groups"
      @submit="handleAccountSubmit"
    />

    <BatchImportModal
      v-model:show="showBatchImportModal"
      :platforms="platforms"
      :groups="groups"
      @imported="handleBatchImported"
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
import { computed, h, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { DataGrid, UiButton, UiConfirm, UiDropdown, UiInput, UiModal, UiPagination, UiSelect, UiSpinner, UiSwitch, UiTooltip, type GridColumns, type GridSortState, type SortOrder } from '../ui'
import { Activity, AlertCircle, Ellipsis, FileText, KeyRound, Pencil, Plus, RefreshCw, Search, Trash2, Upload, Users, Zap } from 'lucide-vue-next'
import { AccountModal, BatchImportModal, ExternalLink, TokensModal } from '../components'
import { accountApi, groupsApi, notifyApi, platformApi, settingsApi, signApi } from '../api'
import { useEventStream, useFormat, useViewRefresh } from '../composables'
import type { Account, AccountGroup, ApiToken, CreateTokenParams, Platform, SelectOption } from '../types'
import { buildAccountUpdate, type AccountFormSubmit } from '../utils/accountEdit'
import { getAccountStatus } from '../utils'

type StatusFilter = 'normal' | 'unhealthy' | 'disabled'
type SortKey = 'username' | 'platform' | 'group' | 'quota' | 'last_sign' | 'health'

const router = useRouter()
const { formatQuota, formatRelativeTime } = useFormat()

const accounts = ref<Account[]>([])
const groups = ref<AccountGroup[]>([])
const platforms = ref<Platform[]>([])
const initialLoading = ref(true)
const loading = ref(true)
const batchSigning = ref(false)
const batchChecking = ref(false)
const signingId = ref<number | null>(null)
const checkingId = ref<number | null>(null)
const togglingActiveId = ref<number | null>(null)
const searchKeyword = ref('')
const selectedPlatformId = ref<number | null>(null)
const selectedGroupId = ref<number | null>(null)
const selectedStatus = ref<StatusFilter | null>(null)
const checkedRowKeys = ref<number[]>([])
const bulkLoading = ref<'sign' | 'health' | 'enable' | 'disable' | 'platform' | 'group' | 'delete' | null>(null)
const bulkTargetPlatformId = ref<number | null>(null)
const bulkTargetGroupId = ref<number | null>(null)
const accountToDelete = ref<Account | null>(null)
const showAccountModal = ref(false)
const showBatchImportModal = ref(false)
const editingAccount = ref<Account | null>(null)
const accountModalRef = ref<InstanceType<typeof AccountModal> | null>(null)
const showTokensVisible = ref(false)
const tokenAccount = ref<Account | null>(null)
const tokens = ref<ApiToken[]>([])
const loadingTokens = ref(false)
const syncingTokens = ref(false)
const deletingTokenId = ref<number | null>(null)
const quotaWarningThreshold = ref(5)
const listSummary = ref({
  total: 0,
  active_count: 0,
  normal_count: 0,
  healthy_count: 0,
  unhealthy_count: 0,
  disabled_count: 0,
  pending_count: 0
})
const pagination = ref({
  page: 1,
  pageSize: 10,
  itemCount: 0,
  pageSizes: [10, 20, 50, 100]
})
const sortState = ref<{ columnKey: SortKey | null; order: SortOrder }>({
  columnKey: null,
  order: false
})
let eventRefreshTimer: number | null = null
let searchDebounceTimer: number | null = null
let listRequest = 0
let failedPage = 1
const listError = ref('')

const normalCount = computed(() => listSummary.value.normal_count || listSummary.value.healthy_count)
const unhealthyCount = computed(() => listSummary.value.unhealthy_count)
const disabledCount = computed(() => listSummary.value.disabled_count)

const platformOptions = computed<SelectOption<number>[]>(() =>
  platforms.value.map(platform => ({ label: platform.name, value: platform.id }))
)
const groupOptions = computed<SelectOption<number>[]>(() =>
  groups.value.map(group => ({ label: group.name, value: group.id }))
)
const selectedAccounts = computed(() =>
  accounts.value.filter(account => checkedRowKeys.value.includes(account.id))
)
const bulkDisabled = computed(() => !!bulkLoading.value || loading.value || !!listError.value)
const quotaWarningValue = computed(() => quotaWarningThreshold.value * 500000)
const hasActiveFilters = computed(() =>
  !!searchKeyword.value.trim() ||
  selectedPlatformId.value != null ||
  selectedGroupId.value != null ||
  selectedStatus.value != null
)

const quickStatusPills = computed(() => [
  { key: 'all', label: '全部', count: listSummary.value.total, value: null as StatusFilter | null, tone: 'default' },
  { key: 'normal', label: '正常', count: normalCount.value, value: 'normal' as StatusFilter, tone: 'success' },
  { key: 'unhealthy', label: '异常', count: unhealthyCount.value, value: 'unhealthy' as StatusFilter, tone: 'error' },
  { key: 'disabled', label: '禁用', count: disabledCount.value, value: 'disabled' as StatusFilter, tone: 'default' }
])

const getAccountRowKey = (account: Account) => account.id

const setStatusFilter = (status: StatusFilter | null) => {
  if (status === null) {
    selectedStatus.value = null
    return
  }
  selectedStatus.value = selectedStatus.value === status ? null : status
}

const resetFilters = () => {
  searchKeyword.value = ''
  selectedPlatformId.value = null
  selectedGroupId.value = null
  selectedStatus.value = null
}

const isNewApiAccount = (account: Account) => account.platform?.adapter_type !== 'http'
const getUserId = (account: Account) => account.external_user_id
  ?? (account.anyrouter_user_id != null ? String(account.anyrouter_user_id) : '-')
const getPlatformName = (account: Account) => account.platform?.name || '—'
const getPlatformUrl = (account: Account) => account.platform?.base_url || ''
const getGroupInfo = (account: Account) => account.group || groups.value.find(group => group.id === account.group_id)

const getHealthTone = (account: Account) => {
  const status = getAccountStatus(account)
  if (status === 'disabled') return 'default'
  if (status === 'unhealthy') return 'error'
  return 'success'
}

const getHealthLabel = (account: Account) => {
  const status = getAccountStatus(account)
  if (status === 'disabled') return '已禁用'
  if (status === 'unhealthy') return '异常'
  return '正常'
}

const getQuotaRatio = (account: Account) => {
  const ratio = Number.parseFloat(String(account.quota_percent || '0').replace('%', ''))
  if (Number.isNaN(ratio)) return 0
  return Math.max(0, Math.min(100, ratio))
}

const isLowQuota = (account: Account) => account.is_active
  && isNewApiAccount(account)
  && (account.cached_quota || 0) < quotaWarningValue.value

const getRowClassName = (account: Account) => {
  if (getAccountStatus(account) === 'unhealthy') return 'account-row-alert'
  if (isLowQuota(account)) return 'account-row-warning'
  return ''
}

const openAccountDetail = (account: Account) => {
  router.push(`/account/${account.id}`)
}

const showAddModal = () => {
  editingAccount.value = null
  showAccountModal.value = true
}

const showEditModal = (account: Account) => {
  editingAccount.value = account
  showAccountModal.value = true
}

const handleDeleteAccount = async (account: Account) => {
  try {
    await accountApi.delete(account.id)
    window.$notify('账号删除成功', 'success')
    await loadData()
  } catch (e: any) {
    window.$notify(e.message || '删除失败', 'error')
  }
}

const handleSign = async (account: Account) => {
  if (!account.is_active) {
    window.$notify('该账号已禁用，无法签到', 'warning', { route: `/account/${account.id}` })
    return
  }

  signingId.value = account.id
  try {
    const res: any = await signApi.sign(account.id)
    const failed = res.data?.status === 'failed'
    window.$notify(res.data?.message || (failed ? '签到失败' : '签到成功'), failed ? 'error' : 'success', { route: `/account/${account.id}` })
    await loadData()
  } catch (e: any) {
    window.$notify(e.message || '签到失败', 'error', { route: `/account/${account.id}` })
  } finally {
    signingId.value = null
  }
}

const handleBatchSign = async () => {
  batchSigning.value = true
  try {
    const res: any = await signApi.batchSign()
    window.$notify(res.message || '批量签到完成', 'success')
    await loadData()
  } catch (e: any) {
    window.$notify(e.message || '批量签到失败', 'error')
  } finally {
    batchSigning.value = false
  }
}

const handleHealthCheck = async (account: Account) => {
  checkingId.value = account.id
  try {
    await accountApi.healthCheck(account.id)
    window.$notify('健康检查完成', 'success', { route: `/account/${account.id}` })
    await loadData()
  } catch (e: any) {
    window.$notify(e.message || '健康检查失败', 'error', { route: `/account/${account.id}` })
  } finally {
    checkingId.value = null
  }
}

const handleToggleAccountActive = async (account: Account, active: boolean) => {
  if (togglingActiveId.value !== null || account.is_active === active) return

  const previousActive = account.is_active
  togglingActiveId.value = account.id
  account.is_active = active

  try {
    await accountApi.update(account.id, { is_active: active })
    window.$notify(`${active ? '启用' : '禁用'}成功`, 'success', { route: `/account/${account.id}` })
    await loadData(pagination.value.page)
  } catch (e: any) {
    account.is_active = previousActive
    window.$notify(e.message || `${active ? '启用' : '禁用'}失败`, 'error', { route: `/account/${account.id}` })
  } finally {
    togglingActiveId.value = null
  }
}

const handleBatchHealthCheck = async () => {
  batchChecking.value = true
  try {
    const res: any = await accountApi.healthCheckAll()
    const healthy = res.data?.healthy_count ?? 0
    const unhealthy = res.data?.unhealthy_count ?? 0
    const unknown = res.data?.unknown_count ?? 0
    window.$notify(`批量检查完成，正常 ${healthy}，异常 ${unhealthy}${unknown > 0 ? `，未检查 ${unknown}` : ''}`, unknown > 0 ? 'warning' : 'success')
    await loadData()
  } catch (e: any) {
    window.$notify(e.message || '批量检查失败', 'error')
  } finally {
    batchChecking.value = false
  }
}

const showTokens = async (account: Account) => {
  tokenAccount.value = account
  showTokensVisible.value = true
  loadingTokens.value = true
  try {
    const res: any = await accountApi.getTokens(account.id)
    tokens.value = res.data || []
  } catch (e: any) {
    window.$notify(e.message || '加载令牌失败', 'error')
  } finally {
    loadingTokens.value = false
  }
}

const handleSyncTokens = async () => {
  if (!tokenAccount.value) return
  syncingTokens.value = true
  try {
    await accountApi.syncTokens(tokenAccount.value.id)
    const res: any = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
    window.$notify('令牌同步成功', 'success')
  } catch (e: any) {
    window.$notify(e.message || '同步失败', 'error')
  } finally {
    syncingTokens.value = false
  }
}

const handleDeleteToken = async (token: ApiToken) => {
  if (!tokenAccount.value) return
  deletingTokenId.value = token.token_id
  try {
    await accountApi.deleteToken(tokenAccount.value.id, token.token_id)
    const res: any = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
    window.$notify('令牌删除成功', 'success')
  } catch (e: any) {
    window.$notify(e.message || '删除失败', 'error')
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
    const res: any = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
    window.$notify('令牌创建成功', 'success')
    done?.(true)
    return true
  } catch (e: any) {
    window.$notify(e.message || '创建失败', 'error')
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
    const res: any = await accountApi.getTokens(tokenAccount.value.id)
    tokens.value = res.data || []
    window.$notify('令牌更新成功', 'success')
    done?.(true)
    return true
  } catch (e: any) {
    window.$notify(e.message || '更新失败', 'error')
    done?.(false)
    return false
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
      window.$notify('账号更新成功', 'success')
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
        // New API 平台也支持令牌凭证（PAT / refresh token），auth_type 为
        // none/cookie 时后端回落到旧的 session cookie 方案
        if (data.auth_type && data.auth_type !== 'none') {
          payload.auth_type = data.auth_type
          payload.auth_data = data.auth_data
        }
      }

      const res: any = await accountApi.create(payload)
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
    window.$notify(e.message || '保存失败', 'error')
  } finally {
    accountModalRef.value?.setSubmitting(false)
  }
}
const handleBatchImported = async () => {
  await loadData(1)
}

const clearSelection = () => {
  checkedRowKeys.value = []
}

const handleCheckedRowKeysChange = (keys: Array<string | number>) => {
  checkedRowKeys.value = keys.map(key => Number(key)).filter(key => !Number.isNaN(key))
}

const BULK_CONCURRENCY = 8

const runBulkActions = async (
  items: Account[],
  action: (account: Account) => Promise<unknown>
): Promise<PromiseSettledResult<unknown>[]> => {
  const results: PromiseSettledResult<unknown>[] = new Array(items.length)
  let nextIndex = 0

  const worker = async () => {
    while (nextIndex < items.length) {
      const currentIndex = nextIndex++
      try {
        results[currentIndex] = {
          status: 'fulfilled',
          value: await action(items[currentIndex])
        }
      } catch (reason) {
        results[currentIndex] = {
          status: 'rejected',
          reason
        }
      }
    }
  }

  const workerCount = Math.min(BULK_CONCURRENCY, items.length)
  await Promise.all(Array.from({ length: workerCount }, () => worker()))
  return results
}

const runBulkOperation = async (
  loadingKey: NonNullable<typeof bulkLoading.value>,
  items: Account[],
  action: (account: Account) => Promise<unknown>,
  successMessage: (successCount: number, failCount: number, skippedCount: number) => string,
  skippedPredicate?: (account: Account) => boolean
) => {
  if (items.length === 0) {
    window.$notify('请先选择账号', 'warning')
    return
  }

  bulkLoading.value = loadingKey
  try {
    const executable = skippedPredicate ? items.filter(account => !skippedPredicate(account)) : items
    const skippedCount = items.length - executable.length

    const results = await runBulkActions(executable, action)
    const successCount = results.filter(result => result.status === 'fulfilled').length
    const failCount = results.length - successCount

    window.$notify(
      successMessage(successCount, failCount, skippedCount),
      failCount > 0 ? 'warning' : 'success'
    )
    await loadData()
    if (loadingKey === 'delete') {
      clearSelection()
    }
  } catch (e: any) {
    window.$notify(e.message || '批量操作失败', 'error')
  } finally {
    bulkLoading.value = null
  }
}

const handleSelectedSign = async () => {
  await runBulkOperation(
    'sign',
    selectedAccounts.value,
    account => signApi.sign(account.id),
    (successCount, failCount, skippedCount) =>
      `批量签到完成，成功 ${successCount}，失败 ${failCount}${skippedCount > 0 ? `，跳过 ${skippedCount}` : ''}`,
    account => !account.is_active
  )
}

const handleSelectedHealthCheck = async () => {
  await runBulkOperation(
    'health',
    selectedAccounts.value,
    account => accountApi.healthCheck(account.id),
    (successCount, failCount) => `健康检查完成，成功 ${successCount}，失败 ${failCount}`
  )
}

const handleBulkToggleActive = async (active: boolean) => {
  await runBulkOperation(
    active ? 'enable' : 'disable',
    selectedAccounts.value,
    account => accountApi.update(account.id, { is_active: active }),
    (successCount, failCount) => `${active ? '启用' : '禁用'}完成，成功 ${successCount}，失败 ${failCount}`
  )
}

const handleBulkMovePlatform = async () => {
  if (!bulkTargetPlatformId.value) {
    window.$notify('请先选择目标平台', 'warning')
    return
  }

  await runBulkOperation(
    'platform',
    selectedAccounts.value,
    account => accountApi.update(account.id, { platform_id: bulkTargetPlatformId.value }),
    (successCount, failCount) => `平台迁移完成，成功 ${successCount}，失败 ${failCount}`
  )
}

const handleBulkAssignGroup = async () => {
  await runBulkOperation(
    'group',
    selectedAccounts.value,
    account => accountApi.update(account.id, { group_id: bulkTargetGroupId.value || 0 }),
    (successCount, failCount) => `分组更新完成，成功 ${successCount}，失败 ${failCount}`
  )
}

const handleBulkDelete = async () => {
  await runBulkOperation(
    'delete',
    selectedAccounts.value,
    account => accountApi.delete(account.id),
    (successCount, failCount) => `批量删除完成，成功 ${successCount}，失败 ${failCount}`
  )
}

const loadMeta = async () => {
  const [groupsRes, platformsRes, settingsRes] = await Promise.allSettled([
    groupsApi.getList(),
    platformApi.getList(),
    settingsApi.get()
  ])

  if (groupsRes.status === 'fulfilled') {
    groups.value = groupsRes.value.data || []
  } else {
    groups.value = []
    console.error('Failed to load groups:', groupsRes.reason)
  }

  if (platformsRes.status === 'fulfilled') {
    platforms.value = platformsRes.value.data || []
  } else {
    platforms.value = []
    console.error('Failed to load platforms:', platformsRes.reason)
  }

  if (settingsRes.status === 'fulfilled') {
    quotaWarningThreshold.value = settingsRes.value.data?.quota_warning_threshold ?? 5
  } else {
    console.error('Failed to load settings:', settingsRes.reason)
  }
}

const loadData = async (page = pagination.value.page) => {
  const request = ++listRequest
  loading.value = true
  listError.value = ''
  try {
    const params: {
      page: number
      size: number
      keyword?: string
      platform_id?: number
      group_id?: number
      status?: StatusFilter
      sort_by?: SortKey
      sort_order?: 'asc' | 'desc'
    } = {
      page,
      size: pagination.value.pageSize
    }

    const keyword = searchKeyword.value.trim()
    if (keyword) {
      params.keyword = keyword
    }
    if (selectedPlatformId.value != null) {
      params.platform_id = selectedPlatformId.value
    }
    if (selectedGroupId.value != null) {
      params.group_id = selectedGroupId.value
    }
    if (selectedStatus.value) {
      params.status = selectedStatus.value
    }
    if (sortState.value.columnKey && sortState.value.order) {
      params.sort_by = sortState.value.columnKey
      params.sort_order = sortState.value.order === 'ascend' ? 'asc' : 'desc'
    }

    const res: any = await accountApi.getList(params)
    if (request !== listRequest) return
    const responseData = res.data || {}
    const total = responseData.total || 0
    const totalPages = Math.max(1, Math.ceil(total / params.size))

    if (total && page > totalPages) {
      await loadData(totalPages)
      return
    }

    accounts.value = responseData.items || []
    pagination.value.page = Math.min(page, totalPages)
    pagination.value.itemCount = total
    listSummary.value = responseData.summary || {
      total: total,
      active_count: 0,
      normal_count: 0,
      healthy_count: 0,
      unhealthy_count: 0,
      disabled_count: 0,
      pending_count: 0
    }
  } catch (e: any) {
    if (request === listRequest) {
      failedPage = page
      listError.value = e instanceof Error ? e.message || '加载账号数据失败' : '加载账号数据失败'
    }
  } finally {
    if (request === listRequest) loading.value = false
  }
}

const handleRefresh = async () => {
  await loadMeta()
  await loadData(pagination.value.page)
}

const handlePageChange = (page: number) => {
  void loadData(page)
}

const handlePageSizeChange = (pageSize: number) => {
  pagination.value.pageSize = pageSize
  void loadData(1)
}

const getSortOrder = (columnKey: SortKey): SortOrder =>
  sortState.value.columnKey === columnKey ? sortState.value.order : false

const handleSorterChange = (sorter: GridSortState | GridSortState[] | null) => {
  const nextSorter = Array.isArray(sorter) ? (sorter[0] ?? null) : sorter

  if (!nextSorter?.columnKey || !nextSorter.order) {
    sortState.value = { columnKey: null, order: false }
    void loadData(1)
    return
  }

  sortState.value = {
    columnKey: String(nextSorter.columnKey) as SortKey,
    order: nextSorter.order
  }
  void loadData(1)
}

const confirmDeleteAccount = () => {
  const account = accountToDelete.value
  if (account) void handleDeleteAccount(account)
  accountToDelete.value = null
}

const columns = computed<GridColumns<Account>>(() => [
  {
    type: 'selection',
    width: 38,
  },
  {
    title: '账号',
    key: 'username',
    width: 172,
    ellipsis: { tooltip: true },
    sorter: 'default',
    sortOrder: getSortOrder('username'),
    render: account =>
      h('div', { class: 'account-cell' }, [
        h('span', { class: 'account-avatar-mini', 'aria-hidden': 'true' }, (account.username || 'U')[0].toUpperCase()),
        h('div', { class: 'account-info' }, [
          h('div', { class: 'account-name-row' }, [
            h(RouterLink, { class: 'account-name', to: `/account/${account.id}`, title: account.username }, { default: () => account.username || '未命名账号' }),
            account.note
              ? h(
                  UiTooltip,
                  null,
                  {
                    trigger: () =>
                      h('span', { class: 'note-badge' }, [
                        h(FileText, { size: 12 })
                      ]),
                    default: () => account.note
                  }
                )
              : null
          ]),
          h('div', { class: 'account-sub' }, `ID ${getUserId(account)}`)
        ])
      ])
  },
  {
    title: '平台',
    key: 'platform',
    width: 148,
    ellipsis: { tooltip: true },
    sorter: 'default',
    sortOrder: getSortOrder('platform'),
    render: account => h(ExternalLink, {
      href: getPlatformUrl(account),
      label: getPlatformName(account)
    })
  },
  {
    title: '分组',
    key: 'group',
    width: 88,
    ellipsis: { tooltip: true },
    sorter: 'default',
    sortOrder: getSortOrder('group'),
    render: account => {
      const group = getGroupInfo(account)
      return group
        ? h('span', { class: 'group-tag' }, group.name)
        : h('span', { class: 'muted' }, '—')
    }
  },
  {
    title: '额度',
    key: 'quota',
    width: 155,
    sorter: 'default',
    sortOrder: getSortOrder('quota'),
    render: account => {
      if (!isNewApiAccount(account)) return h('span', { class: 'muted' }, '不适用')
      return h('div', { class: 'quota-cell' }, [
        h('div', { class: 'quota-main' }, [
          isLowQuota(account)
            ? h(
                UiTooltip,
                null,
                {
                  trigger: () =>
                    h('span', { class: 'quota-alert-icon' }, [
                      h(AlertCircle, { size: 12 })
                    ]),
                  default: () => `低于告警阈值 $${quotaWarningThreshold.value.toFixed(2)}`
                }
              )
            : null,
          h('span', { class: ['quota-value', isLowQuota(account) ? 'danger' : ''] }, formatQuota(account.cached_quota || 0)),
          h('span', { class: 'quota-sub' }, `/${formatQuota((account.cached_quota || 0) + (account.cached_used_quota || 0))}`)
        ]),
        h('div', { class: 'quota-bar' }, [
          h('div', { class: ['quota-bar-fill', isLowQuota(account) ? 'danger' : ''], style: { width: `${getQuotaRatio(account)}%` } })
        ])
      ])
    }
  },
  {
    title: '最近签到',
    key: 'last_sign',
    width: 100,
    sorter: 'default',
    sortOrder: getSortOrder('last_sign'),
    render: account => {
      if (!account.last_sign) return h('span', { class: 'muted' }, '未签到')
      const tone = account.last_sign.success ? 'success' : 'error'
      return h('div', { class: 'sign-cell' }, [
        h('span', { class: `tag-dot ${tone}` }),
        h('span', {}, formatRelativeTime(account.last_sign.time))
      ])
    }
  },
  {
    title: '状态',
    key: 'health',
    width: 119,
    sorter: 'default',
    sortOrder: getSortOrder('health'),
    render: account =>
      h('div', { class: 'status-cell' }, [
        h('span', { class: `tag ${getHealthTone(account)}` }, getHealthLabel(account)),
        h(UiSwitch, {
          size: 'small',
          value: account.is_active,
          'aria-label': `启用账号 ${account.username || account.id}`,
          disabled: togglingActiveId.value !== null && togglingActiveId.value !== account.id,
          loading: togglingActiveId.value === account.id,
          onClick: (event: MouseEvent) => event.stopPropagation(),
          'onUpdate:value': (value: boolean) => handleToggleAccountActive(account, value)
        })
      ])
  },
  {
    title: '操作',
    key: 'actions',
    width: 120,
    align: 'right',
    render: account => h('div', { class: 'actions' }, [
      h(UiButton, {
        size: 'tiny', quaternary: true, disabled: !account.is_active,
        loading: signingId.value === account.id, onClick: () => handleSign(account)
      }, { default: () => '签到' }),
      h(UiDropdown, {
        options: [
          { label: '账号详情', key: 'details', icon: Users },
          { label: '编辑账号', key: 'edit', icon: Pencil },
          { label: '健康检查', key: 'health', icon: Activity, disabled: checkingId.value === account.id },
          ...(isNewApiAccount(account) ? [{ label: '管理令牌', key: 'tokens', icon: KeyRound }] : []),
          { type: 'divider' as const },
          { label: '删除账号', key: 'delete', icon: Trash2, tone: 'error' as const }
        ],
        onSelect: (key: string | number) => {
          if (key === 'details') openAccountDetail(account)
          if (key === 'edit') showEditModal(account)
          if (key === 'health') void handleHealthCheck(account)
          if (key === 'tokens') void showTokens(account)
          if (key === 'delete') accountToDelete.value = account
        }
      }, { default: () => h(UiButton, { size: 'tiny', quaternary: true, title: '更多操作', 'aria-label': '更多操作' }, { icon: () => h(Ellipsis, { size: 16 }) }) })
    ])
  }
])

onMounted(async () => {
  try {
    await Promise.all([loadMeta(), loadData(1)])
  } finally {
    initialLoading.value = false
  }
})

watch(accounts, (list) => {
  const validKeys = new Set(list.map(account => account.id))
  checkedRowKeys.value = checkedRowKeys.value.filter(key => validKeys.has(key))
}, { deep: true })

watch([selectedPlatformId, selectedGroupId, selectedStatus, () => searchKeyword.value.trim()], (next, previous) => {
  if (searchDebounceTimer !== null) {
    window.clearTimeout(searchDebounceTimer)
    searchDebounceTimer = null
  }
  const filterChanged = next[0] !== previous[0] || next[1] !== previous[1] || next[2] !== previous[2]
  if (filterChanged || !next[3]) {
    void loadData(1)
    return
  }
  searchDebounceTimer = window.setTimeout(() => {
    searchDebounceTimer = null
    void loadData(1)
  }, 250)
})

useEventStream((event) => {
  if (!['sign_completed', 'health_changed', 'account_changed'].includes(event.type)) return
  if (eventRefreshTimer !== null) return
  eventRefreshTimer = window.setTimeout(async () => {
    eventRefreshTimer = null
    await loadData(pagination.value.page)
  }, 600)
})

onUnmounted(() => {
  listRequest++
  if (eventRefreshTimer !== null) {
    window.clearTimeout(eventRefreshTimer)
  }
  if (searchDebounceTimer !== null) {
    window.clearTimeout(searchDebounceTimer)
  }
})

useViewRefresh(() => handleRefresh())
</script>

<style scoped>
.accounts-card { min-width: 0; }
.accounts-toolbar .list-filters { flex: 0 1 610px; }
@media (min-width: 1024px) { .accounts-toolbar .list-filters { justify-content: flex-end; } }
.bulk-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin: 8px 14px; padding: 8px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface-hover); }
.bulk-bar-info { color: var(--signal-deep); white-space: nowrap; }
.bulk-bar-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }
.bulk-select { width: 110px; }
.table-wrap { min-width: 0; }
.table-wrap :deep(.grid__td) { height: 56px; }
.table-wrap :deep(.grid__th) { color: var(--ink-muted); font-weight: 600; }
.loading-state, .empty-state { display: grid; justify-items: center; align-content: center; gap: 8px; min-height: 210px; padding: 20px; text-align: center; }
.loading-text, .empty-state > svg { color: var(--ink-muted); }
.empty-title { color: var(--ink-max); font-weight: 650; overflow-wrap: anywhere; }
.empty-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 7px; margin-top: 4px; }
.pagination-wrap { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; padding: 10px 16px; border-top: 1px solid var(--line-faint); }
.accounts-page :deep(.account-cell) { display: flex; align-items: center; gap: 9px; min-width: 0; }
.accounts-page :deep(.account-avatar-mini) { display: grid; place-items: center; width: 31px; height: 31px; flex: none; border-radius: 8px; background: var(--surface-active); color: var(--signal-deep); font-weight: 660; }
.accounts-page :deep(.account-info), .accounts-page :deep(.account-name-row) { min-width: 0; }
.accounts-page :deep(.account-name-row) { display: flex; align-items: center; gap: 4px; }
.accounts-page :deep(.account-name) { color: var(--ink-max); font-weight: 620; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.accounts-page :deep(.account-name:hover) { color: var(--signal-deep); text-decoration: underline; text-underline-offset: 3px; }
.accounts-page :deep(.account-sub) { overflow: hidden; color: var(--ink-muted); font-family: var(--font-mono); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.accounts-page :deep(.note-badge) { display: inline-flex; padding: 2px; color: var(--ink-muted); }
.accounts-page :deep(.group-tag) { display: inline-block; max-width: 100%; overflow: hidden; padding: 2px 6px; border-radius: 5px; background: var(--surface-sunken); color: var(--ink); text-overflow: ellipsis; white-space: nowrap; font-size: 11px; }
.accounts-page :deep(.muted) { color: var(--ink-muted); }
.accounts-page :deep(.quota-cell) { display: grid; gap: 4px; }
.accounts-page :deep(.quota-main) { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 3px; font-variant-numeric: tabular-nums; }
.accounts-page :deep(.quota-alert-icon) { display: inline-flex; color: var(--warn); }
.accounts-page :deep(.quota-value) { color: var(--ink-max); font-weight: 640; }
.accounts-page :deep(.quota-value.danger) { color: var(--warn); }
.accounts-page :deep(.quota-sub) { color: var(--ink-muted); font-size: 11px; }
.accounts-page :deep(.quota-bar) { height: 3px; border-radius: 3px; overflow: hidden; background: var(--surface-sunken); }
.accounts-page :deep(.quota-bar-fill) { height: 100%; background: var(--signal); }
.accounts-page :deep(.quota-bar-fill.danger) { background: var(--warn); }
.accounts-page :deep(.sign-cell), .accounts-page :deep(.status-cell) { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
.accounts-page :deep(.status-cell) { justify-content: space-between; }
.accounts-page :deep(.tag-dot) { width: 6px; height: 6px; flex: none; border-radius: 50%; }
.accounts-page :deep(.tag-dot.success) { background: var(--ok); }
.accounts-page :deep(.tag-dot.error) { background: var(--bad); }
.accounts-page :deep(.tag) { display: inline-flex; padding: 2px 6px; border-radius: 5px; color: var(--ink-muted); background: var(--surface-sunken); font-size: 11px; }
.accounts-page :deep(.tag.success) { background: var(--ok-wash); color: var(--ok); }
.accounts-page :deep(.tag.error) { background: var(--bad-wash); color: var(--bad); }
.accounts-page :deep(.actions) { display: flex; align-items: center; justify-content: flex-end; gap: 3px; }
@media (max-width: 600px) {
  .bulk-bar { margin-inline: 10px; }
  .pagination-wrap { padding-inline: 10px; }
}
</style>
