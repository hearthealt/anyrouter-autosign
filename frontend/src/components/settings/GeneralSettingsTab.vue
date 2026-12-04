<template>
  <UiLoading :show="loading">
    <div class="settings-pane sign-config">
      <header class="pane-head">
        <h2 class="pane-title">签到设置</h2>
        <div class="pane-actions">
          <UiButton v-if="!loaded && !loading" size="small" @click="load">重新加载</UiButton>
          <UiButton size="small" type="primary" :disabled="!loaded" :loading="saving" @click="saveSettings">保存设置</UiButton>
        </div>
      </header>

      <div v-if="loaded" class="config-sheet">
        <div class="config-row">
          <div class="config-name">
            <Clock :size="16" />
            <span>自动签到</span>
          </div>
          <div v-if="settings.auto_sign_enabled" class="config-inputs">
            <span v-if="schedulerStatus.next_run" class="config-next tabular">下次 {{ schedulerStatus.next_run }}</span>
            <div class="config-input" role="group" aria-label="签到时间">
              <span>签到时间</span>
              <UiTimeField v-model:value="signTimeValue" format="HH:mm" size="small" class="config-time" />
            </div>
          </div>
          <UiSwitch v-model:value="settings.auto_sign_enabled" size="small" class="config-toggle" aria-label="自动签到" />
        </div>

        <div class="config-row">
          <div class="config-name"><RotateCcw :size="16" /><span>失败重试</span></div>
          <div v-if="settings.sign_retry_enabled" class="config-inputs">
            <div class="config-input">
              <span>最多</span>
              <UiNumberInput v-model:value="settings.sign_max_retries" aria-label="最大重试次数" :min="1" :max="10" size="small" />
              <span>次</span>
            </div>
            <div class="config-input">
              <span>间隔</span>
              <UiNumberInput v-model:value="settings.sign_retry_interval" aria-label="重试间隔（分钟）" :min="5" :max="120" size="small" />
              <span>分</span>
            </div>
          </div>
          <UiSwitch v-model:value="settings.sign_retry_enabled" size="small" class="config-toggle" aria-label="失败重试" />
        </div>

        <div class="config-row">
          <div class="config-name"><Send :size="16" /><span>定时签到推送</span></div>
          <div v-if="settings.sign_notify_enabled" class="config-inputs">
            <UiSelect
              v-model:value="settings.sign_notify_channel_ids"
              multiple
              clearable
              size="small"
              :options="notifyChannelOptions"
              :loading="loadingChannels"
              placeholder="选择推送渠道"
              aria-label="定时签到推送渠道"
              class="config-channels"
            />
          </div>
          <UiSwitch v-model:value="settings.sign_notify_enabled" size="small" class="config-toggle" aria-label="定时签到推送" />
        </div>

        <details class="config-more">
          <summary class="config-more__summary"><ChevronRight :size="15" /><span>监控与日志保留</span></summary>
          <div class="config-row">
            <div class="config-name"><Activity :size="16" /><span>健康检查</span></div>
            <div v-if="settings.health_check_enabled" class="config-inputs">
              <div class="config-input">
                <span>检查间隔</span>
                <UiNumberInput v-model:value="settings.health_check_interval" aria-label="检查间隔（小时）" :min="1" :max="24" size="small" />
                <span>小时</span>
              </div>
            </div>
            <UiSwitch v-model:value="settings.health_check_enabled" size="small" class="config-toggle" aria-label="健康检查" />
          </div>

          <div class="config-row config-row--plain">
            <div class="config-name"><TriangleAlert :size="16" /><span>额度告警</span></div>
            <div class="config-inputs">
              <div class="config-input">
                <span>阈值（美元）</span>
                <UiNumberInput v-model:value="settings.quota_warning_threshold" aria-label="额度告警阈值（美元）" :min="0" :step="0.01" size="small" />
              </div>
            </div>
          </div>

          <div class="config-row config-row--plain">
            <div class="config-name"><Archive :size="16" /><span>日志保留</span></div>
            <div class="config-inputs">
              <div class="config-input">
                <span>审计日志</span>
                <UiNumberInput v-model:value="settings.audit_log_retention_days" aria-label="审计日志保留天数" :min="0" :max="365" size="small" />
                <span>天</span>
              </div>
              <div class="config-input">
                <span>系统日志</span>
                <UiNumberInput v-model:value="settings.system_log_retention_days" aria-label="系统日志保留天数" :min="0" :max="365" size="small" />
                <span>天</span>
              </div>
            </div>
            <p class="config-note">每天 03:17 自动清理，0 天表示不清理。</p>
          </div>
        </details>
      </div>
      <p v-else-if="!loading" class="config-note" role="status">设置读取失败，请重新加载。</p>
    </div>
  </UiLoading>
</template>

<script setup lang="ts">
import { UiButton, UiLoading, UiNumberInput, UiSelect, UiSwitch, UiTimeField } from '../../ui'
import { ref, computed, onActivated, onMounted } from 'vue'
import { Activity, Archive, ChevronRight, Clock, RotateCcw, Send, TriangleAlert } from 'lucide-vue-next'
import { notifyApi, settingsApi } from '../../api'
import { apiError } from '../../utils/apiError'
import type { NotifyChannel, SelectOption } from '../../types'

