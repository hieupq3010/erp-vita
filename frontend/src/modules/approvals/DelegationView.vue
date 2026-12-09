<script setup lang="ts">
import { computed, nextTick, reactive, ref, useId } from 'vue'
import { validateDelegation } from '../../core/actions'
import { callMethod, listDocs } from '../../core/api'
import { ApiError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { methodPath } from '../../core/docConfig'
import { session } from '../../core/session'

const uid = useId()
const form = reactive({ delegate: '', validFrom: '', validTo: '', reason: '' })
const errors = ref<Record<string, string>>({})
const done = ref<string | null>(null)
const serverError = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const users = ref<string[]>([])
const requester = computed(() => session.data?.user ?? '')

void listDocs<{ name: string }>('User')
  .then((r) => (users.value = r.map((u) => u.name)))
  .catch(() => (users.value = []))

function described(key: string, suffix: string): Record<string, string> {
  return errors.value[key] ? { 'aria-describedby': `${uid}-${suffix}-e` } : {}
}

async function submit(): Promise<void> {
  done.value = null
  serverError.value = null
  errors.value = validateDelegation({ requester: requester.value, delegate: form.delegate, validFrom: form.validFrom, validTo: form.validTo })
  if (Object.keys(errors.value).length > 0) {
    await nextTick()
    document.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    return
  }
  busy.value = true
  try {
    const r = await callMethod<{ name: string }>(methodPath('mod_approvals', 'endpoints.create_delegation'), {
      delegate: form.delegate.trim(),
      valid_from: form.validFrom,
      valid_to: form.validTo,
      reason: form.reason,
    })
    done.value = r.name
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = e instanceof ApiError ? `${e.code}: ${e.message}` : 'Không tạo được ủy quyền.'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="deleg-title" data-testid="delegation">
    <router-link to="/vita/approvals" class="crumb">&larr; Phê duyệt</router-link>
    <div class="page-head"><h1 id="deleg-title">Ủy quyền duyệt có thời hạn</h1></div>
    <form class="panel" novalidate @submit.prevent="submit">
      <p class="notice" role="note">Ủy quyền chỉ có hiệu lực trong khoảng thời gian đã chọn và được ghi vào nhật ký. Người được ủy quyền phải khác bạn. Ủy quyền không cho phép bỏ qua cấp CEO (T5).</p>
      <p v-if="done" class="toast" role="status" data-testid="delegation-done">Đã tạo ủy quyền {{ done }}</p>
      <p v-if="serverError" class="state error" role="alert" data-testid="server-error">{{ serverError }}</p>
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-d`">Người được ủy quyền *</label>
          <input :id="`${uid}-d`" v-model="form.delegate" list="deleg-users" name="delegate" autocomplete="off" spellcheck="false" required :aria-invalid="errors['delegate'] !== undefined" v-bind="described('delegate', 'd')" data-field="delegate" />
          <datalist id="deleg-users"><option v-for="u in users" :key="u" :value="u" /></datalist>
          <p v-if="errors['delegate']" :id="`${uid}-d-e`" class="field-error" role="alert">{{ errors['delegate'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-r`">Lý do</label>
          <input :id="`${uid}-r`" v-model="form.reason" name="reason" autocomplete="off" data-field="reason" />
        </div>
        <div class="field">
          <label :for="`${uid}-f`">Có hiệu lực từ *</label>
          <input :id="`${uid}-f`" v-model="form.validFrom" name="valid_from" autocomplete="off" type="datetime-local" required :aria-invalid="errors['validFrom'] !== undefined" v-bind="described('validFrom', 'f')" data-field="validFrom" />
          <p v-if="errors['validFrom']" :id="`${uid}-f-e`" class="field-error" role="alert">{{ errors['validFrom'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-t`">Đến *</label>
          <input :id="`${uid}-t`" v-model="form.validTo" name="valid_to" autocomplete="off" type="datetime-local" required :aria-invalid="errors['validTo'] !== undefined" v-bind="described('validTo', 't')" data-field="validTo" />
          <p v-if="errors['validTo']" :id="`${uid}-t-e`" class="field-error" role="alert">{{ errors['validTo'] }}</p>
        </div>
      </div>
      <div class="form-actions">
        <button type="submit" class="btn primary" :disabled="busy" data-testid="delegation-save">Tạo ủy quyền</button>
        <router-link to="/vita/approvals" class="btn">Quay lại</router-link>
      </div>
    </form>
  </section>
</template>
