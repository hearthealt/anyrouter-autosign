<template>
  <UiModal v-model:show="visible" title="API 令牌" :width="660" :mask-closable="false">
    <div class="tokens-toolbar">
      <div class="tokens-stats">
        <strong v-if="account?.username" class="tokens-account" :title="account.username">{{ account.username }}</strong>
        <span class="tokens-label">{{ tokens.length }} 个令牌</span>
      </div>
      <div class="tokens-actions">
        <UiButton size="small" type="primary" @click="openAddDrawer">
          <template #icon><Plus /></template>
          添加令牌
        </UiButton>
        <UiButton size="small" secondary @click="$emit('sync')" :loading="syncing">
          <template #icon><RefreshCw /></template>
          同步令牌
        </UiButton>
      </div>
    </div>

    <UiLoading :show="loading">
      <div v-if="tokens.length > 0" class="tokens-list">
        <div v-for="token in tokens" :key="token.id" class="token-card">
          <div class="token-header">
            <div class="token-name">{{ token.name || '未命名令牌' }}</div>
            <div class="token-quota">
              <span class="quota-used">已用 {{ formatQuota(token.used_quota) }}</span>
              <UiTag v-if="token.unlimited_quota" size="tiny" :bordered="false" type="success">无限</UiTag>
              <UiTag v-else size="tiny" :bordered="false" type="info">{{ formatQuota(token.used_quota + token.remain_quota) }}</UiTag>
            </div>
          </div>
          <div v-if="token.model_limits" class="token-models">
            <UiTag
              v-for="model in parseModels(token.model_limits)"
              :key="model"
              size="tiny"
              :bordered="false"
            >
              {{ model }}
            </UiTag>
          </div>
          <div class="token-key-row">
            <code class="token-key">{{ renderKey(token) }}</code>
            <div class="token-actions">
              <UiButton size="tiny" quaternary :aria-label="revealed.has(token.token_id) ? '隐藏令牌' : '显示明文'" :title="revealed.has(token.token_id) ? '隐藏令牌' : '显示明文'" @click="toggleReveal(token)">
                <template #icon>
                  <component :is="revealed.has(token.token_id) ? EyeOff : Eye" :size="14" />
                </template>
              </UiButton>
              <UiButton size="tiny" quaternary title="复制令牌" aria-label="复制令牌" @click="copyToken(token.key)">
                <template #icon><Copy :size="14" /></template>
              </UiButton>
              <UiButton size="tiny" quaternary title="编辑令牌" aria-label="编辑令牌" @click="openEditDrawer(token)">
                <template #icon><Pencil :size="14" /></template>
              </UiButton>
              <UiConfirm @positive-click="$emit('delete', token)">
                <template #trigger>
                  <UiButton size="tiny" quaternary title="删除令牌" aria-label="删除令牌" :loading="deletingId === token.token_id" style="color: var(--error-color);">
                    <template #icon><Trash2 :size="14" /></template>
                  </UiButton>
                </template>
                确定删除该令牌吗？
              </UiConfirm>
            </div>
          </div>
        </div>
      </div>
      <div v-else class="tokens-empty">暂无 API 令牌</div>
    </UiLoading>
  </UiModal>

  <!-- 添加/编辑令牌抽屉 -->
  <UiDrawer v-model:show="showDrawer" :width="400" :title="editingToken ? '编辑令牌' : '添加令牌'">
    <div class="token-form">
      <div class="form-item">
        <label class="form-label">令牌名称 <span class="required">*</span></label>
        <UiInput v-model:value="tokenForm.name" placeholder="请输入令牌名称" />
      </div>
      <div class="form-item">
        <label class="form-label">额度设置</label>
        <UiSwitch v-model:value="tokenForm.unlimited_quota">
          <template #checked>无限额度</template>
          <template #unchecked>限制额度</template>
        </UiSwitch>
      </div>
      <div class="form-item" v-if="!tokenForm.unlimited_quota">
        <label class="form-label">剩余额度</label>
        <UiNumberInput v-model:value="tokenForm.remain_quota" :min="0" :step="100000" style="width: 100%;">
          <template #suffix>（约 ${{ (tokenForm.remain_quota / 500000).toFixed(2) }}）</template>
        </UiNumberInput>
      </div>
      <div class="form-item">
        <label class="form-label">过期时间</label>
        <UiSelect
          v-model:value="tokenForm.expired_time"
          :options="expireOptions"
          placeholder="选择过期时间"
        />
      </div>
      <div class="form-item">
        <label class="form-label">模型限制</label>
        <UiSwitch v-model:value="tokenForm.model_limits_enabled">
          <template #checked>启用限制</template>
          <template #unchecked>不限制</template>
        </UiSwitch>
      </div>
      <div class="form-item" v-if="tokenForm.model_limits_enabled">
        <label class="form-label">可用模型</label>
        <UiSelect
          v-model:value="tokenForm.model_limits_array"
          multiple
          filterable
          :options="availableModelOptions"
          :loading="loadingModels"
          placeholder="选择可用模型"
        />
      </div>
      <div class="form-item">
        <label class="form-label">分组</label>
        <UiSelect
          v-model:value="tokenForm.group"
          :options="tokenGroupOptions"
          :loading="loadingTokenGroups"
          placeholder="选择分组"
        />
      </div>
      <div class="form-item">
        <label class="form-label">IP 白名单（可选）</label>
        <UiInput v-model:value="tokenForm.allow_ips" placeholder="留空表示不限制，多个 IP 用逗号分隔" />
      </div>
    </div>
    <template #footer>
      <UiButton size="small" @click="showDrawer = false">取消</UiButton>
      <UiButton size="small" type="primary" @click="handleSaveToken" :loading="savingToken">
        {{ editingToken ? '保存修改' : '创建令牌' }}
      </UiButton>
    </template>
  </UiDrawer>
