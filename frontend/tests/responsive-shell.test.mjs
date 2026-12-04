import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import ts from 'typescript'
import { compileScript, parse } from 'vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive } from 'vue'

const require = createRequire(import.meta.url)
const passthrough = tag => ({ setup: (_, { slots }) => () => h(tag, [slots.trigger?.(), slots.icon?.(), slots.default?.({ expanded: false })]) })
const icons = new Proxy({}, { get: (_, name) => () => h('svg', { 'data-icon': name }) })

function loadComponent(file, modules = {}) {
  const source = readFileSync(new URL(`../src/${file}`, import.meta.url), 'utf8')
  const { descriptor, errors } = parse(source, { filename: file })
  assert.deepEqual(errors, [])
  const script = compileScript(descriptor, { id: file, inlineTemplate: true, templateOptions: { compilerOptions: { hoistStatic: false } } })
  return loadModule(script.content, modules).default
}

function loadModule(source, modules = {}) {
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  })
  const exports = {}
  new Function('require', 'exports', outputText)(name => {
    if (name in modules) return modules[name]
    if (name === 'lucide-vue-next') return icons
    if (name.endsWith('.vue')) return { default: passthrough('div') }
    return require(name)
  }, exports)
  return exports
}

// A tiny Vue host exercises rendering and events without a browser or layout engine.
function mount(t, component, props = {}, configure) {
  const node = (tag, text) => ({ tag, text, children: [], props: {}, parent: null, clientWidth: 1180 })
  const remove = child => {
    if (!child.parent) return
    const siblings = child.parent.children
    siblings.splice(siblings.indexOf(child), 1)
    child.parent = null
  }
  const renderer = createRenderer({
    createElement: node,
    createText: text => node('#text', text),
    createComment: text => node('#comment', text),
    insert(child, parent, anchor) {
      remove(child)
      child.parent = parent
      parent.children.splice(anchor ? parent.children.indexOf(anchor) : parent.children.length, 0, child)
    },
    remove,
    patchProp(el, key, _, value) { el.props[key] = value },
    setText(el, text) { el.text = text },
    setElementText(el, text) { el.children = []; el.text = text },
    parentNode: el => el.parent,
    nextSibling: el => el.parent?.children[el.parent.children.indexOf(el) + 1] ?? null,
  })
  const root = node('root')
  const app = renderer.createApp(component, props)
  configure?.(app)
  app.mount(root)
  t.after(() => app.unmount())
  return root
}

function find(node, predicate) {
  if (predicate(node)) return node
  for (const child of node.children) {
    const found = find(child, predicate)
    if (found) return found
  }
}

const hasClass = (node, name) => node.props.class?.split(' ').includes(name)

function stubGlobal(t, key, value) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, key)
  Object.defineProperty(globalThis, key, { configurable: true, value })
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, key, previous)
    else delete globalThis[key]
  })
}

test('DataGrid switches with its container width and keeps row actions, details, selection and sorting', async t => {
  let onResize, grid, disconnected = false
  stubGlobal(t, 'ResizeObserver', class {
    constructor(callback) { onResize = callback }
    observe(target) { grid = target }
    disconnect() { disconnected = true }
  })
  const DataGrid = loadComponent('ui/DataGrid.vue', {
    './RenderCell': { default: { props: ['node'], setup: props => () => props.node } },
    './UiCheckbox.vue': { default: passthrough('checkbox') },
    './UiSelect.vue': { default: passthrough('select') },
  })
  const events = []
  const root = mount(t, DataGrid, {
    columns: [
      { type: 'selection' },
      { key: 'name', title: '账号', sorter: 'default' },
      { key: 'status', title: '状态' },
      { key: 'message', title: '消息' },
      { key: 'actions', title: '操作', render: () => h('button', { 'data-action': true }, '操作') },
    ],
    data: [{ id: 1, name: 'Demo', status: '成功', message: '记录详情' }],
    compact: { title: 'name', preview: ['status'], actions: 'actions' },
    checkedRowKeys: [99],
    'onUpdate:checkedRowKeys': keys => events.push(keys),
    'onUpdate:sorter': state => events.push(state),
  })
  await nextTick()
  assert.ok(find(root, node => node.tag === 'table'))
  grid.clientWidth = 720
  onResize()
  await nextTick()
  assert.equal(find(root, node => node.tag === 'table'), undefined)
  assert.ok(find(root, node => node.props['data-action']))
  assert.equal(find(root, node => node.text === '记录详情'), undefined)

  find(root, node => hasClass(node, 'grid-record__more')).props.onClick()
  await nextTick()
  assert.ok(find(root, node => node.text === '记录详情'))
  find(root, node => hasClass(node, 'grid-record__check')).props['onUpdate:checked'](true)
  find(root, node => hasClass(node, 'grid__compact-sort')).props['onUpdate:value']('name:descend')
  assert.deepEqual(events, [[99, 1], { columnKey: 'name', order: 'descend' }])

  grid.clientWidth = 1200
  onResize()
  await nextTick()
  assert.ok(find(root, node => node.tag === 'table'))
  t.after(() => assert.ok(disconnected))
})

