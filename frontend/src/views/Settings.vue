<template>
  <div class="settings-page work-panel">
    <div class="settings-rail">
      <div class="settings-sidebar">
        <header class="settings-heading">
          <h1>系统设置</h1>
          <div class="settings-picker">
            <UiSelect :value="activeSection.key" :options="sectionOptions" aria-label="切换设置分类" size="small" @update:value="selectSection" />
          </div>
        </header>
        <nav class="settings-nav" aria-label="设置分类">
          <div v-for="group in groups" :key="group.label" class="settings-group">
            <p class="settings-group__label">{{ group.label }}</p>
            <RouterLink
              v-for="entry in group.entries"
              :key="entry.key"
              :to="sectionLocation(entry.key)"
              class="settings-link"
              :aria-current="activeSection.key === entry.key ? 'page' : undefined"
            >
              <component :is="entry.icon" :size="16" :stroke-width="1.8" aria-hidden="true" />
              {{ entry.label }}
            </RouterLink>
          </div>
        </nav>
      </div>
    </div>

    <div class="settings-content">
      <!-- Keep the sign settings draft, but unmount logs and other managers when left. -->
      <KeepAlive include="GeneralSettingsTab">
        <component :is="activeSection.component" :key="activeSection.key" />
      </KeepAlive>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Bell, CalendarCheck, DatabaseBackup, FileText, FolderOpen, PackageCheck, ScrollText, Terminal } from 'lucide-vue-next'
import { UiSelect } from '../ui'
import GeneralSettingsTab from '../components/settings/GeneralSettingsTab.vue'
import NotifyChannelsTab from '../components/settings/NotifyChannelsTab.vue'
import NotifyTemplatesTab from '../components/settings/NotifyTemplatesTab.vue'
import BackupTab from '../components/settings/BackupTab.vue'
import GroupsTab from '../components/settings/GroupsTab.vue'
import AuditLogsTab from '../components/settings/AuditLogsTab.vue'
import SystemLogsTab from '../components/settings/SystemLogsTab.vue'
import AboutTab from '../components/settings/AboutTab.vue'

const route = useRoute()
const router = useRouter()

const groups = [
  { label: '日常', entries: [
    { key: 'general', label: '签到设置', icon: CalendarCheck, component: GeneralSettingsTab },
    { key: 'notify', label: '推送渠道', icon: Bell, component: NotifyChannelsTab },
    { key: 'notify-templates', label: '通知模板', icon: FileText, component: NotifyTemplatesTab },
  ] },
  { label: '数据', entries: [
    { key: 'groups', label: '账号分组', icon: FolderOpen, component: GroupsTab },
    { key: 'backup', label: '数据备份', icon: DatabaseBackup, component: BackupTab },
  ] },
  { label: '维护', entries: [
    { key: 'audit', label: '审计日志', icon: ScrollText, component: AuditLogsTab },
    { key: 'system', label: '系统日志', icon: Terminal, component: SystemLogsTab },
    { key: 'about', label: '版本与更新', icon: PackageCheck, component: AboutTab },
  ] },
] as const

const sections = groups.flatMap(group => [...group.entries])
type SectionKey = typeof sections[number]['key']
const sectionOptions = sections.map(({ key, label }) => ({ value: key, label }))

const activeSection = computed(() => {
  // Keep the old grouped URLs working when opened directly or bookmarked.
  const tab = route.query.tab === 'data' ? 'groups' : route.query.tab === 'logs' ? 'audit' : route.query.tab
  return sections.find(section => section.key === tab) ?? groups[0].entries[0]
})

const sectionLocation = (key: SectionKey) => ({ path: '/settings', query: key === 'general' ? {} : { tab: key } })
function selectSection(key: unknown) {
  const section = sections.find(section => section.key === key)
  if (section && section.key !== activeSection.value.key) void router.push(sectionLocation(section.key))
}
</script>

<style scoped>
.settings-page {
  display: grid;
  grid-template-columns: 196px minmax(0, 1fr);
  min-width: 0;
  max-width: 1280px;
  margin-inline: auto;
  border-radius: 12px;
}
.settings-rail {
  min-width: 0;
  border-right: 1px solid var(--line);
  border-start-start-radius: inherit;
  border-end-start-radius: inherit;
  background: var(--surface-inset);
}
.settings-sidebar { position: sticky; top: calc(var(--site-header-height, 65px) + 12px); padding: 16px 11px 16px; }
.settings-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 4px 10px 15px; }
.settings-heading h1 { margin: 0; color: var(--ink-max); font-size: 19px; font-weight: 680; letter-spacing: -.025em; white-space: nowrap; }
.settings-nav { display: grid; gap: 11px; }
.settings-group { display: grid; gap: 2px; }
.settings-group + .settings-group { padding-top: 8px; border-top: 1px solid var(--line-faint); }
.settings-group__label { margin: 0 0 2px; padding-inline: 10px; color: var(--ink-muted); font-size: var(--fn-xs); font-weight: 570; }
.settings-link { position: relative; display: flex; align-items: center; min-width: 0; min-height: 35px; gap: 9px; padding: 5px 10px; border-radius: 6px; color: var(--ink); font-size: var(--fn-sm); white-space: nowrap; }
.settings-link svg { flex: none; color: var(--ink-muted); }
.settings-link:hover { background: var(--surface-hover); color: var(--ink-max); }
.settings-link[aria-current='page'] { background: var(--surface-active); color: var(--signal-deep); font-weight: 650; }
.settings-link[aria-current='page']::before { position: absolute; inset: 7px auto 7px 0; width: 2px; border-radius: 1px; background: var(--signal); content: ''; }
.settings-link[aria-current='page'] svg { color: currentColor; }
.settings-picker { display: none; }
.settings-content { min-width: 0; padding: 17px clamp(16px, 2.3vw, 28px) 22px; }
.settings-content :deep(.settings-pane) { gap: 14px; }
.settings-content :deep(.pane-head) { flex-direction: row; flex-wrap: wrap; align-items: center; gap: 8px 16px; min-height: 43px; padding-bottom: 12px; }
.settings-content :deep(.pane-title) { margin: 0; font-size: 18px; letter-spacing: -.015em; }
.settings-content :deep(.pane-actions) { min-width: 0; width: auto; max-width: 100%; }
@media (max-width: 960px) {
  .settings-page { grid-template-columns: 162px minmax(0, 1fr); }
}
@media (max-width: 800px) {
  .settings-page { grid-template-columns: minmax(0, 1fr); }
  .settings-rail { border-right: 0; border-bottom: 1px solid var(--line); border-radius: 11px 11px 0 0; }
  .settings-sidebar { position: static; padding: 0; }
  .settings-heading { padding: 10px 13px; }
  .settings-heading h1 { font-size: 17px; }
  .settings-nav { display: none; }
  .settings-picker { display: block; width: min(48%, 210px); }
  .settings-content { padding: 12px 13px 16px; }
}
</style>
