import { onScopeDispose, ref, type Ref } from 'vue'

export type Placement =
  | 'top' | 'top-start' | 'top-end'
  | 'bottom' | 'bottom-start' | 'bottom-end'
  | 'left' | 'left-start' | 'left-end'
  | 'right' | 'right-start' | 'right-end'

export interface AnchoredOptions {
  placement?: Placement
  offset?: number
  padding?: number
  matchWidth?: boolean
  /** Keep a scrollable popup on one side of its trigger when there is room. */
  limitHeight?: boolean
  maxHeight?: number
}

interface Size { width: number; height: number }
type AnchorRect = Pick<DOMRect, 'top' | 'right' | 'bottom' | 'left' | 'width' | 'height'>

export interface LayerPosition {
  top: number
  left: number
  placement: Placement
  maxHeight: number
  minWidth?: number
}

const opposite = { top: 'bottom', bottom: 'top', left: 'right', right: 'left' } as const

type Side = keyof typeof opposite

/** Resolve the main axis first; nudge on the cross axis without forcing a flip. */
export function resolveLayerPosition(
  anchor: AnchorRect,
  layer: Size,
  viewport: Size,
  { placement = 'bottom-start', offset = 6, padding = 8, matchWidth = false, limitHeight = false, maxHeight: heightLimit = Infinity }: AnchoredOptions = {},
): LayerPosition {
  const [preferred, align] = placement.split('-') as [Side, ('start' | 'end')?]
  const vertical = preferred === 'top' || preferred === 'bottom'
  const viewportWidth = Math.max(0, viewport.width - 2 * padding)
  const viewportHeight = Math.max(0, viewport.height - 2 * padding)
  const naturalHeight = Math.min(layer.height, heightLimit, viewportHeight)
  const minWidth = matchWidth ? Math.min(anchor.width, viewportWidth) : undefined
  const width = Math.min(Math.max(layer.width, minWidth ?? 0), viewportWidth)
  const free = {
    top: anchor.top - padding - offset,
    bottom: viewport.height - padding - anchor.bottom - offset,
    left: anchor.left - padding - offset,
    right: viewport.width - padding - anchor.right - offset,
  }
  const desired = vertical ? naturalHeight : width
  const alternate = opposite[preferred]
  const side = free[preferred] < desired && free[alternate] > free[preferred] ? alternate : preferred
  // On very short screens, allow overlap rather than hiding almost all of the popup.
  const maxHeight = limitHeight && vertical && free[side] >= Math.min(112, naturalHeight)
    ? Math.min(viewportHeight, free[side], heightLimit) : Math.min(viewportHeight, heightLimit)
  const height = Math.min(naturalHeight, maxHeight)
  const alignStart = (start: number, end: number, length: number) =>
    align === 'start' ? start : align === 'end' ? end - length : (start + end - length) / 2
  const left = vertical ? alignStart(anchor.left, anchor.right, width)
    : side === 'left' ? anchor.left - width - offset : anchor.right + offset
  const top = vertical ? (side === 'top' ? anchor.top - height - offset : anchor.bottom + offset)
    : alignStart(anchor.top, anchor.bottom, height)
  const clamp = (value: number, boundary: number) => Math.round(Math.min(Math.max(padding, value), Math.max(padding, boundary)))

  return {
    left: clamp(left, viewport.width - width - padding),
    top: clamp(top, viewport.height - height - padding),
    placement: (align ? `${side}-${align}` : side) as Placement,
    maxHeight: Math.floor(maxHeight),
    minWidth: minWidth === undefined ? undefined : Math.floor(minWidth),
  }
}

export function useAnchoredLayer(
  anchorRef: Ref<HTMLElement | null | undefined>,
  layerRef: Ref<HTMLElement | null | undefined>,
  options: AnchoredOptions = {},
) {
  const position = ref<LayerPosition>({ top: 0, left: 0, placement: options.placement ?? 'bottom-start', maxHeight: 0 })
  const positioned = ref(false)
  let raf = 0
  let observer: ResizeObserver | undefined
  let bound = false

  function measure() {
    const anchor = anchorRef.value
    const layer = layerRef.value
    if (!anchor || !layer) return

    const frame = document.documentElement
    position.value = resolveLayerPosition(anchor.getBoundingClientRect(), {
      width: layer.offsetWidth,
      // Scrollable menus report their full content even while height-limited.
      height: options.limitHeight
        ? layer.scrollHeight + layer.offsetHeight - layer.clientHeight
        : layer.offsetHeight,
    }, { width: frame.clientWidth, height: frame.clientHeight }, options)
    positioned.value = true
  }

  function update() {
    if (!bound || raf) return
    raf = requestAnimationFrame(() => {
      raf = 0
      measure()
    })
  }

  function track() {
    if (bound) return
    bound = true
    window.addEventListener('scroll', update, true)
    window.addEventListener('resize', update)
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(update)
      if (anchorRef.value) observer.observe(anchorRef.value)
      if (layerRef.value) observer.observe(layerRef.value)
    }
    measure()
  }

  function untrack() {
    if (!bound) return
    bound = false
    window.removeEventListener('scroll', update, true)
    window.removeEventListener('resize', update)
    observer?.disconnect()
    observer = undefined
    if (raf) cancelAnimationFrame(raf)
    raf = 0
  }

  onScopeDispose(untrack)
  return { position, positioned, update, track, untrack }
}
