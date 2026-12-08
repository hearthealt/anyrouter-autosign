<template>
  <router-view v-if="isLoginPage || route.meta.standalone" />
  <div v-else class="shell">
    <a class="skip-link" href="#main-content">跳到内容</a>
    <header class="site-header">
      <div class="site-header__inner" :class="{ 'is-searching': mobileSearchOpen }">
        <RouterLink to="/" class="site-brand" aria-label="AnyRouter，返回总览">
          <img src="/favicon.svg" class="brand-mark" width="34" height="34" alt="" />
          <span class="site-brand__name">AnyRouter</span>
        </RouterLink>
        <nav class="site-nav" aria-label="主导航">
          <RouterLink v-for="item in menuItems" :key="item.path" :to="item.path" class="site-nav__link"
            :class="{ 'is-active': isActive(item.path) }" :aria-current="isActive(item.path) ? 'page' : undefined" :aria-label="item.label">
            <span class="site-nav__label">{{ item.label }}</span>
            <span class="site-nav__short" aria-hidden="true">{{ item.short }}</span>
          </RouterLink>
        </nav>
        <form id="site-search" class="bar__search" role="search" @submit.prevent="handleGlobalSearch">
          <UiPopover
            trigger="manual"
            placement="bottom-end"
            :show="searchResults.length > 0"
            :width="420"
            bare
            @update:show="(show: boolean) => !show && (searchResults = [])"
          >
            <template #trigger>
              <UiInput
                ref="searchInput"
                v-model:value="searchKeyword"
                class="bar__field"
                placeholder="搜索账号、日志"
                aria-label="搜索账号或签到记录"
                size="small"
                clearable
                enterkeyhint="search"
              >
                <template #prefix>
                  <UiSpinner v-if="searchLoading" :size="12" />
                  <Search v-else :size="14" />
                </template>
                <template #suffix>
                  <UiButton v-if="phoneHeader" quaternary size="tiny" native-type="submit" :disabled="searchLoading" aria-label="提交搜索">
                    <template #icon><Search :size="16" /></template>
                  </UiButton>
                  <button
                    type="button"
                    class="bar__kbd"
                    aria-label="打开命令面板 (Ctrl/Cmd+K)"
                    @click="showCommandPalette = true"
                  >
                    <kbd>{{ modKeyLabel }}</kbd><kbd>K</kbd>
                  </button>
                </template>
              </UiInput>
            </template>

            <div class="hits">
              <button
                v-for="(result, index) in searchResults"
                :key="index"
                type="button"
                class="hits__row"
                @click="handleSearchResultClick(result)"
              >
                <span class="hits__kind" :class="result.type">
                  {{ result.type === 'account' ? '账号' : '日志' }}
                </span>
                <span class="hits__body">
                  <span class="hits__title">{{ result.title }}</span>
                  <span class="hits__desc">{{ result.description }}</span>
                </span>
              </button>
            </div>
          </UiPopover>
        </form>

        <div class="bar__tools">
          <div class="bar__actions" role="group" aria-label="站点工具">
            <UiButton quaternary size="small" class="bar__tool bar__mobile-search" :aria-label="mobileSearchOpen ? '关闭搜索' : '搜索账号或签到记录'"
              :aria-expanded="mobileSearchOpen" aria-controls="site-search" @click="toggleMobileSearch">
              <template #icon><component :is="mobileSearchOpen ? X : Search" :size="17" /></template>
            </UiButton>
            <UiButton quaternary size="small" class="bar__tool" aria-label="快捷键" title="快捷键" @click="showShortcutsHelp = true">
              <template #icon><Keyboard :size="16" /></template>
            </UiButton>
            <UiButton quaternary size="small" class="bar__tool" :class="{ 'bar__tool--upgrade': versionStore.hasNewVersion }"
              :aria-label="updateLabel" :title="updateLabel" @click="openVersionDialog">
              <template #icon><CloudDownload :size="17" :stroke-width="1.9" /></template>
            </UiButton>
            <UiButton quaternary size="small" class="bar__tool" :aria-label="themeActionLabel" :title="themeActionLabel" @click="toggleTheme">
              <template #icon><component :is="currentTheme === 'dark' ? Sun : Moon" :size="16" /></template>
            </UiButton>
          </div>
          <div class="bar__identity">
            <NotificationCenter />
            <UiDropdown :options="userMenuOptions" @select="handleUserMenuSelect" v-slot="{ expanded }">
              <UiButton quaternary size="small" class="bar__user" :aria-label="`${username} 的用户菜单`" :title="username"
                aria-haspopup="menu" :aria-expanded="expanded">
                <template #icon>
                  <svg class="bar__avatar" viewBox="0 0 32 32" width="30" height="30" aria-hidden="true">
                    <rect x="1" y="1" width="30" height="30" rx="10" class="avatar-bg" />
                    <path d="M6 25v-2a6 6 0 0 1 6-6h8a6 6 0 0 1 6 6v2Z" class="avatar-body" />
                    <path d="m9 25 6-6 7 6Z" class="avatar-accent" />
                    <circle cx="16" cy="11" r="5" class="avatar-head" />
                  </svg>
                </template>
                <span class="bar__username">{{ username }}</span>
                <ChevronDown :size="12" class="bar__chevron" aria-hidden="true" />
              </UiButton>
            </UiDropdown>
          </div>
        </div>
      </div>
    </header>
    <main id="main-content" class="stage" tabindex="-1">
      <router-view />
    </main>
  </div>

  <PasswordModal v-model:show="showPasswordModal" @changed="handlePasswordChanged" />
  <ShortcutsHelpModal v-model:show="showShortcutsHelp" />
  <VersionUpdateModal v-model:show="showVersionModal" />
  <CommandPalette v-model:show="showCommandPalette" @request-refresh="refreshBus.trigger()" />
