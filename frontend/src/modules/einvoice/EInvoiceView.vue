<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import StatusBadge from '../../core/components/StatusBadge.vue'
import { session } from '../../core/session'
import { cancelInvoice, issueInvoice, lookupInvoice } from './api'
import { ACTION_LABEL, STATUS_LABEL, allowedActions, validateCancel } from './logic'
import type { InvoiceAction, InvoiceResult } from './types'

const uid = useId()
const name = ref('')
const result = ref<InvoiceResult | null>(null)
const reason = ref('')
const cancelDate = ref('')
const pdf = ref('')
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const actions = computed<InvoiceAction[]>(() => (result.value ? allowedActions(result.value.status) : []))

function mayDo(action: InvoiceAction): boolean {
  if (session.data === null) return false
  const needed = action === 'issue' ? 'submit' : action === 'cancel' ? 'cancel' : 'write'
  return can(session.data, 'mod_einvoice', needed)
}

async function guarded(fn: () => Promise<void>, fallback: string): Promise<void> {
  busy.value = true
  error.value = null
  try {
    await fn()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, fallback)
  } finally {
    busy.value = false
  }
}

function issue(): Promise<void> {
  return guarded(async () => {
    result.value = await issueInvoice(name.value.trim())
  }, 'Không phát hành được hóa đơn.')
}

function cancel(): Promise<void> {
  const problem = validateCancel(reason.value, cancelDate.value)
  if (problem !== null) {
    error.value = problem
    return Promise.resolve()
  }
  return guarded(async () => {
    result.value = await cancelInvoice(name.value.trim(), reason.value.trim(), cancelDate.value)
  }, 'Không hủy được hóa đơn.')
}

function lookup(): Promise<void> {
  return guarded(async () => {
    pdf.value = (await lookupInvoice(name.value.trim())).pdf_url
  }, 'Không tra cứu được hóa đơn.')
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="einv-title" data-testid="einvoice">
    <div class="page-head">
      <h1 id="einv-title">Hóa đơn điện tử</h1>
      <StatusBadge v-if="result" :status="result.status" :label="STATUS_LABEL[result.status]" />
    </div>
    <p v-if="error" class="state error" role="alert" data-testid="einvoice-error">{{ error }}</p>
    <form class="panel" novalidate @submit.prevent="lookup">
      <div class="field">
        <label :for="`${uid}-n`">Mã hóa đơn</label>
        <input :id="`${uid}-n`" v-model="name" name="invoice" autocomplete="off" />
      </div>
      <div class="form-actions">
        <button type="submit" class="btn" :disabled="busy || name.trim() === ''">Tra cứu</button>
        <button v-if="mayDo('issue')" type="button" class="btn primary" :disabled="busy || name.trim() === ''" data-testid="act-issue" @click="issue">
          {{ ACTION_LABEL.issue }}
        </button>
      </div>
      <p v-if="pdf" class="hint"><a :href="pdf" rel="noopener noreferrer" target="_blank">Mở bản PDF</a></p>
    </form>
    <section v-if="result" class="panel" aria-labelledby="einv-detail" data-testid="einvoice-detail">
      <h2 id="einv-detail">Chi tiết</h2>
      <dl class="fields">
        <div><dt>Ký hiệu</dt><dd>{{ result.series || '—' }}</dd></div>
        <div><dt>Số</dt><dd>{{ result.number || '—' }}</dd></div>
        <div v-if="result.error"><dt>Lỗi gần nhất</dt><dd>{{ result.error }}</dd></div>
      </dl>
      <p class="hint" data-testid="allowed-actions">Thao tác hợp lệ: {{ actions.map((a) => ACTION_LABEL[a]).join(', ') || 'không có' }}</p>
      <div v-if="actions.includes('cancel') && mayDo('cancel')" class="form-grid">
        <div class="field">
          <label :for="`${uid}-r`">Lý do hủy</label>
          <input :id="`${uid}-r`" v-model="reason" name="reason" autocomplete="off" />
        </div>
        <div class="field">
          <label :for="`${uid}-d`">Ngày hủy</label>
          <input :id="`${uid}-d`" v-model="cancelDate" name="cancel_date" type="date" />
        </div>
        <div class="form-actions">
          <button type="button" class="btn" :disabled="busy" data-testid="act-cancel" @click="cancel">{{ ACTION_LABEL.cancel }}</button>
        </div>
      </div>
    </section>
  </section>
</template>
