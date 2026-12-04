import { onBeforeUnmount, watch, type Ref } from 'vue'
import { useVersionStore } from '../stores/version'

/** Run release checks only for an open, authenticated app. Never install anything. */
export function useAutoVersionCheck(authenticated: Ref<boolean>) {
  const version = useVersionStore()
  let timer: number | undefined

  function checkWhenVisible() {
    if (!authenticated.value || document.visibilityState !== 'visible' || navigator.onLine === false) return
    void version.checkIfDue()
  }

  function stop() {
    if (timer === undefined) return
    window.clearInterval(timer)
    timer = undefined
    document.removeEventListener('visibilitychange', checkWhenVisible)
    window.removeEventListener('online', checkWhenVisible)
  }

  watch(authenticated, active => {
    if (active && !version.info) void version.loadVersion().catch(() => {})
  }, { immediate: true })

  watch(() => authenticated.value && version.autoCheckEnabled, enabled => {
    stop()
    if (!enabled) return
    document.addEventListener('visibilitychange', checkWhenVisible)
    window.addEventListener('online', checkWhenVisible)
    timer = window.setInterval(checkWhenVisible, 60_000)
    checkWhenVisible()
  }, { immediate: true })

  onBeforeUnmount(stop)
}
