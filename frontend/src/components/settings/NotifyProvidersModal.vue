<template>
  <UiModal
    :show="true"
    title="发件配置"
    :width="540"
    :mask-closable="false"
    :closable="!busy"
    :close-on-esc="!busy"
    @update:show="!$event && emit('close')"
  >
    <form :id="formId" class="provider-fields" autocomplete="off" @submit.prevent="saveProvider">
      <div class="provider-picker">
        <UiSegment :value="kind" :options="options" aria-label="发件方式" size="small" @update:value="selectKind" />
        <UiTag v-if="current" class="provider-source" size="small" :type="current.ready ? 'success' : 'default'">
          {{ current.ready ? (current.overridden ? '系统设置' : '.env') : '未配置' }}
        </UiTag>
      </div>
      <div v-for="field in fields" :key="field.key" class="provider-field">
        <label :for="`notify-provider-${field.key}`">{{ field.label }}</label>
        <div class="field-actions">
          <UiInput
            :id="`notify-provider-${field.key}`"
            v-model:value="draft.values[field.key]"
            :type="field.secret ? 'password' : field.key === 'smtp_from' ? 'email' : field.key === 'detail_origin' ? 'url' : 'text'"
            :inputmode="field.key === 'smtp_port' ? 'numeric' : undefined"
            :maxlength="field.key === 'smtp_port' ? 5 : undefined"
            :placeholder="draft.cleared.has(field.key) ? '保存后清除' : current?.secrets[field.key] ? '已设置，留空保留' : field.key === 'detail_origin' ? 'https://你的面板域名' : undefined"
            :disabled="busy"
            :aria-label="field.label"
            autocomplete="off"
            size="small"
            @update:value="draft.cleared.delete(field.key)"
          />
          <UiButton
            v-if="field.clearable && current?.secrets[field.key] && !draft.cleared.has(field.key)"
            size="small"
            :disabled="busy"
            :aria-label="`清除 ${field.label}`"
            @click="clearSecret(field.key)"
          >清除</UiButton>
        </div>
      </div>
      <div v-if="callbackUrl" class="provider-field">
        <div class="callback-heading">
          <label for="notify-callback-url">{{ callbackOrigin ? '回调地址' : '回调路径' }}</label>
          <ExternalLink class="callback-link" :href="testAccountUrl" label="微信测试号后台 ↗" />
        </div>
        <div class="field-actions">
          <input id="notify-callback-url" class="callback-address" :value="callbackUrl" readonly />
          <UiButton size="small" @click="copyUrl(callbackUrl)">复制</UiButton>
        </div>
        <span v-if="!callbackOrigin" class="callback-note">本地联调用公网 HTTPS 地址加此路径，并将请求转发到本地后端。</span>
      </div>
    </form>
    <template #footer>
      <UiConfirm v-if="current?.overridden" :disabled="busy" @positive-click="resetProvider">
        <template #trigger>
          <UiButton size="small" :disabled="busy">恢复 .env</UiButton>
        </template>
        清除系统设置中保存的发件配置？
      </UiConfirm>
      <UiButton type="primary" size="small" native-type="submit" :form="formId" :loading="busy">保存</UiButton>
    </template>
  </UiModal>
</template>

<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { notifyProviderApi } from '../../api'
import { useClipboard } from '../../composables/useClipboard'
import type { NotifyProviders, NotifyProviderStatus, NotifyProviderType } from '../../types'
import { apiError } from '../../utils/apiError'
import { UiButton, UiConfirm, UiInput, UiModal, UiSegment, UiTag } from '../../ui'
import ExternalLink from '../common/ExternalLink.vue'

const props = defineProps<{
  initialKind: NotifyProviderType
  providers: NotifyProviders | null
}>()
const emit = defineEmits<{
  close: []
  saved: [kind: NotifyProviderType, value: NotifyProviderStatus]
}>()

type Field = { key: string; label: string; secret?: boolean; clearable?: boolean }
const providerOptions = [{ value: 'qq_email', label: '邮箱' }, { value: 'wechat_mp_managed', label: '微信公众号' }]
const testAccountUrl = 'https://mp.weixin.qq.com/debug/cgi-bin/sandbox?t=sandbox%2Flogin'
const providerFields: Record<NotifyProviderType, Field[]> = {
  qq_email: [
    { key: 'smtp_host', label: 'SMTP 服务器' },
    { key: 'smtp_port', label: '端口' },
    { key: 'smtp_from', label: '发件邮箱' },
    { key: 'auth_code', label: 'SMTP 密码或授权码', secret: true },
  ],
  wechat_mp_managed: [
    { key: 'app_id', label: 'AppID' },
    { key: 'app_secret', label: 'AppSecret', secret: true },
    { key: 'template_id', label: '模板消息 ID' },
    { key: 'detail_origin', label: '详情页公网地址（可选）' },
    { key: 'qr_url', label: '同一公众号的固定二维码图片地址（可选）' },
    { key: 'callback_token', label: '回调 Token（扫码绑定）', secret: true, clearable: true },
    { key: 'encoding_aes_key', label: 'EncodingAESKey（加密回调）', secret: true, clearable: true },
  ],
}

