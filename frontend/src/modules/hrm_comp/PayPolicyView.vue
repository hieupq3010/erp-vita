<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { acknowledgePolicy, fetchMyIncome, fetchMyPending, fetchPolicies, fetchPolicyVersion, fetchRules, fetchUnread } from './api'
import { POLICY_STATUS_LABEL, periodOf, shiftPeriod } from './logic'
import type { IncomeSheet, PendingPolicy, PolicyRow, PolicyVersion, RuleRow, UnreadReport } from './types'

type Tab = 'income' | 'rules' | 'policy'
const tab = ref<Tab>('income')
const period = ref(periodOf(new Date()))
const income = ref<IncomeSheet | null>(null)
const incomeMsg = ref<string | null>(null)
const rules = ref<RuleRow[]>([])
const policies = ref<PolicyRow[]>([])
const pending = ref<PendingPolicy[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const open = ref<PolicyVersion | null>(null)
const unread = ref<UnreadReport | null>(null)

const canSeeRules = computed(() => {
  const b = session.data
  return b !== null && ['view_cost_margin', 'write', 'approve'].some((a) => can(b, 'mod_hrm_comp', a))
})
const canReport = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'approve'))
const RULE_COLS: TableColumn[] = [
  { key: 'code', label: 'Mã quy tắc' },
  { key: 'kind', label: 'Loại' },
  { key: 'metric', label: 'Chỉ tiêu' },
  { key: 'effective_from', label: 'Hiệu lực từ' },
  { key: 'positions', label: 'Vị trí áp dụng' },
]
const POLICY_COLS: TableColumn[] = [
  { key: 'policy_code', label: 'Mã' },
  { key: 'title', label: 'Tiêu đề' },
  { key: 'current_version', label: 'Phiên bản hiệu lực', align: 'right' },
  { key: 'ack', label: 'Xác nhận' },
]
const ruleRows = computed(() => rules.value.map((r) => ({ ...r, positions: r.positions.join(', ') || 'Mọi vị trí' })))
const isPending = (p: PolicyRow): boolean => pending.value.some((x) => x.policy_code === p.policy_code)

async function guard(fn: () => Promise<void>, fallback: string): Promise<void> {
  loading.value = true
  error.value = null
  try {
    await fn()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, fallback)
  } finally {
    loading.value = false
  }
}
async function loadTab(): Promise<void> {
  if (tab.value === 'income') {
    incomeMsg.value = null
    income.value = null
    await guard(async () => {
      try {
        income.value = await fetchMyIncome(period.value)
      } catch (e) {
        if (isForbidden(e)) throw e
        // Kỳ chưa chạy lương là trạng thái bình thường, không phải lỗi hệ thống.
        incomeMsg.value = describeError(e, 'Kỳ này chưa có phiếu thu nhập của bạn.')
      }
    }, 'Không tải được thu nhập.')
  } else if (tab.value === 'rules') await guard(async () => void (rules.value = await fetchRules()), 'Không tải được quy tắc lương.')
  else await guard(async () => void ([policies.value, pending.value] = await Promise.all([fetchPolicies(), fetchMyPending()])), 'Không tải được chính sách.')
}
watch([tab, period], () => void loadTab(), { immediate: true })