</template>

<script setup lang="ts">
import { UiButton, UiConfirm, UiDrawer, UiInput, UiLoading, UiModal, UiNumberInput, UiSelect, UiSwitch, UiTag } from '../../ui'
import { ref, computed, watch } from 'vue'
import { Copy, Eye, EyeOff, Pencil, Plus, RefreshCw, Trash2 } from 'lucide-vue-next'
import { accountApi } from '../../api'
import { useClipboard, useFormat } from '../../composables'
import type { Account, ApiToken, SelectOption, CreateTokenParams } from '../../types'

const props = defineProps<{
  show: boolean
  account: Account | null
  tokens: ApiToken[]
  loading: boolean
  syncing: boolean
  deletingId: number | null
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  sync: []
  delete: [token: ApiToken]
  create: [data: CreateTokenParams, done: (success: boolean) => void]
  edit: [tokenId: number, data: CreateTokenParams, done: (success: boolean) => void]
}>()

const { copyToken: copyToClipboard } = useClipboard()
const { formatQuota } = useFormat()

const visible = computed({
  get: () => props.show,
  set: (val) => emit('update:show', val)
})

// 抽屉状态
const showDrawer = ref(false)
const editingToken = ref<ApiToken | null>(null)
const savingToken = ref(false)

// 表单数据
const tokenForm = ref({
  name: '',
  remain_quota: 500000,
  expired_time: -1,
  unlimited_quota: false,
  model_limits_enabled: false,
  model_limits_array: [] as string[],
  group: 'default',
  allow_ips: ''
})

// 选项数据
const loadingModels = ref(false)
const loadingTokenGroups = ref(false)
const availableModelOptions = ref<SelectOption<string>[]>([])
const tokenGroupOptions = ref<SelectOption<string>[]>([])

const expireOptions = [
  { label: '永不过期', value: -1 },
  { label: '1 小时', value: 1 },
  { label: '1 天', value: 24 },
  { label: '7 天', value: 24 * 7 },
  { label: '30 天', value: 24 * 30 },
  { label: '90 天', value: 24 * 90 },
  { label: '365 天', value: 24 * 365 }
]

const revealed = ref(new Set<number>())

const toggleReveal = (token: ApiToken) => {
  const next = new Set(revealed.value)
  if (next.has(token.token_id)) next.delete(token.token_id)
  else next.add(token.token_id)
  revealed.value = next
}

const renderKey = (token: ApiToken) => {
  const key = token.key || ''
  if (revealed.value.has(token.token_id)) return `sk-${key}`
  return `sk-${key.slice(0, 8)}...${key.slice(-4)}`
}

watch(() => props.show, (val) => {
  if (!val) revealed.value = new Set()
})

const copyToken = (key: string) => {
  copyToClipboard(key)
}

const parseModels = (modelLimits: string): string[] => {
  if (!modelLimits) return []
  return modelLimits.split(',').map(m => m.trim()).filter(m => m)
}

// 加载可用模型
const loadAvailableModels = async () => {
  if (!props.account) return
  loadingModels.value = true
  try {
    const res = await accountApi.getAvailableModels(props.account.id)
    const models = res.data || []
    availableModelOptions.value = models.map((m: string) => ({ label: m, value: m }))
  } catch (e) {
    console.error('Failed to load models:', e)
  } finally {
    loadingModels.value = false
  }
}

// 加载令牌分组
const loadTokenGroups = async () => {
  if (!props.account) return
  loadingTokenGroups.value = true
  try {
    const res = await accountApi.getAccountGroups(props.account.id)
    const groupsData = res.data || {}
    tokenGroupOptions.value = Object.entries(groupsData).map(([key, val]: [string, any]) => ({
      label: `${key} - ${val.desc || ''}`,
      value: key
    }))
  } catch (e) {
    console.error('Failed to load token groups:', e)
  } finally {
    loadingTokenGroups.value = false
  }
}

