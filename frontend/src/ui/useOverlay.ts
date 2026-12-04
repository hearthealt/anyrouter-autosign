import { nextTick, onScopeDispose, watch, type Ref } from 'vue'

const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]',
].join(',')

function focusableIn(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    el => el.tabIndex >= 0 && (el.offsetWidth > 0 || el.offsetHeight > 0) && !el.closest('[inert]'),
  )
}

/** Keep the keyboard path anchored to the triggering control when leaving a teleported panel. */
export function exitLayerOnTab(event: KeyboardEvent, layer: HTMLElement, close: () => void) {
  if (event.key !== 'Tab' || event.defaultPrevented) return
  const items = focusableIn(layer)
  if (!items.length || document.activeElement === (event.shiftKey ? items[0] : items[items.length - 1])) close()
}

// Only the top dialog traps focus; closing a child does not reactivate the page behind its parent.
const focusStack: Array<{ container: Ref<HTMLElement | null | undefined>; restore: HTMLElement | null }> = []
let originalInert = false

function trapTab(event: KeyboardEvent) {
  if (event.key !== 'Tab' || event.defaultPrevented) return
  const container = focusStack[focusStack.length - 1]?.container.value
  if (!container) return
  // Menus/calendars are teleported out of the dialog and handle this key themselves.
  if (document.activeElement?.closest('.ui-pop, .ui-select__layer, .dr__layer, .tf__layer')) return
  const items = focusableIn(container)
  if (!items.length) {
    event.preventDefault()
    return
  }
  const first = items[0]
  const last = items[items.length - 1]
  const current = document.activeElement
  if (event.shiftKey && (current === first || current === container || !container.contains(current))) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && (current === last || !container.contains(current))) {
    event.preventDefault()
    first.focus()
  }
}

export function useFocusTrap(active: Ref<boolean>, container: Ref<HTMLElement | null | undefined>) {
  const entry = { container, restore: null as HTMLElement | null }

  function release() {
    const index = focusStack.indexOf(entry)
    if (index < 0) return
    const wasTop = index === focusStack.length - 1
    focusStack.splice(index, 1)
    if (!focusStack.length) {
      document.getElementById('app')?.toggleAttribute('inert', originalInert)
      document.removeEventListener('keydown', trapTab)
    }
    if (wasTop) {
      const remaining = focusStack[focusStack.length - 1]?.container.value
      const restore = entry.restore
      if (restore?.isConnected && (!remaining || remaining.contains(restore))) restore.focus({ preventScroll: true })
      else remaining?.focus({ preventScroll: true })
    }
    entry.restore = null
  }

  watch(active, async on => {
    if (!on) return release()
    entry.restore = document.activeElement instanceof HTMLElement ? document.activeElement : null
    if (!focusStack.length) {
      const app = document.getElementById('app')
      originalInert = app?.hasAttribute('inert') ?? false
      app?.setAttribute('inert', '')
      document.addEventListener('keydown', trapTab)
    }
    focusStack.push(entry)
    await nextTick()
    if (!active.value || focusStack[focusStack.length - 1] !== entry) return
    const panel = container.value
    if (panel && !panel.contains(document.activeElement)) {
      const first = panel.querySelector<HTMLElement>('[autofocus]') ?? panel
      first.focus({ preventScroll: true })
    }
  }, { immediate: true })
  onScopeDispose(release)
}

const escapeStack: Array<() => void> = []
function handleEscape(event: KeyboardEvent) {
  if (event.key !== 'Escape' || event.isComposing || !escapeStack.length) return
  event.preventDefault()
  event.stopPropagation()
  escapeStack[escapeStack.length - 1]()
}

/** Esc belongs to the most recently opened overlay, not a dialog under it. */
export function useEscapeKey(enabled: Ref<boolean>, onEscape: () => void) {
  const entry = () => onEscape()
  function release() {
    const index = escapeStack.indexOf(entry)
    if (index < 0) return
    escapeStack.splice(index, 1)
    if (!escapeStack.length) document.removeEventListener('keydown', handleEscape, true)
  }
  watch(enabled, on => {
    if (!on) return release()
    if (!escapeStack.length) document.addEventListener('keydown', handleEscape, true)
    escapeStack.push(entry)
  }, { immediate: true })
  onScopeDispose(release)
}

export function useOutsidePointer(
  enabled: Ref<boolean>,
  elements: Array<Ref<HTMLElement | null | undefined>>,
  onOutside: () => void,
) {
  function handler(event: PointerEvent) {
    if (elements.some(el => el.value && event.composedPath().includes(el.value))) return
    onOutside()
  }
  watch(enabled, on => {
    if (on) document.addEventListener('pointerdown', handler, true)
    else document.removeEventListener('pointerdown', handler, true)
  }, { immediate: true })
  onScopeDispose(() => document.removeEventListener('pointerdown', handler, true))
}

let lockCount = 0
let savedPadding = ''
let savedOverflow = ''

export function useScrollLock(active: Ref<boolean>) {
  let locked = false
  function lock() {
    if (locked) return
    locked = true
    if (lockCount++ > 0) return
    const gap = window.innerWidth - document.documentElement.clientWidth
    savedPadding = document.body.style.paddingRight
    savedOverflow = document.body.style.overflow
    const currentPadding = Number.parseFloat(getComputedStyle(document.body).paddingRight) || 0
    document.body.style.overflow = 'hidden'
    if (gap > 0) document.body.style.paddingRight = `${currentPadding + gap}px`
  }
  function unlock() {
    if (!locked) return
    locked = false
    if (--lockCount > 0) return
    document.body.style.overflow = savedOverflow
    document.body.style.paddingRight = savedPadding
  }
  watch(active, on => (on ? lock() : unlock()), { immediate: true })
  onScopeDispose(unlock)
}
