<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import StatusBadge from '../../core/components/StatusBadge.vue'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { shiftApproveVariance, shiftClose } from './api'
import { SHIFT_STATUS_LABEL, shiftVariance } from './logic'
import type { ShiftStatus } from './types'

const uid = useId()
const shift = ref('')
const expected = ref('')
const counted = ref('')
const reason = ref('')
const status = ref<ShiftStatus | null>(null)
const variance = ref<string | null>(null)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const preview = computed(() => (expected.value === '' || counted.value === '' ? null : shiftVariance(expected.value, counted.value)))
const canApprove = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'approve'))

async function close(): Promise<void> {
  busy.value = true
  error.value = null
  try {
    const r = await shiftClose(shift.value.trim(), counted.value)
    status.value = r.status
    variance.value = r.variance
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không chốt được ca.')
  } finally {
    busy.value = false
  }
}

async function approve(): Promise<void> {
  if (reason.value.trim() === '') {
    error.value = 'Bắt buộc nhập lý do duyệt chênh lệch.'
    return
  }
  busy.value = true
  error.value = null
  try {
    const r = await shiftApproveVariance(shift.value.trim(), reason.value.trim())
    status.value = r.status as ShiftStatus
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không duyệt được chênh lệch.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="shift-title" data-testid="shift">
    <div class="page-head">
      <h1 id="shift-title">Quỹ tiền kho theo ca</h1>
      <StatusBadge v-if="status" :status="status" :label="SHIFT_STATUS_LABEL[status] ?? status" />
    </div>
    <p v-if="error" class="state error" role="alert" data-testid="shift-error">{{ error }}</p>
    <form class="panel" novalidate @submit.prevent="close">
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-s`">Mã ca</label>
          <input :id="`${uid}-s`" v-model="shift" name="shift" autocomplete="off" />
        </div>
        <div class="field">
          <label :for="`${uid}-e`">Tiền dự kiến (VND)</label>
          <input :id="`${uid}-e`" v-model="expected" name="expected" inputmode="decimal" autocomplete="off" />
        </div>
        <div class="field">
          <label :for="`${uid}-c`">Tiền đếm thực tế (VND)</label>
          <input :id="`${uid}-c`" v-model="counted" name="counted" inputmode="decimal" autocomplete="off" />
        </div>
      </div>
      <p v-if="preview !== null" class="hint" data-testid="variance-preview">Chênh lệch dự tính: {{ formatVnd(preview) }}</p>
      <div class="form-actions">
        <button type="submit" class="btn primary" :disabled="busy || shift.trim() === '' || counted === ''">Chốt ca</button>
      </div>
    </form>
    <section v-if="status === 'PENDING_VARIANCE' && canApprove" class="panel" aria-labelledby="var-h" data-testid="variance-approve">
      <h2 id="var-h">Duyệt chênh lệch {{ formatVnd(variance) }}</h2>
      <div class="field">
        <label :for="`${uid}-r`">Lý do</label>
        <input :id="`${uid}-r`" v-model="reason" name="reason" autocomplete="off" />
      </div>
      <div class="form-actions"><button type="button" class="btn primary" :disabled="busy" @click="approve">Duyệt</button></div>
      <p class="hint">Thủ kho không được tự duyệt chênh lệch của chính mình (server kiểm tra).</p>
    </section>
  </section>
</template>
