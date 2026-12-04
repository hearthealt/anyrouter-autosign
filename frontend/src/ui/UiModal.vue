<!--
  UiModal —— 替代 n-modal（含 preset="dialog" 的两处用法）。

  两种模式：
  - 默认：header / default / footer 三个插槽自己排
  - preset="dialog"：直接给 title / content / positive-text / negative-text

  遮罩不用糊成一片的黑，用低透明度 + backdrop-filter 的轻度模糊，
  让底层界面仍然可辨识 —— 运维工具里"我刚才在哪一行"很重要。
-->
<template>
  <Teleport to="body">
    <Transition name="ui-mask" @after-leave="onClosed">
      <div v-if="show" class="ui-modal-mask" @pointerdown.self="onMaskDown">
        <div
          ref="panel"
          :class="['ui-modal', `ui-modal--${size}`, { 'ui-modal--bare': bare }]"
          :style="width ? { maxWidth: typeof width === 'number' ? `${width}px` : width } : undefined"
          role="dialog"
          aria-modal="true"
          :aria-label="ariaLabel || title || undefined"
          tabindex="-1"
        >
          <header v-if="title || $slots.header" class="ui-modal__head">
            <div class="ui-modal__titles">
              <slot name="header">
                <span v-if="kicker" class="kicker">{{ kicker }}</span>
                <h2 class="ui-modal__title">{{ title }}</h2>
              </slot>
            </div>
            <button v-if="closable" class="ui-modal__x" type="button" aria-label="关闭" @click="close">
              <X :size="15" />
            </button>
          </header>

          <div v-if="bare" class="ui-modal__bare">
            <slot />
          </div>
          <div v-else class="ui-modal__body">
            <slot>
              <p v-if="content" class="ui-modal__content">{{ content }}</p>
            </slot>
          </div>

          <footer v-if="isDialog || $slots.footer" class="ui-modal__foot">
            <slot name="footer">
              <UiButton v-if="negativeText" size="small" @click="onNegative">{{ negativeText }}</UiButton>
              <UiButton
                v-if="positiveText"
                size="small"
                :type="positiveTone"
                :loading="positiveLoading"
                @click="onPositive"
              >{{ positiveText }}</UiButton>
            </slot>
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'
import UiButton from './UiButton.vue'
import { springIn } from '../design/motion'
import { useEscapeKey, useFocusTrap, useScrollLock } from './useOverlay'

const props = withDefaults(defineProps<{
  show?: boolean
  title?: string
  ariaLabel?: string
  kicker?: string
  content?: string
  size?: 'sm' | 'md' | 'lg' | 'xl'
  /** 覆盖 size 给出的最大宽度。数字按 px，也可传 'min(820px, 92vw)' 这类表达式 */
  width?: number | string
  closable?: boolean
  /** 无内边距、无重复面板外观，供自带头部/正文/页脚的复杂弹窗使用 */
  bare?: boolean
  maskClosable?: boolean
  closeOnEsc?: boolean
  /** 对齐 n-modal 的 preset；给 'dialog' 时自动渲染确认/取消页脚 */
  preset?: 'dialog' | 'card'
  positiveText?: string
  negativeText?: string
  positiveTone?: 'primary' | 'error' | 'warning'
  positiveLoading?: boolean
}>(), {
  size: 'md',
  closable: true,
  bare: false,
  maskClosable: true,
  closeOnEsc: true,
  positiveTone: 'primary',
})

const emit = defineEmits<{
  'update:show': [value: boolean]
  'positive-click': []
  'negative-click': []
  closed: []
}>()

const panel = ref<HTMLElement | null>(null)
const showRef = computed(() => !!props.show)

const isDialog = computed(() => props.preset === 'dialog' || !!props.positiveText || !!props.negativeText)

useFocusTrap(showRef, panel)
useScrollLock(showRef)
useEscapeKey(showRef, () => { if (props.closeOnEsc) close() })

// 用弹簧做进场而不是 CSS transition，和全站动效语言保持一致
watch(showRef, async on => {
  if (!on) return
  await nextTick()
  if (showRef.value && panel.value) springIn(panel.value, { y: 7, scale: 0.99 })
})

function close() {
  emit('update:show', false)
}

function onMaskDown() {
  if (props.maskClosable) close()
}

function onPositive() {
  emit('positive-click')
}

function onNegative() {
  emit('negative-click')
  close()
}

function onClosed() {
  emit('closed')
}
</script>

<style scoped>
.ui-modal-mask {
  --dialog-inline: 18px;
  --dialog-gutter: clamp(12px, 3vw, 28px);
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: grid;
  place-items: center;
  padding: var(--dialog-gutter);
  background: rgb(10 19 36 / 46%);
  overflow-y: auto;
}

.ui-modal {
  position: relative;
  display: flex;
  flex-direction: column;
  width: 100%;
  min-width: 0;
  max-height: calc(100dvh - 2 * var(--dialog-gutter));
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--surface-overlay);
  box-shadow: var(--lift-4);
  outline: none;
}

.ui-modal--sm { max-width: 400px; }
.ui-modal--md { max-width: 560px; }
.ui-modal--lg { max-width: 760px; }
.ui-modal--xl { max-width: 1040px; }

.ui-modal--bare {
  overflow: hidden;
  border: 0;
  background: transparent;
  box-shadow: var(--lift-4);
}

.ui-modal__bare {
  display: flex;
  flex-direction: column;
  width: 100%;
  min-width: 0;
  min-height: 0;
  max-height: inherit;
  overflow: hidden;
}

.ui-modal__head {
  display: flex;
  flex: none;
  min-height: 51px;
  align-items: center;
  justify-content: space-between;
  gap: var(--s4);
  padding: 9px var(--dialog-inline);
  border-bottom: 1px solid var(--line-faint);
}

.ui-modal__titles {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.ui-modal__title {
  margin: 0;
  font-size: 17px;
  font-weight: var(--weight-semibold);
  letter-spacing: var(--track-tight);
  color: var(--ink-max);
}

.ui-modal__x {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 30px;
  height: 30px;
  margin-right: -5px;
  border: 0;
  border-radius: var(--r-sm);
  background: transparent;
  color: var(--ink-muted);
  transition: background-color 0.14s ease, color 0.14s ease;
}

.ui-modal__x:hover {
  background: var(--surface-hover);
  color: var(--ink-max);
}

.ui-modal__body {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 14px var(--dialog-inline) 16px;
}

.ui-modal__content {
  color: var(--ink);
  font-size: var(--fn-md);
  line-height: var(--leading-loose);
  overflow-wrap: anywhere;
}

.ui-modal__foot {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: var(--s2);
  padding: 9px var(--dialog-inline);
  border-top: 1px solid var(--line-faint);
  background: var(--surface-inset);

}

/* 遮罩淡入；面板位移由 springIn 负责 */
.ui-mask-enter-active,
.ui-mask-leave-active { transition: opacity 0.18s ease; }

.ui-mask-enter-from,
.ui-mask-leave-to { opacity: 0; }

@media (max-width: 580px) { .ui-modal-mask { --dialog-inline: 14px; } }
@media (prefers-reduced-motion: reduce) { .ui-mask-enter-active, .ui-mask-leave-active { transition: none; } }
</style>