const { copyUrl } = useClipboard()
const formId = useId()
const kind = ref<NotifyProviderType>(props.initialKind)
const busy = ref(false)
const options = computed(() => providerOptions.map(option => ({ ...option, disabled: busy.value })))
const current = computed(() => props.providers?.[kind.value])
const fields = computed(() => providerFields[kind.value])

function createDraft(type: NotifyProviderType, status = props.providers?.[type]) {
  const values = Object.fromEntries(providerFields[type].map(field => [field.key, field.secret ? '' : status?.values[field.key] || '']))
  return { values, cleared: new Set<string>() }
}

const drafts = ref({ qq_email: createDraft('qq_email'), wechat_mp_managed: createDraft('wechat_mp_managed') })
const draft = computed(() => drafts.value[kind.value])
const { hostname, protocol, port, origin } = window.location
const localHost = /^(?:localhost|.+\.(?:localhost|local)|(?:127|10|192\.168|169\.254|172\.(?:1[6-9]|2[0-9]|3[01]))(?:\.\d{1,3}){2,3}|0\.0\.0\.0|\[(?:::1?|f[cd][0-9a-f]{2}:.*|fe[89ab][0-9a-f]:.*)\])$/i.test(hostname)
const callbackOrigin = !localHost && !port && (protocol === 'http:' || protocol === 'https:') ? origin : ''
const callbackUrl = computed(() => {
  const path = current.value?.callback_path
  return path ? callbackOrigin + path : ''
})

function selectKind(value: unknown) {
  if (value === 'qq_email' || value === 'wechat_mp_managed') kind.value = value
}

function clearSecret(key: string) {
  draft.value.values[key] = ''
  draft.value.cleared.add(key)
}

async function saveProvider() {
  if (busy.value) return
  const updates: Record<string, string> = {}
  for (const field of fields.value) {
    const value = (draft.value.values[field.key] || '').trim()
    if (field.secret ? value || draft.value.cleared.has(field.key) : value !== (current.value?.values[field.key] || '')) {
      updates[field.key] = value
    }
  }
  if (!Object.keys(updates).length) {
    emit('close')
    return
  }
  const selected = kind.value
  busy.value = true
  try {
    const response = await notifyProviderApi.update(selected, updates)
    if (!response.success || !response.data) throw new Error(response.message || '发件配置保存失败')
    emit('saved', selected, response.data)
    window.$notify('发件配置已保存', 'success')
    emit('close')
  } catch (error) {
    window.$notify(apiError(error), 'error')
  } finally {
    busy.value = false
  }
}

async function resetProvider() {
  if (busy.value) return
  const selected = kind.value
  busy.value = true
  try {
    const response = await notifyProviderApi.reset(selected)
    if (!response.success || !response.data) throw new Error(response.message || '发件配置重置失败')
    drafts.value[selected] = createDraft(selected, response.data)
    emit('saved', selected, response.data)
    window.$notify('已恢复环境配置', 'success')
  } catch (error) {
    window.$notify(apiError(error), 'error')
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.provider-fields, .provider-field { display: grid; grid-template-columns: minmax(0, 1fr); min-width: 0; }
.provider-fields { gap: var(--s3); }
.provider-field { gap: var(--s1); }
.provider-picker, .field-actions, .callback-heading { display: flex; align-items: center; gap: var(--s2); }
.provider-picker, .callback-heading { flex-wrap: wrap; justify-content: space-between; }
.provider-source, .field-actions > :not(:first-child) { flex: none; }
.field-actions { min-width: 0; }
.field-actions > :first-child { flex: 1; min-width: 0; }
.provider-field label { color: var(--ink); font-size: var(--fn-sm); }
.callback-link, .callback-note { font-size: var(--fn-xs); }
.callback-link { color: var(--signal-deep); }
.callback-note { color: var(--ink-muted); }
.callback-address {
  min-height: 30px;
  padding: 0 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface-inset);
  color: var(--ink);
  font-family: var(--mono);
  font-size: var(--fn-xs);
}
</style>
