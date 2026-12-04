<template>
  <div class="settings-pane update-settings">
    <header class="pane-head">
      <h2 class="pane-title">版本与更新</h2>
      <UiButton size="small" :loading="versionStore.checking" @click="versionStore.checkLatest()">
        <template #icon><RefreshCw :size="14" /></template>
        检查更新
      </UiButton>
    </header>

    <div class="release-strip">
      <div class="release-reading">
        <span class="release-label">当前版本</span>
        <strong class="release-value mono">{{ versionStore.currentTag || (versionStore.loading ? '读取中…' : '—') }}</strong>
      </div>
      <div class="release-reading" aria-live="polite">
        <span class="release-label">最新版本</span>
        <strong v-if="versionStore.latestTag" class="release-value mono">{{ versionStore.latestTag }}</strong>
        <span v-else class="release-value release-value--state">{{ latestState }}</span>
      </div>
      <div v-if="versionStore.latestTag && versionStore.currentTag && !versionStore.error" class="release-action">
        <UiButton v-if="versionStore.hasNewVersion && openVersionDialog" size="small" class="release-upgrade" @click="openVersionDialog">
          <template #icon><ArrowUpToLine :size="15" /></template>
          查看升级
        </UiButton>
        <span v-else-if="!versionStore.checking && !versionStore.hasNewVersion" class="release-current"><CircleCheck :size="15" /> 已是最新</span>
      </div>
    </div>
    <p v-if="versionStore.error" class="release-error" role="status">{{ versionStore.error }}</p>

    <div class="update-rows">
      <div class="update-row">
        <div class="update-row__copy">
          <span class="update-row__name">自动检查更新</span>
          <p class="update-row__hint">登录后自动检查，网页打开期间每 {{ AUTO_CHECK_INTERVAL_HOURS }} 小时复查，不会自动升级。</p>
        </div>
        <UiSwitch
          size="small"
          :value="versionStore.autoCheckEnabled"
          aria-label="自动检查更新"
          @update:value="versionStore.setAutoCheckEnabled"
        />
      </div>
      <div class="update-row">
        <span>上次检查</span>
        <time v-if="lastCheckIso" :datetime="lastCheckIso" class="tabular">{{ lastCheckText }}</time>
        <span v-else class="update-row__muted">未检查</span>
      </div>
      <div v-if="versionStore.info?.changelog_url" class="update-row">
        <span>更新日志</span>
        <ExternalLink :href="versionStore.info.changelog_url" label="在 GitHub 查看" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, inject } from 'vue'
import { ArrowUpToLine, CircleCheck, RefreshCw } from 'lucide-vue-next'
import { UiButton, UiSwitch } from '../../ui'
import { AUTO_CHECK_INTERVAL_HOURS, useVersionStore } from '../../stores/version'
import { openVersionDialogKey } from '../../composables/versionDialog'
import { useFormat } from '../../composables/useFormat'
import ExternalLink from '../common/ExternalLink.vue'

const versionStore = useVersionStore()
const openVersionDialog = inject(openVersionDialogKey)
const { formatDate } = useFormat()
const latestState = computed(() => versionStore.checking ? '检查中…' : versionStore.error ? '检查失败' : '未检查')
const lastCheckIso = computed(() => versionStore.lastCheckedAt === null ? '' : new Date(versionStore.lastCheckedAt).toISOString())
const lastCheckText = computed(() => formatDate(versionStore.lastCheckedAt, 'YYYY-MM-DD HH:mm'))
</script>

<style scoped>
.update-settings { container: updates / inline-size; }
.release-strip {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px 16px;
  padding: 12px 16px;
  border: 1px solid var(--line-faint);
  border-radius: 8px;
  background: var(--surface-inset);
}
.release-reading { display: grid; gap: 3px; min-width: 0; }
.release-reading + .release-reading { padding-left: 16px; border-left: 1px solid var(--line); }
.release-label { color: var(--ink-muted); font-size: var(--fn-xs); }
.release-value { color: var(--ink-max); font-size: var(--fn-lg); font-weight: 650; overflow-wrap: anywhere; }
.release-value--state { color: var(--ink-muted); font-size: var(--fn-sm); font-weight: 500; }
.release-current { display: inline-flex; align-items: center; gap: 6px; color: var(--ink-muted); font-size: var(--fn-sm); white-space: nowrap; }
.release-upgrade.ui-btn { border-color: transparent; background: var(--ok-wash); color: var(--ok); }
.release-upgrade.ui-btn:hover:not(:disabled) { border-color: var(--ok); background: var(--ok-wash); color: var(--ok); }
.release-error { margin: -4px 0 0; color: var(--warn); font-size: var(--fn-sm); overflow-wrap: anywhere; }
.update-row { display: flex; align-items: center; justify-content: space-between; gap: 10px 16px; min-height: 46px; padding: 8px 2px; border-bottom: 1px solid var(--line-faint); color: var(--ink); font-size: var(--fn-sm); }
.update-row:last-child { border-bottom: 0; }
.update-row__copy { min-width: 0; }
.update-row__name { color: var(--ink-max); font-size: var(--fn-md); font-weight: 620; }
.update-row__hint { margin: 2px 0 0; color: var(--ink-muted); font-size: var(--fn-xs); line-height: 1.5; }
.update-row__muted { color: var(--ink-muted); }
@container updates (max-width: 420px) {
  .release-strip { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); padding: 10px 12px; }
  .release-action { grid-column: 1 / -1; justify-self: end; }
}
</style>