async function openPolicy(p: PolicyRow): Promise<void> {
  if (p.current_version === null) return toastError('Chính sách này chưa có phiên bản hiệu lực.')
  unread.value = null
  busy.value = true
  try {
    open.value = await fetchPolicyVersion(p.policy_code, p.current_version)
  } catch (e) {
    toastError(describeError(e, 'Không mở được chính sách.'))
  } finally {
    busy.value = false
  }
}
async function ack(): Promise<void> {
  const v = open.value
  if (v === null) return
  busy.value = true
  try {
    await acknowledgePolicy(v.policy_code, v.version)
    toastOk('Đã ghi nhận bạn đã đọc chính sách.')
    pending.value = await fetchMyPending()
  } catch (e) {
    toastError(describeError(e, 'Không ghi nhận được xác nhận.'))
  } finally {
    busy.value = false
  }
}
async function showUnread(): Promise<void> {
  const v = open.value
  if (v === null) return
  busy.value = true
  try {
    unread.value = await fetchUnread(v.policy_code, v.version)
  } catch (e) {
    toastError(describeError(e, 'Không tải được báo cáo chưa đọc.'))
  } finally {
    busy.value = false
  }
}
const needsAckNow = computed(() => open.value !== null && pending.value.some((x) => x.policy_code === open.value?.policy_code && x.version === open.value.version))
const move = (d: number): void => void (period.value = shiftPeriod(period.value, d) ?? period.value)
const money = (v: string): string => formatVnd(v)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="pay-policy">
    <BasePageHeader eyebrow="Nhân sự" title="Lương & Chính sách" subtitle="Thu nhập của bạn, quy tắc tính lương và chính sách nội bộ cần xác nhận." />
    <div class="btabs" role="tablist">
      <button type="button" class="btab" role="tab" :aria-selected="tab === 'income'" @click="tab = 'income'">Thu nhập của tôi</button>
      <button v-if="canSeeRules" type="button" class="btab" role="tab" :aria-selected="tab === 'rules'" @click="tab = 'rules'">Quy tắc lương</button>
      <button type="button" class="btab" role="tab" :aria-selected="tab === 'policy'" @click="tab = 'policy'">Chính sách nội bộ<span v-if="pending.length > 0"> ({{ pending.length }})</span></button>
    </div>
    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="loadTab">Thử lại</button></p>

    <template v-if="tab === 'income'">
      <div class="bfilter">
        <button type="button" class="bbtn" aria-label="Kỳ trước" @click="move(-1)">‹</button>
        <input v-model="period" type="month" aria-label="Kỳ lương" />
        <button type="button" class="bbtn" aria-label="Kỳ sau" @click="move(1)">›</button>
      </div>
      <span v-if="loading" class="bskel" style="height: 80px" />
      <p v-else-if="incomeMsg" class="bnote">{{ incomeMsg }}</p>
      <template v-else-if="income">
        <dl class="bstats">
          <div class="bstat"><dt>Tổng thu nhập</dt><dd style="font-size: var(--font-size-18)">{{ money(income.gross) }}</dd></div>
          <div class="bstat"><dt>Thực nhận</dt><dd style="font-size: var(--font-size-18)">{{ money(income.net) }}</dd></div>
          <div class="bstat"><dt>Đang giữ lại</dt><dd style="font-size: var(--font-size-18)">{{ money(income.held) }}</dd></div>
        </dl>
        <table class="btable">
          <thead><tr><th scope="col">Khoản</th><th scope="col" class="num">Đã chi</th><th scope="col" class="num">Giữ lại</th></tr></thead>
          <tbody><tr v-for="l in income.lines" :key="l.code"><td>{{ l.code }}<span v-if="l.manual"> (nhập tay)</span></td><td class="num">{{ money(l.paid) }}</td><td class="num">{{ money(l.held) }}</td></tr></tbody>
        </table>
      </template>
    </template>

    <BaseDataTable v-else-if="tab === 'rules'" :columns="RULE_COLS" :rows="ruleRows" :row-key="(r: Record<string, unknown>) => String(r['code'])" :loading="loading" empty-title="Chưa có quy tắc lương" />

    <BaseDataTable v-else :columns="POLICY_COLS" :rows="policies as unknown as Record<string, unknown>[]" :row-key="(r: Record<string, unknown>) => String(r['policy_code'])" :loading="loading" clickable empty-title="Chưa có chính sách nội bộ" @row-click="(r: Record<string, unknown>) => openPolicy(r as unknown as PolicyRow)">
      <template #cell-current_version="{ row }">{{ row['current_version'] ?? '—' }}</template>
      <template #cell-ack="{ row }"><BaseStatusPill :label="isPending(row as unknown as PolicyRow) ? 'Cần xác nhận' : 'Đã xác nhận'" :tone="isPending(row as unknown as PolicyRow) ? 'warning' : 'success'" /></template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="open !== null" :title="open ? `${open.title} · v${open.version}` : ''" @close="open = null">
      <template v-if="open">
        <p><BaseStatusPill :label="POLICY_STATUS_LABEL[open.status]" tone="info" /> <span v-if="!open.intact" class="bnote error">Nội dung không khớp mã băm: báo IT kiểm tra.</span></p>
        <p style="white-space: pre-wrap">{{ open.body }}</p>
        <p class="bpage-eyebrow">Áp dụng cho: {{ open.required_positions.join(', ') || 'mọi vị trí' }}</p>
        <div v-if="unread" class="bnote" role="status">Đã đọc {{ unread.read }}/{{ unread.required }} ({{ unread.percent_read }}%). Chưa đọc: {{ unread.unread.join(', ') || 'không ai' }}.</div>
      </template>
      <template #footer>
        <button v-if="canReport" type="button" class="bbtn" :disabled="busy" @click="showUnread">Báo cáo chưa đọc</button>
        <button v-if="needsAckNow" type="button" class="bbtn primary" :disabled="busy" @click="ack">Tôi đã đọc và đồng ý</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>