</template>
<script setup lang="ts">
import { ref, computed, nextTick, onMounted, onBeforeUnmount, provide, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChevronDown, CloudDownload, Keyboard, KeyRound, LogOut, Moon, Search, Sun, X } from 'lucide-vue-next'
import { UiButton, UiDropdown, UiInput, UiPopover, UiSpinner } from './ui'
import { authApi, accountApi, signApi } from './api'
import type { Account, SignLog } from './types'
import { removeToken, isLoggedIn } from './utils/auth'
import { getActiveTheme, setThemeMode, type ThemeMode } from './utils'
import { provideViewRefresh, useShortcuts } from './composables'
import { useVersionStore } from './stores'
import { openVersionDialogKey } from './composables/versionDialog'
import { useAutoVersionCheck } from './composables/useAutoVersionCheck'
import PasswordModal from './components/layout/PasswordModal.vue'
import ShortcutsHelpModal from './components/layout/ShortcutsHelpModal.vue'
import CommandPalette from './components/layout/CommandPalette.vue'
import NotificationCenter from './components/layout/NotificationCenter.vue'
import VersionUpdateModal from './components/layout/VersionUpdateModal.vue'

interface GlobalSearchResult {
  type: 'account' | 'log'
  title: string
  description: string
  data: Account | SignLog
}

const route = useRoute()
const router = useRouter()
const versionStore = useVersionStore()
const currentUser = ref<{ username: string } | null>(null)
const username = computed(() => currentUser.value?.username || 'admin')
const currentTheme = ref<'light' | 'dark'>(getActiveTheme())
const themeActionLabel = computed(() => currentTheme.value === 'dark' ? '切换浅色模式' : '切换深色模式')
const updateLabel = computed(() => versionStore.hasNewVersion ? `发现新版本 ${versionStore.latestTag}，查看升级` : '版本与更新')

const refreshBus = provideViewRefresh()

const showShortcutsHelp = ref(false)
const showCommandPalette = ref(false)
const showVersionModal = ref(false)
const showPasswordModal = ref(false)

function openVersionDialog() {
  showVersionModal.value = true
}
provide(openVersionDialogKey, openVersionDialog)


