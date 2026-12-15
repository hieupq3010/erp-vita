<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { can } from './core/access'
import { APPS, appForPath, visibleApps, visibleMenu } from './core/apps'
import { logout } from './core/api'
import { menuConfig, reloadMenuConfig } from './core/menuConfig'
import { loadPins, pinsStore } from './core/pinsStore'
import { notices, openNotice, refreshNotices } from './core/notifications'
import { globalSearch } from './core/shellApi'
import { session } from './core/session'
import BaseAppShell from './design-system/BaseAppShell.vue'
import type { ShellCreate, ShellMenuItem, ShellSearchItem } from './design-system/shellTypes'
import LoginView from './core/views/LoginView.vue'

// Lối tạo nhanh: chỉ hiện khi có quyền create ở module tương ứng (server vẫn kiểm lại).
const CREATE_LINKS: ReadonlyArray<ShellCreate & { module: string; app: string }> = [
  { app: 'hrm', module: 'mod_hrm', label: 'Đơn nghỉ phép', route: '/vita/hrm/leave?new=1' },
  { app: 'hrm', module: 'mod_approvals', label: 'Xin đi công tác', route: '/vita/hrm/requests?new=1' },
  { app: 'sales', module: 'mod_sales', label: 'Báo giá / đơn bán', route: '/vita/sales/new' },
  { app: 'purchase', module: 'mod_purchase', label: 'Yêu cầu mua hàng', route: '/vita/purchase/new' },
  { app: 'contracts', module: 'mod_contracts', label: 'Hợp đồng', route: '/vita/contracts/new' },
  { app: 'accounting', module: 'mod_accounting', label: 'Hoá đơn nháp', route: '/vita/accounting/new' },
  { app: 'tender', module: 'mod_tender_moq', label: 'Đơn gọi hàng', route: '/vita/tender/call-offs/new' },
]

const route = useRoute()
const apps = computed(() => visibleApps(session.data))
const active = computed(() => appForPath(route.path) ?? APPS[0])
const menu = computed(() => (session.data && active.value ? visibleMenu(active.value, session.data, menuConfig.items) : []))
const title = computed(() => String(route.meta['title'] ?? active.value?.label ?? 'Vita ERP'))
const crumb = computed(() => (active.value && active.value.id !== 'home' ? active.value.label : undefined))
const creates = computed(() => {
  const b = session.data
  if (b === null) return []
  return CREATE_LINKS.filter((c) => c.app === active.value?.id && can(b, c.module, 'create'))
})
const searchItems = computed<ShellSearchItem[]>(() => {
  const b = session.data
  if (b === null) return []
  return APPS.flatMap((a) => visibleMenu(a, b, menuConfig.items).flatMap((g) => g.items.map((i) => ({ label: i.label, route: i.route, group: a.label }))))
})
const bottomNav = computed<ShellMenuItem[]>(() => {
  // Ưu tiên ứng dụng người dùng tự ghim ở Trang chủ (tối đa 4 ô trên thanh dưới).
  const mine = pinsStore.ids
    .map((id) => apps.value.find((a) => a.id === id))
    .filter((a): a is NonNullable<typeof a> => a !== undefined)
    .slice(0, 4)
    .map((a) => ({ label: a.label, route: a.entry, icon: a.icon }))
  if (mine.length > 0) return mine
  const pins = menuConfig.mobilePins
    .map((r) => APPS.flatMap((a) => (session.data ? visibleMenu(a, session.data, menuConfig.items) : []).flatMap((g) => g.items)).find((i) => i.route === r))
    .filter((i): i is NonNullable<typeof i> => i !== undefined)
    .map((i) => ({ label: i.label, route: i.route, icon: i.icon }))
  if (pins.length > 0) return pins
  return apps.value.slice(0, 4).map((a) => ({ label: a.label, route: a.entry, icon: a.icon }))
})
async function remoteSearch(q: string): Promise<ShellSearchItem[]> {
  const r = await globalSearch(q)
  return r.hits.map((h) => ({ label: h.subtitle ? `${h.title} · ${h.subtitle}` : h.title, route: h.route, group: h.label }))
}
const settings = computed(() => (apps.value.some((a) => a.id === 'admin') ? '/vita/admin/modules' : undefined))

async function doLogout(): Promise<void> {
  await logout()
  window.location.assign('/vita/home')
}

let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  if (!session.needsLogin) void reloadMenuConfig()
  if (!session.needsLogin) void loadPins()
  void refreshNotices()
  timer = setInterval(() => void refreshNotices(), 60000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <LoginView v-if="session.needsLogin" />
  <div v-else-if="!session.ready" class="bboot" aria-busy="true">Đang tải…</div>
  <p v-else-if="session.error" class="bnote error" role="alert" style="margin: var(--space-24)">Không tải được cấu hình: {{ session.error }}</p>
  <BaseAppShell
    v-else
    :apps="apps"
    :active-id="active?.id ?? 'home'"
    :menu="menu"
    :menu-title="active?.label ?? 'Vita'"
    :user="session.data?.user ?? ''"
    :user-sub="session.data?.position?.join(', ') ?? ''"
    :title="title"
    :crumb="crumb ?? ''"
    
    :notices="notices.items"
    :creates="creates"
    :search-items="searchItems"
    :settings-route="settings"
    account-route="/vita/account"
    :bottom-nav="bottomNav"
    :remote-search="remoteSearch"
    @logout="doLogout"
    @notice-open="openNotice"
  >
    <router-view />
  </BaseAppShell>
</template>

<style>
.bboot { display: flex; align-items: center; justify-content: center; min-height: 100vh; color: var(--color-text-muted); }
</style>
