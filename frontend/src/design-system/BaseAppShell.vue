<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppSwitcher from './AppSwitcher.vue'
import BaseAvatar from './BaseAvatar.vue'
import BaseBottomNav from './BaseBottomNav.vue'
import BaseIcon from './BaseIcon.vue'
import BaseSubSidebar from './BaseSubSidebar.vue'
import BaseToast from './BaseToast.vue'
import CommandPalette from './CommandPalette.vue'
import { pageAction, paletteRequest } from './shellState'
import type { ShellApp, ShellCreate, ShellMenuGroup, ShellMenuItem, ShellNotice, ShellSearchItem } from './shellTypes'

const props = defineProps<{
  apps: readonly ShellApp[]
  activeId: string
  menu: readonly ShellMenuGroup[]
  menuTitle: string
  user: string
  userSub?: string
  title: string
  crumb?: string
  notices: readonly ShellNotice[]
  creates: readonly ShellCreate[]
  searchItems: readonly ShellSearchItem[]
  settingsRoute?: string | undefined
  accountRoute?: string | undefined
  bottomNav?: readonly ShellMenuItem[] | undefined
  remoteSearch?: ((q: string) => Promise<ShellSearchItem[]>) | undefined
}>()
const emit = defineEmits<{ logout: []; noticeOpen: [id: string] }>()

const route = useRoute()
const router = useRouter()
const railOpen = ref(false)
const sideOpen = ref(false)
const switcher = ref(false)
const palette = ref(false)
const bell = ref(false)
const create = ref(false)
const account = ref(false)
const main = ref<HTMLElement | null>(null)
const tip = ref<{ text: string; y: number } | null>(null)

/** Mục trên rail: ứng dụng (trừ Quản trị, nằm ở đáy dưới tên Cài đặt) + vạch kẻ khi đổi nhóm phân hệ. */
const railItems = computed(() => {
  const out: Array<{ app: ShellApp; sep: boolean }> = []
  let prev = ''
  for (const a of props.apps) {
    if (a.id === 'admin') continue
    out.push({ app: a, sep: prev !== '' && a.category !== prev })
    prev = a.category
  }
  return out
})
const hasMenu = computed(() => props.menu.length > 0 && props.activeId !== 'home')

function closeAll(): void {
  railOpen.value = false
  sideOpen.value = false
  switcher.value = false
  palette.value = false
  bell.value = false
  create.value = false
  account.value = false
  tip.value = null
}
function onKey(e: KeyboardEvent): void {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    palette.value = !palette.value
  } else if (e.key === 'Escape') {
    closeAll()
  }
}
function onDocClick(e: MouseEvent): void {
  const t = e.target
  if (t instanceof Element && !t.closest('.bmenu-wrap')) {
    bell.value = false
    create.value = false
    account.value = false
  }
}
function showTip(e: Event, text: string): void {
  const el = e.currentTarget
  if (!(el instanceof HTMLElement)) return
  const r = el.getBoundingClientRect()
  tip.value = { text, y: r.top + r.height / 2 }
}
function hideTip(): void {
  tip.value = null
}
onMounted(() => {
  document.addEventListener('keydown', onKey)
  document.addEventListener('click', onDocClick)
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey)
  document.removeEventListener('click', onDocClick)
})
// Đổi trang: đóng lớp nổi, đưa focus vào <main> và cập nhật tiêu đề tab.
watch(
  () => route.fullPath,
  () => {
    closeAll()
    main.value?.focus({ preventScroll: true })
  },
)
watch(
  () => props.title,
  (t) => (document.title = `${t} · Vita ERP`),
  { immediate: true },
)
watch(paletteRequest, () => (palette.value = true))

function go(r: string): void {
  closeAll()
  void router.push(r)
}
function runCreate(c: ShellCreate): void {
  go(c.route)
}
</script>

