import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import { createPinia } from 'pinia'
import ts from 'typescript'

const require = createRequire(import.meta.url)
function loadSource(path, imports = {}) {
  const input = readFileSync(new URL(`../src/${path}.ts`, import.meta.url), 'utf8')
  const { outputText } = ts.transpileModule(input, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  })
  const exports = {}
  new Function('require', 'exports', outputText)(id => imports[id] ?? require(id), exports)
  return exports
}

function mockGlobal(t, name, value) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, name)
  Object.defineProperty(globalThis, name, { configurable: true, value })
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, name, previous)
    else delete globalThis[name]
  })
}

function setup(t) {
  const preferences = new Map()
  mockGlobal(t, 'localStorage', {
    getItem: key => preferences.get(key) ?? null,
    setItem: (key, value) => preferences.set(key, value),
  })
  const service = { installed: '1.2.0', latest: 'v1.3.0', error: null, calls: 0, metadataCalls: 0 }
  const { useVersionStore, AUTO_CHECK_INTERVAL_HOURS } = loadSource('stores/version', {
    '../utils/version': loadSource('utils/version'),
    '../utils/apiError': loadSource('utils/apiError'),
    '../api': {
      systemApi: {
        getVersion: async () => {
          service.metadataCalls += 1
          return { data: { version: service.installed } }
        },
        getLatestVersion: async () => {
          service.calls += 1
          return { data: { version: service.latest, changelog: 'Release notes', error: service.error } }
        },
      },
    },
  })
  return {
    store: useVersionStore(createPinia()),
    reopen: () => useVersionStore(createPinia()),
    interval: AUTO_CHECK_INTERVAL_HOURS * 60 * 60_000,
    service,
  }
}

test('automatic checking defaults on, persists when switched off, and does not block manual checks', async t => {
  const { store, reopen, service } = setup(t)
  assert.equal(store.autoCheckEnabled, true)
  store.setAutoCheckEnabled(false)
  assert.equal(reopen().autoCheckEnabled, false)
  assert.equal(store.checkIfDue(), undefined)
  assert.equal(service.calls, 0)
  await store.checkLatest()
  assert.equal(service.calls, 1)
  assert.equal(store.hasNewVersion, true)
  assert.equal(store.autoCheckEnabled, false)
})

test('automatic and manual checks share one request, and an already-installed release is not reported as an upgrade', async t => {
  const { store, interval, service } = setup(t)
  await Promise.all([store.loadVersion(), store.checkIfDue(), store.checkLatest()])
  assert.equal(service.metadataCalls, 1)
  assert.equal(service.calls, 1)
  assert.equal(store.hasNewVersion, true)
  assert.ok(store.lastCheckedAt)
  assert.equal(store.checkIfDue(store.lastCheckedAt + interval - 1), undefined)
  service.installed = '1.3.0'
  await store.checkIfDue(store.lastCheckedAt + interval)
  assert.equal(service.calls, 2)
  assert.equal(store.currentTag, 'v1.3.0')
  assert.equal(store.hasNewVersion, false)
})

test('a failed release lookup shows no update and is retried after a backoff', async t => {
  const { store, service } = setup(t)
  service.error = 'Release temporarily unavailable'
  await store.checkIfDue()
  assert.equal(store.hasNewVersion, false)
  assert.equal(store.error, service.error)
  assert.ok(store.lastCheckedAt)
  const retry = 30 * 60_000
  assert.equal(store.checkIfDue(store.lastCheckedAt + retry - 1), undefined)
  service.error = null
  await store.checkIfDue(store.lastCheckedAt + retry)
  assert.equal(store.hasNewVersion, true)
  assert.equal(store.error, '')
})

test('automatic release checks pause on hidden tabs and stop when disabled or signed out', async t => {
  const vue = require('vue')
  const tab = Object.assign(new EventTarget(), { visibilityState: 'hidden' })
  const timers = new Map()
  let timerId = 0
  const browser = Object.assign(new EventTarget(), {
    setInterval(callback) { timers.set(++timerId, callback); return timerId },
    clearInterval(id) { timers.delete(id) },
  })
  mockGlobal(t, 'document', tab)
  mockGlobal(t, 'window', browser)
  mockGlobal(t, 'navigator', { onLine: true })
  const authenticated = vue.ref(false)
  const version = vue.reactive({
    autoCheckEnabled: true,
    info: null,
    metadataCalls: 0,
    checks: 0,
    async loadVersion() { this.metadataCalls += 1 },
    checkIfDue() { this.checks += 1 },
  })
  const { useAutoVersionCheck } = loadSource('composables/useAutoVersionCheck', {
    '../stores/version': { useVersionStore: () => version },
  })
  const renderer = vue.createRenderer({ createComment: () => ({}), insert() {}, remove() {} })
  const app = renderer.createApp({
    setup() { useAutoVersionCheck(authenticated); return () => null },
  })
  app.mount({})
  assert.equal(timers.size, 0)
  authenticated.value = true
  await vue.nextTick()
  assert.equal(timers.size, 1)
  assert.equal(version.metadataCalls, 1)
  assert.equal(version.checks, 0)
  tab.visibilityState = 'visible'
  tab.dispatchEvent(new Event('visibilitychange'))
  assert.equal(version.checks, 1)

  version.autoCheckEnabled = false
  await vue.nextTick()
  assert.equal(timers.size, 0)
  browser.dispatchEvent(new Event('online'))
  assert.equal(version.checks, 1)
  version.autoCheckEnabled = true
  await vue.nextTick()
  assert.equal(version.checks, 2)

  authenticated.value = false
  await vue.nextTick()
  assert.equal(timers.size, 0)
  authenticated.value = true
  await vue.nextTick()
  app.unmount()
  assert.equal(timers.size, 0)
})
