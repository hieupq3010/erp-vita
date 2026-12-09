<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import StatusBadge from '../../core/components/StatusBadge.vue'
import { session } from '../../core/session'
import { acknowledgePolicy, fetchMyPending, fetchPolicies, fetchPolicyVersion, fetchUnread } from './api'
import { needsAck, POLICY_STATUS_LABEL } from './logic'
import type { PendingPolicy, PolicyRow, PolicyVersion, UnreadReport } from './types'

const policies = ref<PolicyRow[]>([])
const pending = ref<PendingPolicy[]>([])
const current = ref<PolicyVersion | null>(null)
const report = ref<UnreadReport | null>(null)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const canReport = (): boolean => session.data !== null && can(session.data, 'mod_hrm_comp', 'export')

async function guard(fn: () => Promise<void>, fallback: string): Promise<void> {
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

onMounted(() =>
  void guard(async () => {
    policies.value = await fetchPolicies()
    pending.value = await fetchMyPending().catch(() => [])
  }, 'Không tải được danh sách chính sách.'),
)

const open = (p: PolicyRow): Promise<void> =>
  guard(async () => {
    report.value = null
    if (p.current_version === null) {
      current.value = null
      return
    }
    current.value = await fetchPolicyVersion(p.policy_code, p.current_version)
    if (canReport()) report.value = await fetchUnread(p.policy_code, p.current_version)
  }, 'Không mở được chính sách.')

const ack = (v: PolicyVersion): Promise<void> =>
  guard(async () => {
    await acknowledgePolicy(v.policy_code, v.version)
    pending.value = await fetchMyPending()
  }, 'Không xác nhận được.')
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="pol-title" data-testid="policy">
    <div class="page-head"><h1 id="pol-title">Chính sách nội bộ</h1></div>
    <p v-if="error" class="state error" role="alert" data-testid="pol-error">{{ error }}</p>
    <p v-if="pending.length > 0" class="state" role="status" data-testid="pol-pending">Bạn còn {{ pending.length }} chính sách chưa xác nhận đã đọc.</p>

    <section class="panel" aria-labelledby="pol-list">
      <h2 id="pol-list">Danh sách</h2>
      <p v-if="policies.length === 0" class="hint">Chưa có chính sách.</p>
      <ul v-else>
        <li v-for="p in policies" :key="p.policy_code">
          <button type="button" class="btn" :disabled="busy" @click="open(p)">{{ p.title || p.policy_code }}</button>
          <span v-if="p.current_version !== null"> v{{ p.current_version }}</span>
        </li>
      </ul>
    </section>

    <section v-if="current" class="panel" aria-labelledby="pol-doc" data-testid="pol-doc">
      <div class="page-head">
        <h2 id="pol-doc">{{ current.title }} (v{{ current.version }})</h2>
        <StatusBadge :status="current.status" :label="POLICY_STATUS_LABEL[current.status]" />
      </div>
      <p v-if="!current.intact" class="state error" role="alert">Nội dung không khớp mã băm: báo IT kiểm tra.</p>
      <p class="hint">Áp dụng cho: {{ current.required_positions.join(', ') }}</p>
      <pre class="policy-body">{{ current.body }}</pre>
      <div class="form-actions">
        <button v-if="needsAck(pending, current.policy_code, current.version)" type="button" class="btn primary" :disabled="busy" @click="ack(current)">Tôi đã đọc và hiểu</button>
      </div>
    </section>

    <section v-if="report" class="panel" aria-labelledby="pol-rep" data-testid="pol-report">
      <h2 id="pol-rep">Ai chưa đọc</h2>
      <p>Đã đọc {{ report.read }} / {{ report.required }} ({{ report.percent_read }}%).</p>
      <ul>
        <li v-for="e in report.unread" :key="e">{{ e }}</li>
      </ul>
    </section>
  </section>
</template>