test('the upgrade icon is always present and only highlights a newer version', async t => {
  const media = Object.assign(new EventTarget(), { matches: true })
  const systemTheme = new EventTarget()
  stubGlobal(t, 'window', { matchMedia: query => query.includes('max-width') ? media : systemTheme })
  const route = reactive({ path: '/', fullPath: '/' })
  const version = reactive({ hasNewVersion: false, latestTag: 'v1.2.0' })
  let focused = 0
  const App = loadComponent('App.vue', {
    'vue-router': { useRoute: () => route, useRouter: () => ({}) },
    './ui': {
      UiButton: passthrough('button'), UiDropdown: passthrough('div'), UiPopover: passthrough('div'),
      UiInput: { setup(_, { expose, slots }) { expose({ focus: () => { focused++ } }); return () => h('div', [slots.prefix?.(), slots.suffix?.()]) } },
    },
    './api': {},
    './utils/auth': { isLoggedIn: () => false },
    './utils': { getActiveTheme: () => 'light' },
    './composables': { provideViewRefresh: () => ({}), useShortcuts: () => {} },
    './composables/versionDialog': { openVersionDialogKey: Symbol('update') },
    './composables/useAutoVersionCheck': { useAutoVersionCheck: () => {} },
    './stores': { useVersionStore: () => version },
    './components/layout/VersionUpdateModal.vue': { default: passthrough('version-dialog') },
  })
  const root = mount(t, App, {}, app => {
    app.component('RouterLink', passthrough('a'))
    app.component('RouterView', passthrough('main'))
  })
  const upgrade = () => find(root, node => node.tag === 'button' && node.props['aria-label']?.includes('版本'))
  assert.equal(upgrade().props['aria-label'], '版本与更新')
  assert.ok(!hasClass(upgrade(), 'bar__tool--upgrade'))
  assert.ok(find(upgrade(), node => node.props['data-icon'] === 'CloudDownload'))
  upgrade().props.onClick()
  await nextTick()
  assert.equal(find(root, node => node.tag === 'version-dialog').props.show, true)

  version.hasNewVersion = true
  await nextTick()
  assert.match(upgrade().props['aria-label'], /v1\.2\.0/)
  assert.ok(hasClass(upgrade(), 'bar__tool--upgrade'))

  const mobileSearch = () => find(root, node => node.props['aria-controls'] === 'site-search')
  mobileSearch().props.onClick()
  await nextTick()
  await nextTick()
  assert.equal(mobileSearch().props['aria-expanded'], true)
  assert.equal(focused, 1)
  media.dispatchEvent(Object.assign(new Event('change'), { matches: false }))
  await nextTick()
  assert.equal(mobileSearch().props['aria-expanded'], false)
  assert.ok(hasClass(upgrade(), 'bar__tool--upgrade'))
})

