<script setup lang="ts">
import { ref, useId } from 'vue'
import { login } from '../api'
import { describeError } from '../apiError'

const uid = useId()
const usr = ref('')
const pwd = ref('')
const error = ref<string | null>(null)
const busy = ref(false)

async function submit(): Promise<void> {
  if (usr.value.trim() === '' || pwd.value === '') {
    error.value = 'Nhập tên đăng nhập và mật khẩu.'
    return
  }
  busy.value = true
  error.value = null
  try {
    await login(usr.value.trim(), pwd.value)
    pwd.value = ''
    // Tải lại để router và bootstrap chạy lại với phiên mới.
    window.location.reload()
  } catch (e) {
    error.value = describeError(e, 'Không đăng nhập được. Kiểm tra lại thông tin.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="blogin">
    <form class="blogin-box" novalidate @submit.prevent="submit">
      <div class="blogin-logo"><span>V</span></div>
      <h1>Đăng nhập Vita ERP</h1>
      <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
      <div class="bfield">
        <label :for="`${uid}-u`">Tên đăng nhập hoặc email</label>
        <input :id="`${uid}-u`" v-model="usr" name="usr" autocomplete="username" autofocus />
      </div>
      <div class="bfield">
        <label :for="`${uid}-p`">Mật khẩu</label>
        <input :id="`${uid}-p`" v-model="pwd" name="pwd" type="password" autocomplete="current-password" />
      </div>
      <button type="submit" class="btn-cta" :disabled="busy" data-testid="login-submit">Đăng nhập</button>
    </form>
  </div>
</template>

<style scoped>
.blogin { min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: var(--space-16); background: linear-gradient(-45deg, var(--color-brand-login-backdrop-from), var(--color-brand-login-backdrop-to)); }
.blogin-box { width: min(380px, 100%); background: var(--v-bg-page); border-radius: var(--radius-modal); padding: var(--space-30); display: flex; flex-direction: column; gap: var(--space-12); box-shadow: var(--shadow-modal); }
.blogin-box h1 { margin: 0; font-size: var(--font-size-20); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.blogin-logo span { display: inline-flex; width: 40px; height: 40px; border-radius: var(--radius-avatar); background: var(--color-brand-cta); color: var(--color-text-inverse); font-weight: var(--font-weight-bold); font-size: var(--font-size-20); align-items: center; justify-content: center; }
.btn-cta { width: 100%; height: 40px; }
</style>