<template>
  <div class="bshell" :class="{ 'rail-open': railOpen, 'side-open': sideOpen }" data-testid="shell">
    <a class="skip-link" href="#main">Bỏ qua điều hướng</a>

    <nav class="brail" aria-label="Điều hướng chính" data-testid="rail">
      <button type="button" class="brail-logo" aria-label="Về trang chủ Vita" @click="go('/vita/home')" @mouseenter="showTip($event, 'Vita ERP')" @mouseleave="hideTip">
        <svg class="brail-mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
          <rect width="32" height="32" rx="9" />
          <path d="M9 10.5 16 23l7-12.5" />
        </svg>
        <span class="brail-brand">Vita ERP</span>
      </button>
      <ul class="brail-list">
        <li v-for="it in railItems" :key="it.app.id" :class="{ 'brail-sep': it.sep }">
          <router-link
            :to="it.app.entry"
            class="brail-item nav-item"
            :class="{ active: it.app.id === activeId }"
            :aria-current="it.app.id === activeId ? 'page' : undefined"
            :data-nav="it.app.id"
            @mouseenter="showTip($event, it.app.label)"
            @focus="showTip($event, it.app.label)"
            @mouseleave="hideTip"
            @blur="hideTip"
          >
            <BaseIcon :name="it.app.icon" :size="20" /><span class="brail-label">{{ it.app.label }}</span>
          </router-link>
        </li>
      </ul>
      <div class="brail-foot">
        <button
          type="button"
          class="brail-item nav-item"
          aria-haspopup="dialog"
          :aria-expanded="switcher"
          data-testid="app-switcher-btn"
          @click="switcher = !switcher"
          @mouseenter="showTip($event, 'Tất cả ứng dụng')"
          @focus="showTip($event, 'Tất cả ứng dụng')"
          @mouseleave="hideTip"
          @blur="hideTip"
        >
          <BaseIcon name="apps" :size="20" /><span class="brail-label">Ứng dụng</span>
        </button>
        <router-link
          v-if="settingsRoute"
          :to="settingsRoute"
          class="brail-item nav-item"
          :class="{ active: activeId === 'admin' }"
          :aria-current="activeId === 'admin' ? 'page' : undefined"
          data-nav="admin"
          @mouseenter="showTip($event, 'Cài đặt')"
          @focus="showTip($event, 'Cài đặt')"
          @mouseleave="hideTip"
          @blur="hideTip"
        >
          <BaseIcon name="settings" :size="20" /><span class="brail-label">Cài đặt</span>
        </router-link>
        <div class="bmenu-wrap">
          <button
            type="button"
            class="brail-item brail-avatar"
            aria-haspopup="menu"
            :aria-expanded="account"
            data-testid="account-btn"
            @click.stop="account = !account"
            @mouseenter="showTip($event, user)"
            @focus="showTip($event, user)"
            @mouseleave="hideTip"
            @blur="hideTip"
          >
            <BaseAvatar :name="user" :size="30" /><span class="brail-label">Tài khoản</span>
          </button>
          <div v-if="account" class="bmenu brail-menu" role="menu">
            <div class="who">{{ user }}<small v-if="userSub">{{ userSub }}</small></div>
            <button v-if="accountRoute" type="button" role="menuitem" data-testid="account-link" @click="go(accountRoute)"><BaseIcon name="person" />Tài khoản của tôi</button>
            <button type="button" role="menuitem" data-testid="logout" @click="emit('logout')"><BaseIcon name="logout" />Đăng xuất</button>
          </div>
        </div>
      </div>
    </nav>
    <div v-if="tip" class="brail-tip" :style="{ top: `${tip.y}px` }" aria-hidden="true">{{ tip.text }}</div>

    <div class="bshell-body" :class="{ 'no-menu': !hasMenu }">
      <div class="bshell-main">
        <header class="btop">
          <button type="button" class="btop-btn btop-menu-btn" aria-label="Mở điều hướng" :aria-expanded="railOpen" data-testid="menu-btn" @click="railOpen = !railOpen"><BaseIcon name="menu" :size="20" /></button>
          <div class="btop-titles">
            <div v-if="crumb" class="btop-crumb">{{ crumb }}</div>
            <h2 class="btop-title" data-testid="topbar-title">{{ title }}</h2>
          </div>
          <div class="btop-actions">
            <button v-if="activeId !== 'home'" type="button" class="btop-search" aria-label="Tìm nhanh (Ctrl+K)" data-testid="palette-btn" @click="palette = true">
              <BaseIcon name="search" :size="16" /><span>Tìm nhanh…</span><kbd>Ctrl K</kbd>
            </button>
            <div class="bmenu-wrap">
              <button type="button" class="btop-btn" :aria-label="notices.length > 0 ? `Thông báo, ${notices.length} chưa xử lý` : 'Thông báo'" aria-haspopup="menu" :aria-expanded="bell" data-testid="bell" @click.stop="bell = !bell">
                <BaseIcon name="bell" :size="20" /><span v-if="notices.length > 0" class="btop-badge">{{ notices.length > 99 ? '99+' : notices.length }}</span>
              </button>
              <div v-if="bell" class="bmenu" role="menu" style="min-width: 300px">
                <p v-if="notices.length === 0" class="bmenu-empty">Không có việc nào đang chờ bạn.</p>
                <button v-for="n in notices.slice(0, 8)" :key="n.id" type="button" role="menuitem" @click="emit('noticeOpen', n.id); go(n.route)">{{ n.text }}</button>
              </div>
            </div>
            <button v-if="pageAction" type="button" class="btn-cta" data-testid="cta" @click="pageAction?.run()"><BaseIcon name="create" :size="16" /><span>{{ pageAction.label }}</span></button>
            <div v-else-if="creates.length > 0" class="bmenu-wrap">
              <button type="button" class="btn-cta" aria-haspopup="menu" :aria-expanded="create" data-testid="cta" @click.stop="create = !create"><BaseIcon name="create" :size="16" /><span>Tạo mới</span></button>
              <div v-if="create" class="bmenu" role="menu">
                <button v-for="c in creates" :key="c.route" type="button" role="menuitem" @click="runCreate(c)">{{ c.label }}</button>
              </div>
            </div>
            <button v-if="hasMenu" type="button" class="btop-btn btop-side-btn" aria-label="Mở menu phân hệ" :aria-expanded="sideOpen" @click="sideOpen = !sideOpen"><BaseIcon name="layoutList" :size="20" /></button>
          </div>
        </header>
        <main id="main" ref="main" class="bshell-content" tabindex="-1"><slot /></main>
      </div>
      <BaseSubSidebar v-if="hasMenu" :title="menuTitle" :subtitle="user" :groups="menu" @navigate="sideOpen = false" />
    </div>

    <div v-if="railOpen || sideOpen" class="bpop-scrim" style="z-index: 29" @click="closeAll" />
    <AppSwitcher v-if="switcher" :apps="apps" :active-id="activeId" @close="switcher = false" @pick="switcher = false" />
    <CommandPalette v-if="palette" :items="searchItems" :remote="remoteSearch" @close="palette = false" @go="go" />
    <BaseBottomNav :items="bottomNav ?? []" />
    <BaseToast />
  </div>
</template>
