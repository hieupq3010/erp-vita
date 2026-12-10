<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseField from '../../design-system/BaseField.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { addPartner, approveException, loadPool, lockAndCreatePo, postCost, requestException, setCommitment, simulateCost, type CostSimResult } from './hubApi'
import { countdown, deadlineTone, formatPct, formatQty, lockReason, OPTION_LABEL, POOL_STATUS, RISK_LABEL } from './hubLogic'
import type { PoolLineRow } from './hubTypes'
import SegBar from './SegBar.vue'
import { COMMIT_LABEL, COMMIT_TONE, isBalanced, METHOD_LABEL, nonNegative, PARTICIPANT_LABEL } from './towerLogic'

const route = useRoute()
const name = computed(() => String(route.params['batchId'] ?? ''))
const load = useAsync(() => loadPool(name.value), 'Không tải được rổ gom MOQ.')
const p = computed(() => load.data.value)
const busy = ref(false)
const lockOpen = ref(false)
const lockMsg = ref<string[]>([])
const editable = computed(() => p.value !== null && p.value.caps.write && !p.value.locked && p.value.po_reference === '')
const hasLedger = computed(() => (p.value?.ledger.length ?? 0) > 0)

async function act(fn: () => Promise<unknown>, ok: string, fallback: string): Promise<boolean> {
  busy.value = true
  const done = await runAction(fn, toastError, fallback)
  busy.value = false
  if (done) {
    toastOk(ok)
    await load.reload()
  }
  return done
}

// ---- Cam kết đối tác + thêm đối tác
const COMMITS = Object.keys(COMMIT_LABEL)
const changeCommit = (l: PoolLineRow, status: string): Promise<boolean> => act(() => setCommitment(name.value, l.name, status), 'Đã cập nhật cam kết đối tác', 'Không cập nhật được cam kết.')
const partner = reactive({ participant: '', customer: '', qty: '', fob_value: '', weight_kg: '', volume_cbm: '', status: 'PROPOSED' })
const partnerError = ref<string | null>(null)
async function savePartner(): Promise<void> {
  const q = nonNegative(partner.qty)
  const f = nonNegative(partner.fob_value)
  partnerError.value = partner.participant.trim() === '' ? 'Nhập tên đối tác' : q === null || Number(q) <= 0 ? 'Số lượng phải lớn hơn 0' : f === null ? 'Giá trị FOB phải là số không âm' : null
  if (partnerError.value !== null || q === null || f === null) return
  const w = nonNegative(partner.weight_kg || '0')
  const v = nonNegative(partner.volume_cbm || '0')
  if (w === null || v === null) return void (partnerError.value = 'Trọng lượng và thể tích phải là số không âm')
  const ok = await act(() => addPartner({ pool: name.value, participant: partner.participant.trim(), customer: partner.customer.trim(), qty: q, fob_value: f, weight_kg: w, volume_cbm: v, status: partner.status }), 'Đã thêm đối tác vào rổ', 'Không thêm được đối tác.')
  if (ok) Object.assign(partner, { participant: '', customer: '', qty: '', fob_value: '', weight_kg: '', volume_cbm: '', status: 'PROPOSED' })
}

// ---- Landed cost (Largest Remainder)
const cost = reactive({ type: '', amount: '', method: 'WEIGHT' })
const sim = ref<CostSimResult | null>(null)
const costError = ref<string | null>(null)
const balanced = computed(() => (sim.value ? isBalanced(sim.value.amount, sim.value.allocations.map((a) => a.amount)) : false))
async function runSim(): Promise<void> {
  costError.value = null
  sim.value = null
  const a = nonNegative(cost.amount)
  if (a === null || Number(a) <= 0) return void (costError.value = 'Chi phí phải là số lớn hơn 0')
  busy.value = true
  await runAction(async () => (sim.value = await simulateCost(name.value, a, cost.method)), (m) => (costError.value = m), 'Không mô phỏng được phân bổ.')
  busy.value = false
}
async function postSim(): Promise<void> {
  if (cost.type.trim() === '') return void (costError.value = 'Nhập loại chi phí')
  const ok = await act(() => postCost(name.value, cost.type.trim(), cost.amount.trim(), cost.method), 'Đã ghi sổ chi phí mua chung', 'Không ghi sổ được.')
  if (ok) {
    Object.assign(cost, { type: '', amount: '' })
    sim.value = null
  }
}

