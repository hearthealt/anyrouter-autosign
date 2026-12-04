import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { systemApi } from '../api'
import { apiError } from '../utils/apiError'
import { isNewerVersion, normalizeVersionTag } from '../utils/version'
import type { LatestVersionInfo, VersionInfo } from '../types'

const AUTO_CHECK_KEY = 'anyrouter-auto-check-updates'
export const AUTO_CHECK_INTERVAL_HOURS = 12
const CHECK_INTERVAL = AUTO_CHECK_INTERVAL_HOURS * 60 * 60 * 1000
const RETRY_INTERVAL = 30 * 60 * 1000

function readAutoCheckPreference() {
  try {
    return localStorage.getItem(AUTO_CHECK_KEY) !== 'off'
  } catch {
    return true
  }
}

export const useVersionStore = defineStore('version', () => {
  const info = ref<VersionInfo | null>(null)
  const latestVersion = ref('')
  const changelog = ref('')
  const error = ref('')
  const lastCheckedAt = ref<number | null>(null)
  const autoCheckEnabled = ref(readAutoCheckPreference())
  const loading = ref(false)
  const checking = ref(false)
  let versionRequest: Promise<void> | undefined
  let latestRequest: Promise<void> | undefined

  const checked = computed(() => lastCheckedAt.value !== null)
  const currentTag = computed(() => normalizeVersionTag(info.value?.version))
  const latestTag = computed(() => normalizeVersionTag(latestVersion.value))
  const hasNewVersion = computed(() => isNewerVersion(latestTag.value, currentTag.value))

  function setAutoCheckEnabled(enabled: boolean) {
    autoCheckEnabled.value = enabled
    try {
      localStorage.setItem(AUTO_CHECK_KEY, enabled ? 'on' : 'off')
    } catch {
      // The preference is still usable for this session when storage is blocked.
    }
  }

  function loadVersion() {
    if (versionRequest) return versionRequest
    loading.value = true
    versionRequest = Promise.resolve().then(() => systemApi.getVersion()).then(res => {
      info.value = res.data as VersionInfo
    }).finally(() => {
      versionRequest = undefined
      loading.value = false
    })
    return versionRequest
  }

  // Manual and scheduled checks share an in-flight request and the latest result.
  function checkLatest() {
    if (latestRequest) return latestRequest
    checking.value = true
    error.value = ''
    latestRequest = (async () => {
      try {
        // Re-read the running version in case the server was upgraded elsewhere.
        await loadVersion()
        const response = await systemApi.getLatestVersion()
        const data = response.data as LatestVersionInfo | undefined
        if (!currentTag.value || data?.error || !data?.version?.trim()) {
          throw new Error(data?.error || '未能取得可用的版本信息')
        }
        latestVersion.value = data.version
        changelog.value = data.changelog || ''
      } catch (e) {
        latestVersion.value = ''
        changelog.value = ''
        error.value = apiError(e, '检查更新失败')
      } finally {
        lastCheckedAt.value = Date.now()
        latestRequest = undefined
        checking.value = false
      }
    })()
    return latestRequest
  }

  function checkIfDue(now = Date.now()) {
    if (!autoCheckEnabled.value || checking.value) return
    const elapsed = lastCheckedAt.value === null ? Infinity : now - lastCheckedAt.value
    if (elapsed >= (error.value ? RETRY_INTERVAL : CHECK_INTERVAL) || elapsed < 0) return checkLatest()
  }

  return {
    info,
    changelog,
    error,
    checked,
    lastCheckedAt,
    autoCheckEnabled,
    loading,
    checking,
    currentTag,
    latestTag,
    hasNewVersion,
    setAutoCheckEnabled,
    loadVersion,
    checkLatest,
    checkIfDue,
  }
})
