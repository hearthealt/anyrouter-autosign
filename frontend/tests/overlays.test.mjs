import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import ts from 'typescript'
import { effectScope, nextTick, ref, shallowRef } from 'vue'

// Use the project's TypeScript compiler so this works without a browser or a TS runtime loader.
const require = createRequire(import.meta.url)
function loadUiModule(name) {
  const source = readFileSync(new URL(`../src/ui/${name}.ts`, import.meta.url), 'utf8')
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  })
  const exports = {}
  new Function('require', 'exports', outputText)(require, exports)
  return exports
}

const { resolveLayerPosition } = loadUiModule('useAnchoredLayer')
const viewport = { width: 800, height: 600 }
const anchor = (left, top, width = 120, height = 30) => ({
  left, top, width, height, right: left + width, bottom: top + height,
})
const menu = { width: 180, height: 168 }

for (const { name, trigger, layer = menu, options, expected, viewport: frame = viewport } of [
  {
    name: 'aligns a normal menu below its trigger', trigger: anchor(40, 60),
    expected: { placement: 'bottom-start', left: 40, top: 96 },
  },
  {
    name: 'shifts inward at the right edge without flipping vertically', trigger: anchor(685, 60, 100),
    expected: { placement: 'bottom-start', left: 612, top: 96 },
  },
  {
    name: 'opens upward near the bottom edge', trigger: anchor(150, 540),
    expected: { placement: 'top-start', left: 150, top: 366 },
  },
  {
    name: 'uses the larger side and scrolls if the options do not fit', trigger: anchor(20, 270),
    layer: { width: 180, height: 450 }, options: { limitHeight: true },
    expected: { placement: 'bottom-start', top: 306, maxHeight: 286 },
  },
  {
    name: 'keeps a very tall popup reachable in an exceptionally short window', trigger: anchor(100, 75),
    layer: { width: 180, height: 260 }, options: { limitHeight: true },
    viewport: { width: 800, height: 160 },
    expected: { placement: 'top-start', top: 8, maxHeight: 144 },
  },
  {
    name: 'matches a trigger width without exceeding the viewport', trigger: anchor(10, 30, 900),
    options: { matchWidth: true }, expected: { left: 8, minWidth: 784 },
  },
]) {
  test(name, () => {
    const position = resolveLayerPosition(trigger, layer, frame, options)
    for (const [key, value] of Object.entries(expected)) assert.equal(position[key], value, key)
  })
}

const { useEscapeKey, useFocusTrap, useScrollLock } = loadUiModule('useOverlay')

test('Escape dismisses the child first and keeps the parent locked until it closes', async t => {
  const document = new EventTarget()
  class Element {
    inert = false
    isConnected = true
    constructor(parent) { this.parent = parent }
    contains(element) { return element === this || !!element && this.contains(element.parent) }
    querySelector() { return null }
    hasAttribute() { return this.inert }
    setAttribute() { this.inert = true }
    toggleAttribute(_, value) { this.inert = value }
    focus() { document.activeElement = this }
  }
  const app = new Element()
  const launch = new Element(app)
  const parentPanel = new Element()
  const childLaunch = new Element(parentPanel)
  const childPanel = new Element()
  document.getElementById = id => id === 'app' ? app : null
  document.documentElement = { clientWidth: 780 }
  document.body = { style: { overflow: 'auto', paddingRight: '4px' } }
  const globals = { document, window: { innerWidth: 800 }, HTMLElement: Element, getComputedStyle: () => ({ paddingRight: '4px' }) }
  const previous = Object.fromEntries(Object.keys(globals).map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]))
  for (const [key, value] of Object.entries(globals)) {
    Object.defineProperty(globalThis, key, { configurable: true, value })
  }
  const scope = effectScope()
  t.after(() => {
    scope.stop()
    for (const [key, descriptor] of Object.entries(previous)) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor)
      else delete globalThis[key]
    }
  })

  const parentOpen = ref(false)
  const childOpen = ref(false)
  scope.run(() => {
    for (const [active, panel] of [[parentOpen, parentPanel], [childOpen, childPanel]]) {
      useFocusTrap(active, shallowRef(panel))
      useScrollLock(active)
      useEscapeKey(active, () => { active.value = false })
    }
  })
  function escape() {
    const event = new Event('keydown', { cancelable: true })
    Object.defineProperty(event, 'key', { value: 'Escape' })
    document.dispatchEvent(event)
    assert.equal(event.defaultPrevented, true)
  }

  launch.focus()
  parentOpen.value = true
  await nextTick()
  childLaunch.focus()
  childOpen.value = true
  await nextTick()
  assert.equal(document.body.style.paddingRight, '24px')

  escape()
  await nextTick()
  assert.equal(childOpen.value, false)
  assert.equal(parentOpen.value, true)
  assert.equal(document.body.style.overflow, 'hidden')
  assert.equal(app.inert, true)
  assert.equal(document.activeElement, childLaunch)

  escape()
  await nextTick()
  assert.equal(parentOpen.value, false)
  assert.equal(document.body.style.overflow, 'auto')
  assert.equal(document.body.style.paddingRight, '4px')
  assert.equal(app.inert, false)
  assert.equal(document.activeElement, launch)
})