// ---- Ngoại lệ + khoá rổ
const askException = (): Promise<boolean> => act(() => requestException(name.value), 'Đã gửi yêu cầu duyệt ngoại lệ', 'Không gửi được yêu cầu.')
const approveEx = (): Promise<boolean> => act(() => approveException(name.value), 'Đã duyệt ngoại lệ', 'Không duyệt được ngoại lệ.')
async function doLock(): Promise<void> {
  lockOpen.value = false
  lockMsg.value = []
  const res = ref<Awaited<ReturnType<typeof lockAndCreatePo>> | null>(null)
  busy.value = true
  const ok = await runAction(async () => (res.value = await lockAndCreatePo(name.value)), toastError, 'Không khoá được rổ.')
  busy.value = false
  if (ok && res.value !== null) {
    toastOk(`Đã khoá rổ và sinh PO tổng ${res.value.po}`)
    await load.reload()
  }
}
const lockDisabledReason = computed(() => {
  const x = p.value
  if (x === null) return ''
  if (x.locked || x.po_reference) return 'Rổ đã khoá và đã sinh PO tổng.'
  if (!x.caps.lock) return 'Bạn chưa có quyền khoá rổ (cần quyền Thủ kho hoặc quản lý mua).'
  if (!x.can_lock) return x.lock_reasons.map(lockReason).join('; ')
  return ''
})
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage wide pd" data-testid="pool-detail">
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload()">Thử lại</button></p>
    <p v-if="load.loading.value && !p" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-if="p">
      <header class="pd-head">
        <router-link class="back" to="/vita/tender/moq-pooling"><BaseIcon name="back" :size="16" />Gom hàng MOQ</router-link>
        <h1>{{ p.title }}</h1>
        <div class="badges">
          <BaseStatusPill :label="POOL_STATUS[p.status]?.label ?? p.status" :tone="POOL_STATUS[p.status]?.tone ?? 'neutral'" data-testid="pool-status" />
          <BaseStatusPill :label="p.pool_type === 'CO_PURCHASE' ? 'Mua chung với đối tác' : 'Rổ nội bộ'" tone="neutral" />
          <BaseStatusPill v-if="!p.locked" :label="countdown(p.hours_left)" :tone="deadlineTone(p.hours_left)" />
          <BaseStatusPill v-if="p.po_reference" :label="`PO ${p.po_reference}`" tone="success" />
        </div>
        <p class="sub">{{ p.item_name }} ({{ p.item }}), nhà cung cấp {{ p.supplier || '—' }}, {{ p.shipping_mode === 'AIR' ? 'đường hàng không' : 'đường biển' }}. Hạn chốt {{ formatDate(p.deadline, true) }}.</p>
      </header>

      <section aria-labelledby="prog-h" class="blk">
        <h2 id="prog-h">Tiến độ đạt MOQ</h2>
        <SegBar :segments="p.segments" :label="`Tiến độ MOQ của ${p.title}`" legend />
        <dl class="bstats">
          <div class="bstat"><dt>Đã cam kết</dt><dd>{{ formatQty(p.qty) }}</dd></div>
          <div class="bstat"><dt>MOQ yêu cầu</dt><dd>{{ formatQty(p.moq_qty) }}</dd></div>
          <div class="bstat"><dt>Đạt MOQ</dt><dd>{{ formatPct(p.moq_pct) }}</dd></div>
          <div class="bstat"><dt>Giá trị / MOV</dt><dd class="sm">{{ formatVnd(p.value) }} / {{ formatVnd(p.mov_amount) }}</dd></div>
        </dl>
      </section>

      <section aria-labelledby="dec-h" class="blk" data-testid="decision-card">
        <h2 id="dec-h"><BaseIcon name="gauge" :size="16" />Thẻ quyết định gom hàng</h2>
        <p v-if="!p.decision" class="sub">{{ p.decision_note || 'Chưa đủ dữ liệu (nhu cầu tháng, hạn dùng) để tính chỉ số rủi ro cận date.' }}</p>
        <template v-else>
          <p class="sub">Phần còn thiếu so với MOQ: <strong>{{ formatQty(p.decision.gap) }}</strong>. Cửa sổ an toàn {{ formatQty(p.decision.safe_window) }} tháng. <template v-if="p.decision.needs_exception">Tự gánh toàn bộ có rủi ro cao, cần duyệt ngoại lệ.</template></p>
          <ul class="options">
            <li v-for="o in p.decision.options" :key="o.code" :class="{ rec: o.code === p.decision.recommended, off: !o.available }" :data-option="o.code">
              <div class="opt-head">
                <strong>{{ OPTION_LABEL[o.code] }}</strong>
                <BaseStatusPill v-if="o.code === p.decision.recommended" label="Đề xuất" tone="info" />
                <BaseStatusPill v-if="!o.available" label="Chưa khả dụng" tone="neutral" />
              </div>
              <dl>
                <div><dt>Số lượng tự gánh</dt><dd>{{ formatQty(o.absorbed_qty) }}</dd></div>
                <div><dt>Số tháng tiêu thụ</dt><dd>{{ o.m_consume === null ? '—' : formatQty(o.m_consume) }}</dd></div>
                <div><dt>Chỉ số rủi ro cận date</dt><dd>{{ o.index === null ? '—' : formatQty(o.index) }}</dd></div>
              </dl>
              <BaseStatusPill :label="RISK_LABEL[o.risk].label" :tone="RISK_LABEL[o.risk].tone" />
            </li>
          </ul>
        </template>
      </section>

      <section aria-labelledby="led-h" class="blk" data-testid="copurchase-ledger">
        <h2 id="led-h">Sổ mua chung (Co-Purchase Ledger)</h2>
        <dl class="loa">
          <div><dt>Pháp nhân nhập khẩu</dt><dd>{{ p.importer || 'Chưa có' }}</dd></div>
          <div><dt>Giấy uỷ quyền (LOA)</dt><dd>{{ p.loa_holder_ref || 'Chưa có' }}</dd></div>
          <div><dt>Bàn giao hồ sơ</dt><dd>{{ p.document_handover_policy || '—' }}</dd></div>
        </dl>
        <p v-if="hasLedger" class="bnote">Rổ đã có bút toán chi phí chung nên không đổi được các dòng, để sổ không lệch.</p>
        <div class="btable-wrap">
          <table class="btable">
            <thead>
              <tr><th>Bên tham gia</th><th>Loại</th><th>Cam kết</th><th class="num">SL</th><th class="num">Giá trị FOB</th><th class="num">Chi phí chung</th><th class="num">Giá vốn / đơn vị</th></tr>
            </thead>
            <tbody>
              <tr v-for="l in p.lines" :key="l.name" :data-partner="l.participant_type">
                <td>{{ l.participant }}<span v-if="l.customer" class="sub">{{ l.customer }}</span></td>
                <td>{{ PARTICIPANT_LABEL[l.participant_type] ?? l.participant_type }}</td>
                <td>
                  <select v-if="editable && l.participant_type === 'EXTERNAL_PARTNER'" :value="l.commitment_status" :aria-label="`Cam kết của ${l.participant}`" :disabled="busy || hasLedger" @change="changeCommit(l, ($event.target as HTMLSelectElement).value)">
                    <option v-for="c in COMMITS" :key="c" :value="c">{{ COMMIT_LABEL[c] }}</option>
                  </select>
                  <BaseStatusPill v-else :label="COMMIT_LABEL[l.commitment_status] ?? l.commitment_status" :tone="COMMIT_TONE[l.commitment_status] ?? 'neutral'" />
                  <span v-if="!l.counted" class="sub">Chưa tính vào MOQ</span>
                </td>
                <td class="num">{{ formatQty(l.qty) }}</td>
                <td class="num">{{ formatVnd(l.fob_value) }}</td>
                <td class="num">{{ formatVnd(l.shared_cost) }}</td>
                <td class="num">{{ formatVnd(l.unit_landed_cost) }}</td>
              </tr>
              <tr v-if="p.lines.length === 0"><td colspan="7" class="sub">Rổ chưa có bên tham gia nào.</td></tr>
            </tbody>
          </table>
        </div>
        <form v-if="editable && p.pool_type === 'CO_PURCHASE' && !hasLedger" class="bform partner" novalidate @submit.prevent="savePartner">
          <BaseField label="Đối tác *"><input v-model="partner.participant" autocomplete="off" /></BaseField>
          <BaseField label="Khách hàng cuối"><input v-model="partner.customer" autocomplete="off" /></BaseField>
          <BaseField label="Số lượng *"><input v-model="partner.qty" inputmode="decimal" autocomplete="off" /></BaseField>
          <BaseField label="Giá trị FOB (đồng) *"><input v-model="partner.fob_value" inputmode="numeric" autocomplete="off" /></BaseField>
          <BaseField label="Trọng lượng (kg)"><input v-model="partner.weight_kg" inputmode="decimal" autocomplete="off" /></BaseField>
          <BaseField label="Thể tích (CBM)"><input v-model="partner.volume_cbm" inputmode="decimal" autocomplete="off" /></BaseField>
          <BaseField label="Cam kết"><select v-model="partner.status"><option v-for="c in COMMITS" :key="c" :value="c">{{ COMMIT_LABEL[c] }}</option></select></BaseField>
          <p v-if="partnerError" class="bnote error full" role="alert">{{ partnerError }}</p>
          <div class="bfield full"><button type="submit" class="bbtn" :disabled="busy">Thêm đối tác</button></div>
        </form>
      </section>

      <section aria-labelledby="lc-h" class="blk" data-testid="landed-cost">
        <h2 id="lc-h">Chi phí mua chung (Landed Cost, chia theo phần dư lớn nhất)</h2>
        <form v-if="editable" class="bform cost" novalidate @submit.prevent="runSim">
          <BaseField label="Loại chi phí"><input v-model="cost.type" autocomplete="off" placeholder="Ví dụ: cước vận chuyển" /></BaseField>
          <BaseField label="Số tiền (đồng)"><input v-model="cost.amount" inputmode="numeric" autocomplete="off" @input="sim = null" /></BaseField>
          <BaseField label="Cách chia"><select v-model="cost.method" @change="sim = null"><option v-for="(t, k) in METHOD_LABEL" :key="k" :value="k">{{ t }}</option></select></BaseField>
          <div class="bfield row-actions"><button type="submit" class="bbtn" :disabled="busy">Mô phỏng chia</button><button type="button" class="bbtn primary" :disabled="busy || sim === null || !balanced" @click="postSim">Ghi sổ</button></div>
        </form>
        <p v-if="costError" class="bnote error" role="alert">{{ costError }}</p>
        <div v-if="sim" class="bnote" role="status" data-testid="cost-sim">
          <strong>Tổng phân bổ {{ formatVnd(sim.allocated_total) }} = tổng gốc {{ formatVnd(sim.amount) }}</strong> ({{ balanced ? 'khớp tuyệt đối' : 'LỆCH, không ghi sổ' }}).
          <ul><li v-for="a in sim.allocations" :key="a.line">{{ a.participant }}: <strong>{{ formatVnd(a.amount) }}</strong></li></ul>
        </div>
        <div class="btable-wrap">
          <table class="btable">
            <thead><tr><th>Loại chi phí</th><th>Cách chia</th><th>Ngày ghi</th><th class="num">Số tiền</th></tr></thead>
            <tbody>
              <tr v-for="e in p.ledger" :key="e.name"><td>{{ e.cost_type }}</td><td>{{ METHOD_LABEL[e.method] ?? e.method }}</td><td>{{ formatDate(e.posted_on) }}</td><td class="num">{{ formatVnd(e.amount) }}</td></tr>
              <tr v-if="p.ledger.length === 0"><td colspan="4" class="sub">Chưa có bút toán chi phí chung.</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <footer class="pd-foot" data-testid="pool-footer">
        <div class="foot-info">
          <span v-if="lockDisabledReason" class="sub" data-testid="lock-reason">{{ lockDisabledReason }}</span>
          <span v-else class="sub">Đủ điều kiện khoá: MOQ/MOV đạt, đối tác đã xác nhận hoặc đặt cọc.</span>
          <p v-if="lockMsg.length > 0" class="bnote error" role="alert">{{ lockMsg.join('; ') }}</p>
        </div>
        <div class="foot-act">
          <button v-if="p.decision?.needs_exception && !p.exception_approved && !p.exception_requested && p.caps.write && !p.locked" type="button" class="bbtn" :disabled="busy" @click="askException">Gửi duyệt ngoại lệ</button>
          <button v-if="p.exception_requested && !p.exception_approved && p.caps.approve" type="button" class="bbtn" :disabled="busy" data-testid="approve-exception" @click="approveEx">Duyệt ngoại lệ</button>
          <span v-else-if="p.exception_requested && !p.exception_approved" class="sub">Đang chờ người duyệt ngoại lệ</span>
          <button type="button" class="bbtn primary" :disabled="busy || lockDisabledReason !== ''" data-testid="lock-and-po" @click="lockOpen = true">Khóa rổ và Sinh PO tổng</button>
        </div>
      </footer>
    </template>
    <BaseConfirmModal :open="lockOpen" title="Khoá rổ và sinh PO tổng" :message="p ? `Khoá rổ ${p.title} với ${formatQty(p.qty)} đơn vị (${formatVnd(p.value)}) và sinh PO tổng cho nhà cung cấp. Sau khi khoá không sửa dòng nữa; các nhu cầu mua trong rổ được liên kết với PO.` : ''" confirm-label="Khoá rổ và sinh PO" :busy="busy" @confirm="doLock" @cancel="lockOpen = false" />
  </div>
