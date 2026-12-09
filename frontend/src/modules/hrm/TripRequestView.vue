<script setup lang="ts">
import { nextTick, reactive, ref, useId } from 'vue'
import { callMethod } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { methodPath } from '../../core/docConfig'
import { tripErrors } from './trip'

const uid = useId()
const form = reactive({ from: '', to: '' })
const errors = ref<Record<string, string>>({})
const done = ref<string | null>(null)
const serverError = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

async function submit(): Promise<void> {
  done.value = null
  serverError.value = null
  errors.value = tripErrors(form.from, form.to)
  if (Object.keys(errors.value).length > 0) {
    await nextTick()
    document.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    return
  }
  busy.value = true
  try {
    const r = await callMethod<{ name: string }>(methodPath('mod_approvals', 'endpoints.submit_business_trip'), { trip_from: form.from, trip_to: form.to })
    done.value = r.name
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Không gửi được yêu cầu công tác.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="trip-title" data-testid="trip">
    <router-link to="/vita/hrm" class="crumb">&larr; Ngày làm việc</router-link>
    <div class="page-head"><h1 id="trip-title">Xin đi công tác</h1></div>
    <form class="panel" novalidate @submit.prevent="submit">
      <p class="notice" role="note">Yêu cầu được gửi qua chuỗi phê duyệt mặc định. Một chuyến công tác tối đa 62 ngày.</p>
      <p v-if="done" class="toast" role="status" data-testid="trip-done">
        Đã gửi yêu cầu công tác {{ done }}. <router-link :to="`/vita/approvals/${encodeURIComponent(done)}`">Xem phiếu duyệt</router-link>
      </p>
      <p v-if="serverError" class="state error" role="alert" data-testid="server-error">{{ serverError }}</p>
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-f`">Từ ngày *</label>
          <input :id="`${uid}-f`" v-model="form.from" type="date" name="trip_from" required :aria-invalid="errors['from'] !== undefined" data-field="trip_from" />
          <p v-if="errors['from']" class="field-error" role="alert">{{ errors['from'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-t`">Đến ngày *</label>
          <input :id="`${uid}-t`" v-model="form.to" type="date" name="trip_to" required :aria-invalid="errors['to'] !== undefined" data-field="trip_to" />
          <p v-if="errors['to']" class="field-error" role="alert">{{ errors['to'] }}</p>
        </div>
      </div>
      <div class="form-actions">
        <button type="submit" class="btn primary" :disabled="busy" data-testid="trip-save">Gửi yêu cầu công tác</button>
        <router-link to="/vita/hrm" class="btn">Quay lại</router-link>
      </div>
    </form>
  </section>
</template>
