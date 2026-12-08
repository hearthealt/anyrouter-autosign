<template>
  <div class="recipient-field">
    <label for="managed-wechat-openid">接收者 OpenID</label>
    <div class="recipient-actions">
      <UiInput id="managed-wechat-openid" :value="openid" size="small" aria-label="接收者 OpenID" @update:value="updateOpenid" />
      <UiButton v-if="provider?.can_bind || provider?.values.qr_url" size="small" :loading="starting" @click="showQr()">
        <template #icon><QrCode /></template>
        {{ provider?.can_bind ? (binding ? '重新生成' : '扫码绑定') : '关注二维码' }}
      </UiButton>
    </div>
    <div v-if="qrUrl" class="qr-panel">
      <img v-if="!imageFailed" :src="qrUrl" width="156" height="156" alt="微信关注二维码" referrerpolicy="no-referrer" @error="imageFailed = true" />
      <span v-else role="status">二维码加载失败</span>
      <template v-if="binding?.code">
        <span>关注后向该公众号发送绑定码</span>
        <UiButton size="small" :aria-label="`复制绑定码 ${binding.code}`" @click="copy(binding.code)"><code>{{ binding.code }}</code></UiButton>
      </template>
      <span v-else-if="binding">微信扫码，未关注请先关注</span>
      <span v-if="binding" class="binding-state" role="status">等待微信回调</span>
      <UiButton v-if="binding && !binding.code && provider?.values.qr_url" size="small" text @click="showQr(true)">改用固定码</UiButton>
    </div>
    <span v-else-if="bound" class="bound-marker" role="status">微信已绑定</span>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { QrCode } from 'lucide-vue-next'
import { notifyApi } from '../../api'
import { useClipboard } from '../../composables/useClipboard'
import type { NotifyProviderStatus, WeChatBinding } from '../../types'
import { UiButton, UiInput } from '../../ui'
import { apiError } from '../../utils/apiError'

const props = defineProps<{ openid?: string; provider?: NotifyProviderStatus }>()
const emit = defineEmits<{ 'update:openid': [value: string]; 'update:bindingId': [value: string | null] }>()
const { copy } = useClipboard()
const binding = ref<WeChatBinding | null>(null)
const showFixed = ref(false)
const starting = ref(false)
const bound = ref(false)
const imageFailed = ref(false)
const qrUrl = computed(() => binding.value?.qr_url || (showFixed.value ? props.provider?.values.qr_url : ''))
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined

function stopPolling() {
  generation++
  if (timer !== undefined) clearTimeout(timer)
  timer = undefined
}

function updateOpenid(value: string) {
  stopPolling()
  starting.value = false
  binding.value = null
  bound.value = false
  emit('update:bindingId', null)
  emit('update:openid', value)
}

function poll(id: string, run: number) {
  timer = setTimeout(async () => {
    try {
      const response = await notifyApi.getWeChatBinding(id)
      if (run !== generation) return
      if (!response.success || !response.data) throw new Error(response.message || '无法读取绑定状态')
      if (response.data.status === 'bound') {
        binding.value = null
        bound.value = true
        emit('update:openid', response.data.openid)
        emit('update:bindingId', id)
      } else if (response.data.status === 'expired') {
        binding.value = null
        window.$notify('二维码已过期，请重新扫码', 'warning')
      } else {
        poll(id, run)
      }
    } catch (error) {
      if (run !== generation) return
      binding.value = null
      window.$notify(apiError(error), 'error')
    }
  }, 2000)
}

async function showQr(fixed = false) {
  imageFailed.value = false
  if (!props.provider?.can_bind) {
    showFixed.value = !showFixed.value
    return
  }
  stopPolling()
  const run = generation
  binding.value = null
  if (bound.value) {
    emit('update:openid', '')
    emit('update:bindingId', null)
    bound.value = false
  }
  starting.value = true
  try {
    const response = await notifyApi.startWeChatBinding(fixed)
    if (run !== generation) return
    if (!response.success || !response.data) throw new Error(response.message || '无法生成二维码')
    binding.value = response.data
    poll(response.data.id, run)
  } catch (error) {
    if (run === generation) window.$notify(apiError(error), 'error')
  } finally {
    if (run === generation) starting.value = false
  }
}

onBeforeUnmount(stopPolling)
</script>

<style scoped>
.recipient-field { display: grid; gap: var(--s1); }
.recipient-field > label { color: var(--ink); font-size: var(--fn-sm); }
.recipient-actions { display: flex; align-items: center; gap: var(--s2); }
.recipient-actions > :first-child { flex: 1; min-width: 0; }
.qr-panel {
  display: grid;
  justify-items: center;
  gap: var(--s2);
  margin-top: var(--s2);
  padding: var(--s3);
  border: 1px solid var(--line-faint);
  border-radius: var(--r-md);
  background: var(--surface-inset);
  color: var(--ink);
  font-size: var(--fn-sm);
}
.qr-panel img { display: block; max-width: 100%; height: auto; background: white; }
.binding-state { color: var(--ink-muted); font-size: var(--fn-xs); }
.bound-marker { color: var(--ok); font-size: var(--fn-sm); }
</style>
