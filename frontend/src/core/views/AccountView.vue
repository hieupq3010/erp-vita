<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { describeError } from '../apiError'
import { disablePush, enablePush, fetchPushConfig, pushSupported, pushUnavailableReason, thisDeviceSubscribed, type PushConfig } from '../pushClient'
import { accountProfile, changePassword, logoutOtherDevices, updateProfile, type AccountProfile } from '../shellApi'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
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
const pushReason = computed(() => pushUnavailableReason(pushCfg.value, pushSupported(), pushSupported() ? Notification.permission : 'default'))

async function loadPush(): Promise<void> {
  try {
    pushCfg.value = await fetchPushConfig()
    pushOn.value = await thisDeviceSubscribed()
  } catch {
    pushCfg.value = null // API đẩy chưa có: nút bị vô hiệu kèm giải thích
  }
}

async function togglePush(): Promise<void> {
  if (pushCfg.value === null) return
  pushBusy.value = true
  try {
    if (pushOn.value) await disablePush()
    else await enablePush(pushCfg.value)
    pushOn.value = await thisDeviceSubscribed()
    toastOk(pushOn.value ? 'Đã bật thông báo đẩy trên máy này' : 'Đã tắt thông báo đẩy trên máy này')
  } catch (e) {
    toastError(describeError(e, 'Không đổi được cài đặt thông báo đẩy.'))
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
      <p class="hint">Nhận thông báo của Vita ngay cả khi không mở trang, chỉ trên máy này.</p>
      <p v-if="pushReason && !pushOn" class="hint" data-testid="push-reason">{{ pushReason }}</p>
      <div>
        <button type="button" class="bbtn" data-testid="push-toggle" :disabled="pushBusy || (pushReason !== null && !pushOn)" @click="togglePush">
          {{ pushOn ? 'Tắt thông báo đẩy trên máy này' : 'Bật thông báo đẩy trên máy này' }}
        </button>
      </div>

      <h3 class="blabel">Phiên đăng nhập</h3>
      <p class="hint">Đăng xuất mọi thiết bị khác, giữ lại thiết bị này.</p>
      <div><button type="button" class="bbtn" @click="confirmLogout = true">Đăng xuất thiết bị khác</button></div>
    </template>
    <p v-else class="hint" role="status">Đang tải…</p>
    <BaseConfirmModal :open="confirmLogout" title="Đăng xuất thiết bị khác" message="Mọi phiên đăng nhập khác của bạn sẽ bị đóng. Phiên hiện tại được giữ." confirm-label="Đăng xuất" @confirm="otherDevices" @cancel="confirmLogout = false" />
  </div>
</template>