test('system logs show old and new timestamps consistently and use the applied filters for pagination', async t => {
  const calls = []
  const firstPage = [
    { timestamp: '2026-12-04T14:14:08.088550+08:00', level: '\x1b[31mERROR\x1b[0m', logger: 'app.sign', message: '失败', extra: { exception: 'stack\nerror', account_id: 5 } },
    { timestamp: '2026-12-04 14:14:07', level: 'INFO', logger: 'app.sign', message: '日志' },
    { timestamp: '2026-12-03T16:00:00Z', level: 'DEBUG', logger: 'app.sign', message: '启动' },
  ]
  const SystemLogsTab = loadComponent('components/settings/SystemLogsTab.vue', {
    '../../ui': {
      UiButton: passthrough('button'), UiCheckbox: passthrough('div'), UiDropdown: passthrough('div'),
      UiInput: passthrough('div'), UiLoading: passthrough('div'), UiModal: passthrough('div'), UiSelect: passthrough('select'),
    },
    '../../api': { logsApi: {
      getFiles: async () => ({ data: [{ name: 'app.log', size_display: '2 KB' }, { name: 'error.log', size_display: '1 KB' }] }),
      getLogs: async params => {
        calls.push(params)
        return { data: { logs: params.offset ? [] : firstPage, total: 4, has_more: !params.offset } }
      },
    } },
    '../../utils/auth': {},
    '../../utils/apiError': {},
  })
  const root = mount(t, SystemLogsTab)
  const settle = async () => { await nextTick(); await nextTick() }
  await settle()

  const timestamp = text => find(root, node => node.tag === 'time' && node.text === text)
  assert.equal(timestamp('2026-12-04 14:14:08').props.datetime, '2026-12-04T14:14:08+08:00')
  assert.ok(timestamp('2026-12-04 14:14:07'))
  assert.ok(timestamp('2026-12-04 00:00:00'))
  assert.ok(find(root, node => node.props['data-level'] === 'ERROR'))
  assert.ok(find(root, node => node.tag === 'pre' && node.text === 'stack\nerror'))

  find(root, node => hasClass(node, 'log-file-filter')).props['onUpdate:value']('error.log')
  await settle()
  assert.equal(calls.at(-1).file, 'error.log')
  find(root, node => hasClass(node, 'log-level-filter')).props['onUpdate:value']('ERROR')
  await settle()
  assert.equal(calls.at(-1).level, 'ERROR')
  find(root, node => hasClass(node, 'log-search')).props['onUpdate:value']('尚未提交')
  const more = find(root, node => node.tag === 'button' && find(node, child => child.text?.trim() === '加载更多'))
  assert.ok(more)
  more.props.onClick()
  await settle()
  assert.deepEqual(calls.at(-1), { file: 'error.log', level: 'ERROR', keyword: undefined, lines: 100, offset: 3 })
})

const settleDetail = async () => { await new Promise(resolve => setImmediate(resolve)); await nextTick() }
function emitInHost(node, event, value) {
  for (const handler of [node.props[event]].flat()) handler(value)
}
const findText = (root, tag, text) => find(root, node => node.tag === tag && !!find(node, child => child.text?.trim() === text))
const loadDetailFormat = () => loadModule(readFileSync(new URL('../src/composables/useFormat.ts', import.meta.url), 'utf8'))

test('account sign history distinguishes already signed, keeps date filters across pages and retries a failed page', async t => {
  const calls = []
  const formats = loadDetailFormat()
  const localToday = formats.useFormat().formatDate(Date.now())
  const rows = [
    { id: 1, sign_time: `${localToday}T15:49:51`, status: 'already_signed', success: false, message: '今日已签到' },
    { id: 2, sign_time: `${localToday}T15:42:32`, status: 'failed', success: false, message: '请求失败' },
    { id: 3, sign_time: `${localToday}T15:41:10`, success: true, reward_quota: 1, reward_display: '1 次' },
  ]
  let failNext = true
  const History = loadComponent('components/dashboard/AccountSignHistory.vue', {
    'vue-router': { RouterLink: passthrough('a') },
    '../../ui': { UiButton: passthrough('button'), UiPagination: passthrough('pager'), UiSpinner: passthrough('span') },
    '../../composables': formats,
    '../../utils': { formatRewardAmount: (_, __, label) => label },
    '../../api': {
      accountApi: { getSignLogs: async (id, page, size) => { calls.push({ id, page, size }); return { data: { items: rows, total: 35 } } } },
      signApi: { getAllLogs: async params => {
        calls.push(params)
        if (params.page === 2 && failNext) { failNext = false; throw new Error('加载失败') }
        return { data: { items: rows.slice(0, 1), total: params.size === 100 ? 1 : 32 } }
      } },
    },
  })
  const root = mount(t, History, { accountId: 5 })
  await settleDetail()
  assert.deepEqual(calls[0], { id: 5, page: 1, size: 10 })
  assert.ok(find(root, node => hasClass(node, 'row-status--already_signed')))
  assert.ok(find(root, node => hasClass(node, 'row-status--failed')))
  assert.ok(find(root, node => hasClass(node, 'row-status--success')))
  assert.ok(find(root, node => node.tag === 'li' && node.props.title === `${localToday} · 已签到`))
  assert.ok(findText(root, 'time', `${localToday} 15:49:51`))

  const month = () => findText(root, 'button', '近 30 天')
  const pager = () => find(root, node => node.tag === 'pager')
  month().props.onClick()
  await settleDetail()
  assert.equal(month().props['aria-pressed'], true)
  const initialFilter = calls.at(-1)
  assert.ok(initialFilter.start_date < calls[1].start_date)
  assert.deepEqual({ ...initialFilter, start_date: '' }, { account_id: 5, start_date: '', page: 1, size: 10 })
  pager().props['onUpdate:page'](2)
  await settleDetail()
  assert.ok(findText(root, 'span', '加载失败'))
  findText(root, 'button', '重试').props.onClick()
  await settleDetail()
  assert.deepEqual(calls.at(-1), { ...initialFilter, page: 2 })
  assert.equal(pager().props.page, 2)
  pager().props['onUpdate:pageSize'](20)
  await settleDetail()
  assert.deepEqual(calls.at(-1), { ...initialFilter, size: 20 })
  assert.equal(pager().props.page, 1)
})