const loading = ref(true)
const loaded = ref(false)
const saving = ref(false)
const loadingChannels = ref(false)
const notifyChannelOptions = ref<SelectOption<number>[]>([])
const settings = ref({
  auto_sign_enabled: false,
  auto_sign_time: '08:00',
  health_check_enabled: true,
  health_check_interval: 6,
  sign_retry_enabled: true,
  sign_max_retries: 3,
  sign_retry_interval: 30,
  sign_notify_enabled: false,
  sign_notify_channel_ids: [] as number[],
  quota_warning_threshold: 5,
  audit_log_retention_days: 0,
  system_log_retention_days: 0
})
const schedulerStatus = ref({
  next_run: null as string | null
})

const signTimeValue = computed({
  get: () => {
    if (!settings.value.auto_sign_time) return null
    const [h, m] = settings.value.auto_sign_time.split(':').map(Number)
    return new Date(2000, 0, 1, h, m).getTime()
  },
  set: (val: number | null) => {
    if (val) {
      const d = new Date(val)
      settings.value.auto_sign_time = `${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}`
    }
  }
})

const load = async () => {
  loading.value = true
  try {
    const [settingsRes, schedulerRes] = await Promise.all([settingsApi.get(), settingsApi.getScheduler()])
    if (settingsRes.data) {
      settings.value = { ...settings.value, ...settingsRes.data }
      loaded.value = true
    }
    if (schedulerRes.data) schedulerStatus.value = schedulerRes.data
  } catch (e) {
    window.$notify(apiError(e), 'error')
  } finally {
    loading.value = false
  }
}

// Refresh channel choices on return from the channel manager without overwriting the draft.
const loadChannels = async () => {
  if (loadingChannels.value) return
  loadingChannels.value = true
  try {
    const response = await notifyApi.getChannels()
    notifyChannelOptions.value = (response.data || [])
      .filter((channel: NotifyChannel) => channel.is_enabled)
      .map((channel: NotifyChannel) => ({ label: channel.name, value: channel.id }))
  } catch (e) {
    window.$notify(apiError(e), 'error')
  } finally {
    loadingChannels.value = false
  }
}

const saveSettings = async () => {
  if (settings.value.sign_notify_enabled && settings.value.sign_notify_channel_ids.length === 0) {
    window.$notify('启用签到推送时请选择推送渠道', 'warning')
    return
  }

  saving.value = true
  try {
    await settingsApi.update(settings.value)
    window.$notify('设置保存成功', 'success')
    const res = await settingsApi.getScheduler()
    if (res.data) {
      schedulerStatus.value = res.data
    }
  } catch (e) {
    window.$notify(apiError(e), 'error')
  } finally {
    saving.value = false
  }
}

onMounted(load)
onActivated(loadChannels)
</script>

<style scoped>
.sign-config { container: config / inline-size; }
.config-sheet { margin-top: -8px; }
.config-row {
  display: grid;
  grid-template-columns: minmax(148px, 1fr) minmax(0, max-content) 38px;
  align-items: center;
  gap: 5px 14px;
  min-height: 59px;
  padding: 10px 4px;
  border-bottom: 1px solid var(--line-faint);
}
.config-name { display: flex; align-items: center; gap: 9px; color: var(--ink-max); font-size: var(--fn-md); font-weight: 620; }
.config-name svg { flex: none; color: var(--ink-muted); }
.config-inputs { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 6px 14px; grid-column: 2; grid-row: 1; min-width: 0; }
.config-toggle { grid-column: 3; grid-row: 1; justify-self: end; }
.config-input { display: inline-flex; align-items: center; gap: 6px; color: var(--ink-muted); font-size: var(--fn-sm); white-space: nowrap; }
.config-input :deep(.num) { width: 73px; }
.config-time { width: 92px; }
.config-channels { width: 260px; max-width: 100%; }
.config-next { color: var(--ink-muted); font-size: var(--fn-xs); overflow-wrap: anywhere; }
.config-more__summary { display: flex; align-items: center; gap: 7px; min-height: 42px; padding: 6px 4px; color: var(--ink-muted); font-size: var(--fn-sm); font-weight: 600; cursor: pointer; list-style: none; }
.config-more__summary::-webkit-details-marker { display: none; }
.config-more__summary:hover, .config-more[open] .config-more__summary { color: var(--signal-deep); }
.config-more[open] .config-more__summary svg { transform: rotate(90deg); }
.config-more[open] .config-more__summary { border-bottom: 1px solid var(--line-faint); }
.config-more .config-row:last-child { border-bottom: 0; }
.config-row--plain .config-inputs { grid-column: 2 / -1; }
.config-note { grid-column: 1 / -1; margin: 0; color: var(--ink-muted); font-size: var(--fn-xs); }
.config-row .config-note { text-align: right; }
@container config (max-width: 560px) {
  .config-row { grid-template-columns: minmax(0, 1fr) auto; min-height: 48px; gap: 8px; padding-block: 9px; }
  .config-toggle { grid-column: 2; }
  .config-inputs, .config-row--plain .config-inputs { grid-column: 1 / -1; grid-row: 2; justify-content: flex-start; }
  .config-row .config-note { text-align: left; }
}
</style>