const buildLocalDateParam = (value: string) => {
  const date = new Date(value)
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const buildLogRouteQuery = (log: SignLog) => {
  const signDate = buildLocalDateParam(log.sign_time)
  return {
    account_id: String(log.account_id),
    status: log.status || (log.success ? 'success' : 'failed'),
    start_date: signDate,
    end_date: signDate
  }
}

useShortcuts([
  {
    key: 'mod+k',
    description: '打开命令面板',
    allowInInput: true,
    handler: () => { showCommandPalette.value = true }
  },
  {
    key: 'shift+?',
    description: '显示快捷键帮助',
    handler: () => { showShortcutsHelp.value = true }
  },
  { keys: 'g d', description: '跳转 总览面板', handler: () => { void router.push('/') } },
  { keys: 'g a', description: '跳转 账号管理', handler: () => { void router.push('/accounts') } },
  { keys: 'g l', description: '跳转 签到记录', handler: () => { void router.push('/logs') } },
  { keys: 'g s', description: '跳转 数据统计', handler: () => { void router.push('/statistics') } },
  { keys: 'g p', description: '跳转 平台管理', handler: () => { void router.push('/platforms') } },
  { keys: 'g c', description: '跳转 系统设置', handler: () => { void router.push('/settings') } },
])

const searchKeyword = ref('')
const searchLoading = ref(false)
const searchResults = ref<GlobalSearchResult[]>([])
const searchInput = ref<InstanceType<typeof UiInput> | null>(null)
const phoneQuery = window.matchMedia('(max-width: 640px)')
const phoneHeader = ref(phoneQuery.matches)
const mobileSearchOpen = ref(false)
let searchRequest = 0

function resetSearchResults() {
  searchRequest++
  searchLoading.value = false
  searchResults.value = []
}

function closeMobileSearch() {
  mobileSearchOpen.value = false
  resetSearchResults()
}

async function toggleMobileSearch() {
  if (mobileSearchOpen.value) {
    closeMobileSearch()
    return
  }
  mobileSearchOpen.value = true
  await nextTick()
  searchInput.value?.focus()
}

watch(searchKeyword, resetSearchResults, { flush: 'sync' })
watch(() => route.fullPath, closeMobileSearch)

const handlePasswordChanged = () => {
  removeToken()
  currentUser.value = null
  router.push('/login')
}

const isLoginPage = computed(() => route.path === '/login')
useAutoVersionCheck(computed(() => !isLoginPage.value && isLoggedIn()))
const modKeyLabel = computed(() => /mac/i.test(navigator.platform) ? '⌘' : 'Ctrl')

const menuItems = [
  { path: '/', label: '总览', short: '总览' },
  { path: '/accounts', label: '账号管理', short: '账号' },
  { path: '/logs', label: '签到记录', short: '签到' },
  { path: '/statistics', label: '数据统计', short: '统计' },
  { path: '/platforms', label: '平台管理', short: '平台' },
  { path: '/settings', label: '系统设置', short: '设置' },
]

const userMenuOptions = [
  { label: '修改密码', key: 'change-password', icon: KeyRound },
  { label: '退出登录', key: 'logout', icon: LogOut, tone: 'error' as const },
]

const isActive = (path: string) => {
  if (path === '/') return route.path === '/'
  if (path === '/accounts') return route.path === '/accounts' || route.path.startsWith('/account/')
  return route.path.startsWith(path)
}

const toggleTheme = () => {
  const newTheme: ThemeMode = currentTheme.value === 'light' ? 'dark' : 'light'
  setThemeMode(newTheme)
  currentTheme.value = newTheme
}

/* ───────────────────────────── 全局搜索 */

const handleGlobalSearch = async () => {
  const keyword = searchKeyword.value.trim()
  if (!keyword || searchLoading.value) return

  const request = ++searchRequest
  const results: GlobalSearchResult[] = []
  searchLoading.value = true
  searchResults.value = []

  try {
    const keyword_lower = keyword.toLowerCase()

    try {
      const accountRes = await accountApi.getList()
      if (Array.isArray(accountRes.data)) {
        accountRes.data.forEach((account: Account) => {
          const userId = account.external_user_id || String(account.anyrouter_user_id ?? account.id)
          if (
            account.username?.toLowerCase().includes(keyword_lower) ||
            account.display_name?.toLowerCase().includes(keyword_lower) ||
            userId.includes(keyword)
          ) {
            results.push({
              type: 'account',
              title: account.display_name || account.username || `账号 ${userId}`,
              description: `用户 ID：${userId}`,
              data: account
            })
          }
        })
      }
    } catch (e) {
      console.error('Search accounts failed:', e)
    }

    if (request !== searchRequest) return
    try {
      const logsRes = await signApi.getAllLogs({ size: 50 })
      if (logsRes.data?.items) {
        logsRes.data.items.forEach((log: SignLog) => {
          if (
            log.account?.username?.toLowerCase().includes(keyword_lower) ||
            log.account_id?.toString().includes(keyword) ||
            log.message?.toLowerCase().includes(keyword_lower)
          ) {
            results.push({
              type: 'log',
              title: `${log.account?.username || '未知账号'} - ${log.success ? '成功' : '失败'}`,
              description: `时间: ${new Date(log.sign_time).toLocaleString()}`,
              data: log
            })
          }
        })
      }
    } catch (e) {
      console.error('Search logs failed:', e)
    }

    if (request !== searchRequest) return
    searchResults.value = results
    if (results.length === 0) {
      window.$notify('未找到相关内容', 'info')
    }
  } catch (e) {
    if (request === searchRequest) window.$notify('搜索失败', 'error')
  } finally {
    if (request === searchRequest) searchLoading.value = false
  }
}

const handleSearchResultClick = (result: GlobalSearchResult) => {
  searchKeyword.value = ''
  closeMobileSearch()

  if (result.type === 'account') {
    router.push(`/account/${(result.data as Account).id}`)
  } else if (result.type === 'log') {
    router.push({
      path: '/logs',
      query: buildLogRouteQuery(result.data as SignLog)
    })
  }
}

const handleUserMenuSelect = (key: string | number) => {
  if (key === 'logout') {
    removeToken()
    currentUser.value = null
    window.$notify('已退出登录', 'success')
    router.push('/login')
  } else if (key === 'change-password') {
    showPasswordModal.value = true
  }
}

const loadCurrentUser = async () => {
  if (!isLoggedIn()) return
  try {
    const res: any = await authApi.getMe()
    if (res.success) {
      currentUser.value = res.data
    }
  } catch (e) {
    // 忽略错误
  }
}

watch(
  () => route.path,
  (path) => {
    if (path === '/login' || !isLoggedIn()) return
    if (!currentUser.value) void loadCurrentUser()
  },
  { immediate: true }
)

let mediaQuery: MediaQueryList | null = null
function onHeaderWidthChange(event: MediaQueryListEvent) {
  phoneHeader.value = event.matches
  closeMobileSearch()
}

function onSystemThemeChange(e: MediaQueryListEvent) {
  const stored = localStorage.getItem('anyrouter-theme')
  if (!stored || stored === 'auto') {
    currentTheme.value = e.matches ? 'dark' : 'light'
  }
}

onMounted(() => {
  mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')
  mediaQuery.addEventListener('change', onSystemThemeChange)
  phoneQuery.addEventListener('change', onHeaderWidthChange)
})

onBeforeUnmount(() => {
  mediaQuery?.removeEventListener('change', onSystemThemeChange)
  phoneQuery.removeEventListener('change', onHeaderWidthChange)
})
</script>

<style scoped>
.shell { --site-header-height: 65px; min-height: 100dvh; min-width: 0; }
.skip-link { position: fixed; z-index: var(--z-toast); top: 8px; left: 8px; padding: 6px 10px; background: var(--surface-raised); transform: translateY(-180%); }
.skip-link:focus { transform: none; }
.site-header { position: sticky; inset-block-start: 0; z-index: var(--z-sticky); background: var(--surface-raised); border-bottom: 1px solid var(--line); }
.site-header__inner, .stage { width: 100%; min-width: 0; margin-inline: auto; }
.site-header__inner {
  display: grid;
  grid-template: 'brand nav search tools' minmax(64px, auto) / auto max-content minmax(0, 1fr) auto;
  align-items: center;
  column-gap: clamp(12px, 1.55vw, 24px);
  max-width: 1736px;
  padding-inline: clamp(16px, 2.4vw, 38px);
}
.stage { max-width: 1664px; padding-inline: clamp(16px, 3.2vw, 56px); }
.site-brand { grid-area: brand; justify-self: start; display: inline-flex; align-items: center; flex: none; gap: 10px; color: var(--ink-max); font-size: 19px; font-weight: 720; letter-spacing: -.045em; white-space: nowrap; }
.brand-mark { display: block; flex: none; width: 34px; height: 34px; }
.site-nav { grid-area: nav; display: flex; align-self: stretch; gap: 2px; min-width: 0; }
.site-nav__short { display: none; }
.site-nav__link { position: relative; display: inline-flex; align-items: center; padding: 0 clamp(7px, .8vw, 13px); color: var(--ink-muted); font-size: 13px; font-weight: 580; white-space: nowrap; }
.site-nav__link:hover, .site-nav__link.is-active { color: var(--signal-deep); }
.site-nav__link.is-active::after { position: absolute; inset: auto 8px -1px; height: 3px; border-radius: 2px 2px 0 0; background: var(--signal); content: ''; }
.site-nav__link:focus-visible { outline: 2px solid var(--signal-deep); outline-offset: -3px; box-shadow: none; }
.bar__search { grid-area: search; justify-self: end; width: 100%; max-width: 248px; min-width: 0; }
.bar__search :deep(.ui-pop__anchor) { width: 100%; }
.bar__field { width: 100%; border-radius: 7px; background: var(--surface-inset); }
.bar__kbd { display: inline-flex; gap: 3px; align-items: center; padding: 1px 4px; border: 1px solid var(--line); border-radius: 4px; background: var(--surface-raised); color: var(--ink-muted); font-size: 11px; white-space: nowrap; }
.bar__kbd kbd { font-family: inherit; }
.bar__kbd:hover { color: var(--signal-deep); }
.bar__tools { grid-area: tools; justify-self: end; }
.bar__tools, .bar__actions, .bar__identity { display: flex; flex: none; align-items: center; gap: 3px; }
.bar__identity { margin-left: 5px; padding-left: 7px; border-left: 1px solid var(--line-faint); }
.bar__tool.ui-btn, .bar__user.ui-btn { height: 34px; border-radius: 7px; }
.bar__tool.ui-btn { width: 34px; padding-inline: 0; }
.bar__mobile-search.ui-btn { display: none; }
.bar__tool--upgrade.ui-btn { color: var(--ok); background: var(--ok-wash); }
.bar__tool--upgrade.ui-btn:hover:not(:disabled) { color: var(--ok); background: color-mix(in srgb, var(--ok) 17%, var(--surface-raised)); }
.bar__user.ui-btn { gap: 6px; padding: 0 5px 0 2px; }
.bar__user :deep(.ui-btn__label) { display: flex; align-items: center; gap: 5px; }
.bar__avatar { display: block; flex: none; }
.avatar-bg { fill: var(--surface-active); stroke: var(--line); }
.avatar-body { fill: var(--signal-deep); }
.avatar-accent { fill: var(--signal); }
.avatar-head { fill: var(--signal-deep); }
.bar__username { max-width: 88px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bar__chevron { color: var(--ink-faint); }
.stage { padding-top: 25px; padding-bottom: 55px; }
.stage:focus { box-shadow: none; }
.hits { display: grid; max-height: 380px; overflow-y: auto; padding: 6px; }
.hits__row { display: flex; align-items: flex-start; gap: var(--s3); width: 100%; padding: 10px; border: 0; border-radius: 6px; background: transparent; text-align: left; }
.hits__row:hover { background: var(--surface-hover); }
.hits__kind { flex-shrink: 0; padding: 2px 6px; border-radius: 4px; font-size: var(--fn-2xs); font-weight: 600; }
.hits__kind.account { background: var(--signal-wash); color: var(--signal-deep); }
.hits__kind.log { background: var(--info-wash); color: var(--info); }
.hits__body { display: grid; gap: 1px; min-width: 0; }
.hits__title { overflow: hidden; color: var(--ink-max); font-size: var(--fn-sm); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.hits__desc { color: var(--ink-muted); font-size: var(--fn-xs); overflow-wrap: anywhere; }
@media (max-width: 1199px) { .bar__kbd { display: none; } }
@media (max-width: 1280px) { .bar__username { display: none; } }
@media (max-width: 1080px) {
  .shell { --site-header-height: 99px; }
  .site-header__inner {
    grid-template: 'brand search tools' minmax(55px, auto) 'nav nav nav' 43px / auto minmax(0, 1fr) auto;
    column-gap: 14px;
  }
  .bar__search { max-width: 310px; }
  .site-nav { justify-content: space-between; gap: 2px; border-top: 1px solid var(--line-faint); }
  .site-nav__link { flex: 1; justify-content: center; padding-inline: 6px; }
  .site-nav__link.is-active::after { inset-inline: 12px; bottom: 0; }
  .stage { padding-top: 20px; }
}
@media (max-width: 640px) {
  .shell { --site-header-height: 93px; }
  .site-header__inner {
    grid-template: 'brand tools' 50px 'nav nav' 42px 'search search' auto / minmax(0, 1fr) auto;
    padding-inline: 12px;
    column-gap: 7px;
  }
  .stage { padding: 16px 12px 32px; }
  .site-brand { min-width: 0; gap: 6px; font-size: 16px; }
  .brand-mark { width: 29px; height: 29px; }
  .bar__search, .bar__user :deep(.ui-btn__label), .site-nav__label { display: none; }
  .site-header__inner.is-searching .bar__search { display: block; max-width: none; padding-block: 6px 9px; }
  .bar__field { min-height: 38px; }
  .bar__field :deep(.ui-input__control) { font-size: 16px; }
  .bar__mobile-search.ui-btn { display: inline-flex; }
  .bar__tools, .bar__actions, .bar__identity { gap: 1px; }
  .bar__identity { margin-left: 2px; padding-left: 3px; }
  .bar__tool.ui-btn, .bar__user.ui-btn, .bar__tools :deep(.notification-trigger) { width: 36px; height: 44px; padding: 0; }
  .site-nav { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 0; }
  .site-nav__link { min-width: 0; padding-inline: 0; font-size: 12px; }
  .site-nav__link.is-active::after { inset-inline: 6px; }
  .site-nav__short { display: inline; }
}
@media (max-width: 378px) { .site-brand__name { display: none; } }
@media (max-height: 430px) {
  .shell { --site-header-height: 0px; }
  .site-header { position: static; }
}
</style>