test('account detail reads caches by default, sends each manual sign and omits unsupported HTTP account info', async t => {
  const route = reactive({ params: { id: '5' } })
  const notifications = []
  const io = []
  let onEvent
  let refreshFromShell
  stubGlobal(t, 'window', { $notify: (...args) => notifications.push(args) })
  const formats = loadDetailFormat()
  const history = {
    props: ['accountId'],
    setup(props, { expose }) {
      expose({ refresh: async reset => { io.push(['history', props.accountId, reset]); return true } })
      return () => h('history-panel', { 'account-id': props.accountId })
    },
  }
  const makeAccount = id => ({
    id, username: `account_${id}`, is_active: true, health_status: 'unknown',
    updated_at: '2026-12-04T15:42:22',
    platform: { id, name: `Platform ${id}`, base_url: 'https://example.test/', adapter_type: id === 5 ? 'new_api' : 'http' },
  })
  const View = loadComponent('views/AccountDetail.vue', {
    'vue-router': { RouterLink: passthrough('a'), useRoute: () => route },
    '../components/dashboard': { AccountModal: passthrough('account-modal') },
    '../components/dashboard/AccountSignHistory.vue': { default: history },
    '../ui': { UiButton: passthrough('button'), UiSpinner: passthrough('span') },
    '../composables': { ...formats, useEventStream: callback => { onEvent = callback }, useViewRefresh: callback => { refreshFromShell = callback } },
    '../utils/accountEdit': loadModule(readFileSync(new URL('../src/utils/accountEdit.ts', import.meta.url), 'utf8')),
    '../utils': { normalizeExternalUrl: url => url, formatQuota: amount => `$${(amount / 500000).toFixed(2)}` },
    '../api': {
      accountApi: {
        get: async id => { io.push(['profile', id]); return { data: makeAccount(id) } },
        getCachedInfo: async id => { io.push(['cache', id]); return { data: { quota_display: '$12.00', quota_percent: '60.00%' } } },
        getInfo: async id => { io.push(['live', id]); return { data: { quota_display: '$15.00' } } },
        healthCheck: async id => { io.push(['health', id]); return { data: { health_status: 'healthy' } } },
      },
      groupsApi: { getList: async () => ({ data: [] }) },
      signApi: { sign: async id => {
        io.push(['sign', id])
        return { data: { status: 'already_signed', success: false, message: '今日已签到' } }
      } },
    },
  })
  const root = mount(t, View)
  await settleDetail()
  assert.deepEqual(io, [['profile', 5], ['cache', 5]])
  assert.ok(find(root, node => hasClass(node, 'quota-strip')))
  onEvent({ type: 'sign_completed', account_id: 5, success: true })
  await settleDetail()
  await refreshFromShell()
  assert.ok(!io.some(([kind]) => kind === 'live' || kind === 'sign'))

  const button = text => findText(root, 'button', text)
  await button('立即签到').props.onClick()
  await settleDetail()
  await button('立即签到').props.onClick()
  await settleDetail()
  assert.deepEqual(io.filter(([kind]) => kind === 'sign'), [['sign', 5], ['sign', 5]])
  assert.deepEqual(notifications.slice(-2), [['今日已签到', 'success'], ['今日已签到', 'success']])
  await button('健康检查').props.onClick()
  assert.ok(io.some(([kind, id]) => kind === 'health' && id === 5))
  assert.ok(!io.some(([kind]) => kind === 'live'))
  await button('刷新').props.onClick()
  assert.deepEqual(io.filter(([kind]) => kind === 'live'), [['live', 5]])

  route.params.id = '7'
  await settleDetail()
  assert.equal(find(root, node => node.tag === 'h1').text, 'account_7')
  assert.equal(find(root, node => node.tag === 'history-panel').props['account-id'], 7)
  assert.ok(!find(root, node => hasClass(node, 'quota-strip')))
  assert.ok(!button('健康检查'))
  await button('刷新').props.onClick()
  assert.ok(!io.some(([kind, id]) => id === 7 && (kind === 'cache' || kind === 'live')))
})