// 重置表单
const resetForm = () => {
  editingToken.value = null
  tokenForm.value = {
    name: '',
    remain_quota: 500000,
    expired_time: -1,
    unlimited_quota: false,
    model_limits_enabled: false,
    model_limits_array: [],
    group: 'default',
    allow_ips: ''
  }
}

// 打开添加抽屉
const openAddDrawer = () => {
  resetForm()
  showDrawer.value = true
}

// 打开编辑抽屉
const openEditDrawer = (token: ApiToken) => {
  editingToken.value = token
  tokenForm.value = {
    name: token.name || '',
    remain_quota: token.remain_quota ?? 500000,
    expired_time: token.expired_time ?? -1,
    unlimited_quota: token.unlimited_quota || false,
    model_limits_enabled: token.model_limits_enabled || false,
    model_limits_array: token.model_limits ? token.model_limits.split(',').filter(m => m.trim()) : [],
    group: token.group || 'default',
    allow_ips: token.allow_ips || ''
  }
  showDrawer.value = true
}

// 保存令牌
const handleSaveToken = async () => {
  if (!tokenForm.value.name.trim()) {
    window.$notify('请输入令牌名称', 'warning')
    return
  }

  savingToken.value = true
  const formData: CreateTokenParams = {
    name: tokenForm.value.name,
    remain_quota: tokenForm.value.remain_quota,
    expired_time: tokenForm.value.expired_time,
    unlimited_quota: tokenForm.value.unlimited_quota,
    model_limits_enabled: tokenForm.value.model_limits_enabled,
    model_limits: tokenForm.value.model_limits_array.join(','),
    allow_ips: tokenForm.value.allow_ips,
    group: tokenForm.value.group
  }

  try {
    const success = await new Promise<boolean>((resolve) => {
      if (editingToken.value) {
        emit('edit', editingToken.value.token_id, formData, resolve)
      } else {
        emit('create', formData, resolve)
      }
    })

    if (!success) {
      return
    }

    showDrawer.value = false
    resetForm()
  } finally {
    savingToken.value = false
  }
}

// 监听抽屉打开
watch(showDrawer, (val) => {
  if (val) {
    loadAvailableModels()
    loadTokenGroups()
  }
})
</script>

<style scoped>
.tokens-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 14px; margin-bottom: 12px; }
.tokens-stats { display: flex; align-items: baseline; gap: 8px; min-width: 0; font-size: var(--fn-sm); }
.tokens-account { min-width: 0; overflow: hidden; color: var(--ink-strong); text-overflow: ellipsis; white-space: nowrap; }
.tokens-label { flex: none; color: var(--ink-muted); font-variant-numeric: tabular-nums; }
.tokens-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.tokens-list { border: 1px solid var(--line-faint); border-radius: var(--r-md); }
.token-card { padding: 10px 12px; }
.token-card + .token-card { border-top: 1px solid var(--line-faint); }
.token-header { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); margin-bottom: 8px; }
.token-name { min-width: 0; overflow-wrap: anywhere; color: var(--ink-strong); font-size: var(--fn-sm); font-weight: var(--weight-semibold); }
.token-quota { display: inline-flex; flex: none; align-items: center; gap: 7px; }
.quota-used { color: var(--ink-faint); font-family: var(--font-mono); font-size: 10px; }
.token-models { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 9px; }
.token-key-row { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); padding-top: 10px; border-top: 1px solid var(--line-faint); }
.token-key { max-width: 100%; min-width: 0; overflow: hidden; color: var(--signal-deep); font-family: var(--font-mono); font-size: var(--fn-xs); text-overflow: ellipsis; white-space: nowrap; }
.token-actions { display: flex; flex: 0 0 auto; gap: 2px; }
.tokens-empty { padding: 24px 10px; color: var(--ink-muted); font-size: var(--fn-sm); text-align: center; }
.token-form { display: grid; gap: 12px; }
.form-item { display: flex; flex-direction: column; gap: 5px; }
.form-label { color: var(--ink-muted); font-size: var(--fn-xs); font-weight: var(--weight-semibold); }
.required { margin-left: 2px; color: var(--bad); }
@media (max-width: 560px) {
  .tokens-toolbar { align-items: stretch; flex-direction: column; }
  .tokens-actions { display: grid; grid-template-columns: 1fr 1fr; }
  .token-header, .token-key-row { align-items: flex-start; flex-direction: column; }
  .token-actions { align-self: stretch; justify-content: flex-end; }
}
</style>