</template>

<style scoped>
.pd { padding-bottom: 72px; }
.pd-head { display: grid; gap: var(--space-6); margin-bottom: var(--space-12); }
.pd-head h1 { margin: 0; font-size: var(--font-size-20); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.back { display: inline-flex; align-items: center; gap: var(--space-4); width: fit-content; font-size: var(--font-size-12); color: var(--color-brand-primary); text-decoration: none; }
.back:hover { text-decoration: underline; }
.badges { display: flex; flex-wrap: wrap; gap: var(--space-6); }
.sub { margin: 0; font-size: var(--font-size-12); color: var(--color-text-muted); }
td .sub, .options .sub { display: block; }
.blk { display: grid; gap: var(--space-10); margin-bottom: var(--space-20); }
.blk h2 { display: flex; align-items: center; gap: var(--space-6); margin: 0; padding-bottom: var(--space-4); border-bottom: 1px solid var(--color-border-subtle); font-size: var(--font-size-14); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.sm { font-size: var(--font-size-16); }
.options { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: var(--space-12); }
.options li { display: grid; gap: var(--space-8); align-content: start; padding: var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.options li.rec { border-color: var(--color-brand-primary); background: var(--color-brand-primary-tint10); }
.options li.off { opacity: 0.7; }
.opt-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-6); }
.options dl { display: grid; gap: var(--space-4); margin: 0; }
.options dl div { display: flex; justify-content: space-between; gap: var(--space-8); font-size: var(--font-size-13); }
.options dt { color: var(--color-text-muted); }
.options dd { margin: 0; font-variant-numeric: tabular-nums; color: var(--color-text-strong); }
.loa { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-12); margin: 0; }
.loa dt { font-size: var(--font-size-11); text-transform: uppercase; color: var(--color-text-subtle); }
.loa dd { margin: 0; font-size: var(--font-size-13); color: var(--color-text-strong); overflow-wrap: anywhere; }
.btable select { font: inherit; font-size: var(--font-size-13); padding: var(--space-4) var(--space-6); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--v-bg-page); color: var(--color-text-body); }
.partner { grid-template-columns: repeat(4, minmax(0, 1fr)); margin-top: var(--space-8); align-items: end; }
.cost { grid-template-columns: repeat(4, minmax(0, 1fr)); align-items: end; }
.row-actions { flex-direction: row; gap: var(--space-8); }
.full { grid-column: 1 / -1; }
.cost ul { margin: var(--space-8) 0 0; padding-left: var(--space-16); }
.pd-foot { position: sticky; bottom: 0; z-index: 4; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-8) var(--space-16); padding: var(--space-10) var(--space-16); background: var(--v-bg-page); border: 1px solid var(--color-border-medium); border-radius: var(--radius-card); box-shadow: 0 -2px 8px rgb(0 0 0 / 6%), 0 48px 0 0 var(--v-bg-page); }
.foot-act { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); }
.foot-info { min-width: 0; flex: 1 1 260px; }
@media (max-width: 1280px) { .partner, .cost { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 768px) { .loa, .partner, .cost { grid-template-columns: minmax(0, 1fr); } .pd-foot { flex-direction: column; align-items: stretch; } .foot-act { justify-content: stretch; } }
</style>
