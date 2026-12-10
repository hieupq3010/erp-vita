<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ApiError, describeError } from '../apiError'
import { derivePushState, disablePush, enablePush, fetchPushConfig, pushErrorMessage, pushPermission, pushSupported, sendTestPush, thisDeviceSubscribed, type PushConfig } from '../pushClient'
import { accountProfile, changePassword, logoutOtherDevices, removeAvatar, updateProfile, uploadAvatar, type AccountProfile } from '../shellApi'
import BaseAvatar from '../../design-system/BaseAvatar.vue'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'

const profile = ref<AccountProfile | null>(null)
const form = ref({ mobile_no: '', bio: '' })
const pw = ref({ old: '', next: '', again: '' })
const pwError = ref<string | null>(null)
const busy = ref(false)
const confirmLogout = ref(false)
const pushCfg = ref<PushConfig | null>(null)
const pushOn = ref(false)
const pushBusy = ref(false)
const pushPerm = ref<string>(pushPermission())
const pushError = ref<string | null>(null)
const pushState = computed(() => derivePushState(pushCfg.value, pushSupported(), pushPerm.value, pushOn.value))

async function loadPush(): Promise<void> {
  try {
    pushCfg.value = await fetchPushConfig()
    pushOn.value = await thisDeviceSubscribed()
  } catch {
    pushCfg.value = null // API đẩy chưa có: nút bị vô hiệu kèm giải thích
  }
  pushPerm.value = pushPermission()
}

async function togglePush(): Promise<void> {
  if (pushCfg.value === null) return
  pushBusy.value = true
  pushError.value = null
  try {
    if (pushOn.value) await disablePush()
    else await enablePush(pushCfg.value)
    pushOn.value = await thisDeviceSubscribed()
    toastOk(pushOn.value ? 'Đã bật thông báo đẩy trên máy này' : 'Đã tắt thông báo đẩy trên máy này')
  } catch (e) {
    pushError.value = e instanceof ApiError ? describeError(e, 'Không đổi được cài đặt thông báo đẩy.') : pushErrorMessage(e, 'Không đổi được cài đặt thông báo đẩy.')
    toastError(pushError.value)
  } finally {
    pushPerm.value = pushPermission()
    try {
      pushCfg.value = await fetchPushConfig()
    } catch {
      /* giữ cấu hình cũ */
    }
    pushBusy.value = false
  }
}

async function testPush(): Promise<void> {
  pushBusy.value = true
  pushError.value = null
  try {
    await sendTestPush()
    toastOk('Đã gửi thông báo thử, vài giây nữa sẽ hiện trên máy bạn')
  } catch (e) {
    pushError.value = describeError(e, 'Không gửi được thông báo thử.')
  } finally {
    pushBusy.value = false
  }
}

async function load(): Promise<void> {
  try {
    profile.value = await accountProfile()
    form.value = { mobile_no: profile.value.mobile_no, bio: profile.value.bio }
  } catch (e) {
    toastError(describeError(e, 'Không tải được hồ sơ.'))
  }
}

async function saveProfile(): Promise<void> {
  busy.value = true
  try {
    profile.value = await updateProfile(form.value)
    toastOk('Đã lưu hồ sơ')
  } catch (e) {
    toastError(describeError(e, 'Không lưu được hồ sơ.'))
  } finally {
    busy.value = false
  }
}

const AVATAR_MAX = 256 * 1024
async function pickAvatar(ev: Event): Promise<void> {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file === undefined) return
  if (file.size > AVATAR_MAX) {
    toastError('Ảnh quá lớn, tối đa 256 KB.')
    return
  }
  busy.value = true
  try {
    const buf = new Uint8Array(await file.arrayBuffer())
    let bin = ''
    for (const b of buf) bin += String.fromCharCode(b)
    profile.value = await uploadAvatar(btoa(bin))
    toastOk('Đã đổi ảnh đại diện')
  } catch (e) {
    toastError(describeError(e, 'Không đổi được ảnh đại diện.'))
  } finally {
    busy.value = false
  }
}
async function dropAvatar(): Promise<void> {
  busy.value = true
  try {
    profile.value = await removeAvatar()
    toastOk('Đã xoá ảnh đại diện')
  } catch (e) {
    toastError(describeError(e, 'Không xoá được ảnh.'))
  } finally {
    busy.value = false
  }
}