test('statistics selects the previous calendar month from month end and ignores stale trend responses', async t => {
  const OriginalDate = Date
  const now = new OriginalDate(2026, 2, 31, 12).getTime()
  stubGlobal(t, 'Date', class extends OriginalDate {
    constructor(...args) { super(...(args.length ? args : [now])) }
    static now() { return now }
  })
  stubGlobal(t, 'document', { documentElement: { dataset: { theme: 'light' } } })
  const calls = []
  let finishThirty
  const point = date => ({ date, total: 1, success: 1, fail: 0 })
  const Stats = loadComponent('views/Statistics.vue', {
    'vue-router': { RouterLink: passthrough('a') },
    '../components/dashboard/TrendChart.vue': { default: passthrough('trend-chart') },
    '../ui': { DataGrid: passthrough('grid'), UiButton: passthrough('button'), UiPagination: passthrough('nav'), UiSelect: passthrough('select'), UiSpinner: passthrough('span') },
    '../utils': { formatRewardTotals: (_, fallback) => fallback },
    '../composables': { ...loadDetailFormat(), useViewRefresh: () => {} },
    '../api': { statisticsApi: {
      getOverview: async () => ({ data: { month_success: 1, month_total: 2, success_rate: 50 } }),
      getMonthly: async () => ({ data: [] }),
      getAccounts: async () => ({ data: { items: [], total: 0, page: 1 } }),
      getDaily: async (days, start, end) => {
        if (start) { calls.push([start, end]); return { data: [point(end)] } }
        if (days === 30) return new Promise(resolve => { finishThirty = resolve })
        return { data: [point(days === 60 ? '2026-03-01' : '2026-03-31')] }
      },
    } },
  })
  const root = mount(t, Stats)
  await settleDetail()
  assert.deepEqual(calls.at(-1), ['2026-03-01', '2026-03-31'])
  find(root, node => node.tag === 'button' && node.props['aria-label'] === '上一个月').props.onClick()
  await settleDetail()
  assert.deepEqual(calls.at(-1), ['2026-02-01', '2026-02-28'])
  const februaryLink = find(root, node => node.tag === 'a' && node.props.to?.name === 'sign-logs')
  assert.deepEqual(februaryLink.props.to.query, { start_date: '2026-02-28', end_date: '2026-02-28' })

  findText(root, 'button', '30 天').props.onClick()
  await settleDetail()
  findText(root, 'button', '60 天').props.onClick()
  await settleDetail()
  finishThirty({ data: [point('2026-03-15')] })
  await settleDetail()
  assert.equal(find(root, node => node.tag === 'trend-chart').props.data[0].date, '2026-03-01')
})

test('sign logs use the explicit sign status and preserve it across pagination', async t => {
  const route = reactive({ query: { status: 'already_signed', account_id: '7', start_date: '2026-12-04', end_date: '2026-12-04' } })
  const calls = []
  const Logs = loadComponent('views/SignLogs.vue', {
    'vue-router': { useRoute: () => route, useRouter: () => ({}) },
    '../ui': { DataGrid: passthrough('grid'), UiButton: passthrough('button'), UiDateRange: passthrough('date-range'), UiPagination: passthrough('pager'), UiSelect: passthrough('select'), UiTag: passthrough('tag') },
    '../composables': { ...loadDetailFormat(), useViewRefresh: () => {} },
    '../utils': {},
    '../utils/apiError': { apiError: () => '加载失败' },
    '../api': { accountApi: { getList: async () => ({ data: [] }) }, signApi: {
      getAllLogs: async params => { calls.push(params); return { data: { items: [], total: 30 } } },
    } },
  })
  const root = mount(t, Logs)
  await settleDetail()
  assert.deepEqual(calls[0], { page: 1, size: 10, account_id: 7, status: 'already_signed', start_date: '2026-12-04', end_date: '2026-12-04', sort_by: 'sign_time', sort_order: 'desc' })
  emitInHost(find(root, node => node.tag === 'pager'), 'onUpdate:page', 2)
  await settleDetail()
  assert.deepEqual(calls[1], { ...calls[0], page: 2 })
  route.query.status = 'failed'
  await settleDetail()
  assert.deepEqual(calls[2], { ...calls[0], status: 'failed' })
})