async function savePassword(): Promise<void> {
  pwError.value = null
  if (pw.value.next !== pw.value.again) {
    pwError.value = 'Nhập lại mật khẩu mới chưa khớp.'
    return
  }
  busy.value = true
  try {
    await changePassword(pw.value.old, pw.value.next)
    pw.value = { old: '', next: '', again: '' }
    toastOk('Đã đổi mật khẩu')
  } catch (e) {
    pwError.value = describeError(e, 'Không đổi được mật khẩu.')
  } finally {
    busy.value = false
  }
}

async function otherDevices(): Promise<void> {
  confirmLogout.value = false
  try {
    await logoutOtherDevices()
    toastOk('Đã đăng xuất các thiết bị khác')
  } catch (e) {
    toastError(describeError(e, 'Không đăng xuất được thiết bị khác.'))
  }
}

onMounted(() => {
  void load()
  void loadPush()
})
</script>

<template>
  <div class="bpage" data-testid="account">
    <BasePageHeader title="Tài khoản của tôi" subtitle="Hồ sơ cá nhân, mật khẩu và phiên đăng nhập." />
    <template v-if="profile">
      <dl class="bstats">
        <div class="bstat"><dt>Họ tên</dt><dd style="font-size: var(--font-size-16)">{{ profile.full_name }}</dd></div>
        <div class="bstat"><dt>Email</dt><dd style="font-size: var(--font-size-14)">{{ profile.email }}</dd></div>
        <div class="bstat"><dt>Vị trí</dt><dd style="font-size: var(--font-size-16)">{{ profile.designation || '—' }}</dd></div>
        <div class="bstat"><dt>Phòng ban</dt><dd style="font-size: var(--font-size-16)">{{ profile.department || '—' }}</dd></div>
      </dl>
      <div class="av-row" data-testid="avatar-block">
        <BaseAvatar :name="profile.full_name" :size="64" :src="profile.avatar || undefined" />
        <div>
          <label class="bbtn" for="ac-avatar">Đổi ảnh đại diện</label>
          <input id="ac-avatar" class="visually-hidden" type="file" accept="image/png,image/jpeg,image/webp" data-testid="avatar-input" @change="pickAvatar" />
          <button v-if="profile.avatar" type="button" class="bbtn" data-testid="avatar-remove" :disabled="busy" @click="dropAvatar">Xoá ảnh</button>
          <p class="hint">PNG, JPEG hoặc WebP, tối đa 256 KB.</p>
        </div>
      </div>
      <h3 class="blabel">Hồ sơ</h3>
      <form class="bform" novalidate @submit.prevent="saveProfile">
        <div class="bfield"><label for="ac-ph">Điện thoại</label><input id="ac-ph" v-model="form.mobile_no" inputmode="tel" autocomplete="tel" /></div>
        <div class="bfield full"><label for="ac-bio">Giới thiệu</label><textarea id="ac-bio" v-model="form.bio" rows="3" maxlength="300" /></div>
        <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy">Lưu hồ sơ</button></div></div>
      </form>

      <h3 class="blabel">Đổi mật khẩu</h3>
      <form class="bform" novalidate @submit.prevent="savePassword">
        <div class="bfield full"><label for="ac-old">Mật khẩu hiện tại</label><input id="ac-old" v-model="pw.old" type="password" autocomplete="current-password" /></div>
        <div class="bfield"><label for="ac-new">Mật khẩu mới</label><input id="ac-new" v-model="pw.next" type="password" autocomplete="new-password" /></div>
        <div class="bfield"><label for="ac-again">Nhập lại mật khẩu mới</label><input id="ac-again" v-model="pw.again" type="password" autocomplete="new-password" /></div>
        <p class="hint" style="grid-column: 1 / -1">Tối thiểu 10 ký tự, gồm cả chữ và số, khác mật khẩu cũ.</p>
        <p v-if="pwError" class="bnote error" role="alert" style="grid-column: 1 / -1">{{ pwError }}</p>
        <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy || pw.old === '' || pw.next === ''">Đổi mật khẩu</button></div></div>
      </form>

      <h3 class="blabel">Thông báo đẩy</h3>
      <div class="push-panel" data-testid="push-panel" :data-state="pushState.kind">
        <span class="push-icon" :class="`is-${pushState.kind}`"><BaseIcon :name="pushState.kind === 'on' ? 'bell' : 'bellOff'" :size="20" /></span>
        <div class="push-main" aria-live="polite">
          <p class="push-title">Thông báo đẩy trên máy này <BaseStatusPill :label="pushState.label" :tone="pushState.tone" data-testid="push-status" /></p>
          <p v-if="pushState.message" class="hint" data-testid="push-reason">{{ pushState.message }}</p>
          <p v-if="pushCfg && pushCfg.subscribed > 0" class="hint" data-testid="push-devices">Tài khoản đang nhận thông báo trên {{ pushCfg.subscribed }}{{ pushCfg.max_devices ? ` / ${pushCfg.max_devices}` : '' }} máy.</p>
        </div>
        <button v-if="pushOn" type="button" class="bbtn" data-testid="push-test" :disabled="pushBusy" @click="testPush">Gửi thông báo thử</button>
        <button type="button" class="bbtn" :class="{ primary: pushState.kind === 'off' }" data-testid="push-toggle" :disabled="pushBusy || !pushState.canToggle" @click="togglePush">
          {{ pushOn ? 'Tắt trên máy này' : 'Bật thông báo đẩy' }}
        </button>
      </div>
      <p v-if="pushError" class="bnote error" role="alert" data-testid="push-error">{{ pushError }}</p>

      <h3 class="blabel">Phiên đăng nhập</h3>
      <p class="hint">Đăng xuất mọi thiết bị khác, giữ lại thiết bị này.</p>
      <div><button type="button" class="bbtn" @click="confirmLogout = true">Đăng xuất thiết bị khác</button></div>
    </template>
    <p v-else class="hint" role="status">Đang tải…</p>
    <BaseConfirmModal :open="confirmLogout" title="Đăng xuất thiết bị khác" message="Mọi phiên đăng nhập khác của bạn sẽ bị đóng. Phiên hiện tại được giữ." confirm-label="Đăng xuất" @confirm="otherDevices" @cancel="confirmLogout = false" />
  </div>
</template>

<style scoped>
.push-panel { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-12); padding: var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); margin-bottom: var(--space-12); }
.push-icon { display: inline-flex; align-items: center; justify-content: center; width: 36px; height: 36px; flex: none; border-radius: 50%; background: var(--color-surface-muted); color: var(--color-text-tertiary); }
.push-icon.is-on { background: var(--color-semantic-success-bg); color: var(--color-semantic-success-heading); }
.push-icon.is-denied { background: var(--color-semantic-warning-bg); color: var(--color-text-body); }
.push-main { flex: 1 1 260px; min-width: 0; display: grid; gap: var(--space-4); }
.push-title { margin: 0; display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-8); color: var(--color-text-strong); font-size: var(--font-size-14); font-weight: var(--font-weight-medium); }
@media (max-width: 480px) {
  .push-panel > .bbtn { flex: 1 1 100%; }
}
.av-row { display: flex; align-items: center; gap: var(--space-16); margin-bottom: var(--space-16); }
</style>