test('audit pagination and export use the applied local-day filters and reject HTTP errors', async t => {
  const calls = []
  const exports = []
  const notices = []
  stubGlobal(t, 'window', { $notify: (...args) => notices.push(args) })
  stubGlobal(t, 'fetch', async () => ({ ok: false, status: 403, json: async () => ({ detail: '没有导出权限' }) }))
  const Audit = loadComponent('components/settings/AuditLogsTab.vue', {
    '../../ui': { DataGrid: passthrough('grid'), UiButton: passthrough('button'), UiDateRange: passthrough('date-range'), UiInput: passthrough('input'), UiModal: passthrough('dialog'), UiPagination: passthrough('pager'), UiSelect: passthrough('select') },
    '../../composables': { ...loadDetailFormat(), useViewRefresh: () => {} },
    '../../utils/apiError': loadModule(readFileSync(new URL('../src/utils/apiError.ts', import.meta.url), 'utf8')),
    '../../utils/auth': { getToken: () => 'test-session' },
    '../../api': { auditApi: {
      getActions: async () => ({ data: [] }),
      getLogs: async params => { calls.push(params); return { success: true, data: { items: [], total: 35 } } },
      export: params => { exports.push(params); return '/audit-export' },
    } },
  })
  const root = mount(t, Audit)
  await settleDetail()
  const keyword = () => find(root, node => node.props['aria-label'] === '关键词')
  keyword().props['onUpdate:value'](' 首次搜索 ')
  find(root, node => node.tag === 'date-range').props['onUpdate:value']([
    new Date(2026, 11, 4).getTime(), new Date(2026, 11, 4, 23, 59, 59, 999).getTime(),
  ])
  find(root, node => node.tag === 'form').props.onSubmit({ preventDefault() {} })
  await settleDetail()
  const applied = { keyword: '首次搜索', start_date: '2026-12-04', end_date: '2026-12-04' }
  assert.deepEqual(calls.at(-1), { ...applied, page: 1, size: 10 })
  keyword().props['onUpdate:value']('还没有提交')
  emitInHost(find(root, node => node.tag === 'pager'), 'onUpdate:page', 2)
  await settleDetail()
  assert.deepEqual(calls.at(-1), { ...applied, page: 2, size: 10 })
  await findText(root, 'button', '导出').props.onClick()
  assert.deepEqual(exports.at(-1), { ...applied, format: 'csv' })
  assert.deepEqual(notices.at(-1), ['没有导出权限', 'error'])
})

test('login returns to the requested local page without accepting an external redirect', async t => {
  const route = reactive({ query: { redirect: '/logs?status=already_signed' } })
  const redirects = []
  stubGlobal(t, 'window', { $notify() {} })
  const Login = loadComponent('views/Login.vue', {
    'vue-router': { useRoute: () => route, useRouter: () => ({
      replace: async path => { redirects.push(path) }, resolve: path => ({ name: path === '/login' ? 'login' : 'sign-logs' }),
    }) },
    '../ui': { UiButton: passthrough('button'), UiInput: passthrough('input') },
    '../api': { authApi: { login: async () => ({ success: true, data: { access_token: 'test-session' } }) } },
    '../utils/auth': { setToken() {} },
    '../utils/apiError': {},
  })
  const root = mount(t, Login)
  emitInHost(find(root, node => node.props.id === 'login-username'), 'onUpdate:value', 'tester')
  emitInHost(find(root, node => node.props.id === 'login-password'), 'onUpdate:value', 'form-password')
  const submit = () => find(root, node => node.tag === 'form').props.onSubmit({ preventDefault() {} })
  await submit()
  route.query.redirect = '//external.invalid'
  await submit()
  route.query.redirect = '/login'
  await submit()
  assert.deepEqual(redirects, ['/logs?status=already_signed', '/', '/'])
})
