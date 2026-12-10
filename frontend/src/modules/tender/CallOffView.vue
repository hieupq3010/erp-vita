<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseField from '../../design-system/BaseField.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { cancelCallOff, confirmAllocation, explainLots, loadCallOff, loadContract, parseDispatch, replaceLines, simulateAllocation } from './hubApi'
import { ALLOCATION, BRANCH, DEMAND_STATUS, formatQty, leadNote, LIGHT } from './hubLogic'
import type { AllocationResult, AllocationSim, DispatchProposal, GridRow, LotExplain } from './hubTypes'
import LotInspectorDrawer from './LotInspectorDrawer.vue'
import { nonNegative } from './towerLogic'

const route = useRoute()
const name = computed(() => String(route.params['name'] ?? ''))
const load = useAsync(() => loadCallOff(name.value), 'Không tải được đơn gọi hàng.')
const d = computed(() => load.data.value)
const busy = ref(false)

const closed = computed(() => d.value !== null && d.value.status !== 'Open')
const editable = computed(() => d.value !== null && d.value.caps.edit_lines && d.value.allocation_status === 'RECEIVED')
const gridShortage = computed(() => d.value !== null && Number(d.value.totals.shortage) > 0)

// ---- Công văn + AI bóc tách
const dispatch = ref('')
const dispatchSeeded = ref(false)
const proposal = ref<DispatchProposal | null>(null)
const aiError = ref<string | null>(null)
const lineDraft = ref<{ item: string; qty: string; matched: boolean }[]>([])
const lineError = ref<string | null>(null)
const docRef = ref('')
const deliveryDate = ref('')
const choices = ref<{ item: string; item_name: string }[]>([])
function seed(): void {
  const x = d.value
  if (x === null || dispatchSeeded.value) return
  dispatch.value = x.dispatch_text
  docRef.value = x.hospital_doc_ref
  deliveryDate.value = x.delivery_date
  lineDraft.value = x.grid.map((g) => ({ item: g.item, qty: g.need, matched: true }))
  dispatchSeeded.value = true
  if (x.caps.edit_lines && choices.value.length === 0) {
    void runAction(async () => (choices.value = (await loadContract(x.tender)).items.map((i) => ({ item: i.item, item_name: i.item_name }))), () => undefined)
  }
}
function addLine(): void {
  lineDraft.value = [...lineDraft.value, { item: '', qty: '', matched: true }]
}
function dropLine(i: number): void {
  lineDraft.value = lineDraft.value.filter((_, k) => k !== i)
}
async function reload(): Promise<void> {
  dispatchSeeded.value = false
  await load.reload()
}
watch(d, seed, { immediate: true })

async function runParse(): Promise<void> {
  aiError.value = null
  proposal.value = null
  busy.value = true
  await runAction(
    async () => {
      const r = await parseDispatch(name.value, dispatch.value)
      proposal.value = r.proposal
      lineDraft.value = r.proposal.items.map((i) => ({ item: i.item, qty: i.qty, matched: i.matched === true }))
      if (r.proposal.doc_ref !== '') docRef.value = r.proposal.doc_ref
      if (r.proposal.delivery_date !== '') deliveryDate.value = r.proposal.delivery_date
    },
    (m) => (aiError.value = m),
    'AI không bóc tách được công văn.',
  )
  busy.value = false
}
const usable = computed(() => lineDraft.value.filter((l) => l.matched && l.item !== '' && nonNegative(l.qty) !== null && Number(l.qty) > 0))
async function applyLines(): Promise<void> {
  lineError.value = null
  if (usable.value.length === 0) return void (lineError.value = 'Cần ít nhất một dòng hợp lệ: mặt hàng thuộc danh mục thầu, số lượng lớn hơn 0.')
  if (usable.value.length !== lineDraft.value.length) return void (lineError.value = 'Có dòng chưa hợp lệ (thiếu mặt hàng, số lượng sai hoặc mặt hàng không thuộc thầu). Sửa hoặc xoá dòng đó.')
  busy.value = true
  const ok = await runAction(() => replaceLines(name.value, usable.value.map((l) => ({ item: l.item, qty: l.qty })), dispatch.value, docRef.value, deliveryDate.value), toastError, 'Không áp dụng được dòng hàng.')
  busy.value = false
  if (ok) {
    toastOk('Đã lưu dòng hàng của đơn gọi')
    proposal.value = null
    await reload()
  }
}

// ---- Lot Inspector
const inspect = ref<GridRow | null>(null)
const explain = ref<LotExplain | null>(null)
const explainLoading = ref(false)
const explainError = ref<string | null>(null)
async function openInspector(row: GridRow): Promise<void> {
  const cur = d.value
  if (cur === null) return
  inspect.value = row
  explain.value = null
  explainError.value = null
  explainLoading.value = true
  await runAction(async () => (explain.value = await explainLots(row.item, row.need, cur.delivery_date, { ...cur.requirement })), (m) => (explainError.value = m), 'Không kiểm tra được các lô.')
  explainLoading.value = false
}

// ---- Xác nhận giữ chỗ
const sim = ref<AllocationSim | null>(null)
const confirmOpen = ref(false)
async function askConfirm(): Promise<void> {
  busy.value = true
  const ok = await runAction(async () => (sim.value = await simulateAllocation(name.value)), toastError, 'Không mô phỏng được giữ chỗ.')
  busy.value = false
  confirmOpen.value = ok
}
const simSummary = computed(() => {
  const s = sim.value
  if (s === null) return ''
  const short = s.grid.filter((g) => Number(g.shortage) > 0)
  const total = s.grid.reduce((n, g) => n + Number(g.allocatable), 0)
  return `Giữ FEFO ${formatQty(String(total))} từ các lô đạt chuẩn. ${short.length > 0 ? `Phần thiếu của ${short.length} mặt hàng sẽ đẩy sang hàng đợi Bổ sung hàng.` : 'Không thiếu hàng, không phát sinh nhu cầu mua.'}`
})
async function doConfirm(): Promise<void> {
  confirmOpen.value = false
  busy.value = true
  const res = ref<AllocationResult | null>(null)
  const ok = await runAction(async () => (res.value = await confirmAllocation(name.value)), toastError, 'Không xác nhận được giữ chỗ.')
  busy.value = false
  if (ok && res.value !== null) {
    toastOk(`Đã giữ ${formatQty(res.value.reserved)}, thiếu ${formatQty(res.value.shortage)}, ${res.value.demands.length} nhu cầu mua mới`)
    await reload()
  }
}
const cancelOpen = ref(false)
async function doCancel(): Promise<void> {
  cancelOpen.value = false
  busy.value = true
  const ok = await runAction(() => cancelCallOff(name.value), toastError, 'Không huỷ được đơn gọi hàng.')
  busy.value = false
  if (ok) {
    toastOk('Đã huỷ đơn gọi hàng và trả lại hạn mức')
    await reload()
  }
}
const footerReason = computed(() => {
  const x = d.value
  if (x === null) return ''
  if (closed.value) return 'Đơn đã đóng, không giữ chỗ được nữa.'
  if (!x.caps.confirm) return x.allocation_status === 'RECEIVED' ? 'Bạn chưa có quyền xác nhận giữ chỗ đơn này.' : 'Đơn đã được giữ chỗ.'
  return ''
})
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage wide co" data-testid="call-off-view">
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload()">Thử lại</button></p>
    <p v-if="load.loading.value && !d" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-if="d">
      <header class="co-head">
        <router-link class="back" :to="`/vita/tender/contracts/${d.tender}`"><BaseIcon name="back" :size="16" />{{ d.hospital || d.tender_name }}</router-link>
        <h1>Đơn gọi hàng {{ d.hospital_doc_ref || d.name }}</h1>
        <div class="badges">
          <BaseStatusPill :status="d.status" />
          <BaseStatusPill :label="ALLOCATION[d.allocation_status]?.label ?? d.allocation_status" :tone="ALLOCATION[d.allocation_status]?.tone ?? 'neutral'" data-testid="co-allocation" />
          <BaseStatusPill :label="`Giao ${formatDate(d.delivery_date)}`" tone="neutral" />
          <BaseStatusPill :label="d.standard_label" tone="info" />
        </div>
      </header>

      <div class="split">
        <section class="pane left" aria-labelledby="dispatch-h">
          <h2 id="dispatch-h">Công văn của bệnh viện</h2>
          <dl class="meta-list">
            <div><dt>Hợp đồng</dt><dd>{{ d.contract_no || '—' }}</dd></div>
            <div><dt>Nhận ngày</dt><dd>{{ formatDate(d.received_on) }}</dd></div>
            <div><dt>Tổng số lượng</dt><dd>{{ formatQty(d.qty) }}</dd></div>
          </dl>
          <BaseField v-if="editable" label="Số công văn"><input v-model="docRef" autocomplete="off" /></BaseField>
          <BaseField v-if="editable" label="Ngày giao"><input v-model="deliveryDate" type="date" /></BaseField>
          <BaseField label="Nội dung công văn" full>
            <textarea v-model="dispatch" rows="7" :readonly="!editable" placeholder="Dán nội dung công văn gọi hàng của bệnh viện" data-testid="dispatch-text" />
          </BaseField>
          <template v-if="editable">
            <template v-if="d.ai.module_on">
              <button type="button" class="bbtn" :disabled="busy || !d.ai.available || dispatch.trim() === ''" :title="!d.ai.available ? d.ai.reason : ''" data-testid="ai-parse" @click="runParse"><BaseIcon name="sparkles" :size="16" />AI Bóc tách Công văn</button>
              <p v-if="!d.ai.available" class="hint">{{ d.ai.reason }}</p>
            </template>
            <p v-if="aiError" class="bnote error" role="alert">{{ aiError }}</p>
            <div class="proposal" data-testid="line-editor">
              <span class="blabel">Dòng hàng của đơn{{ proposal ? ' (đề xuất của AI, xem lại trước khi lưu)' : '' }}</span>
              <ul>
                <li v-for="(l, i) in lineDraft" :key="i">
                  <select v-model="l.item" :aria-label="`Mặt hàng dòng ${i + 1}`" @change="l.matched = true">
                    <option value="">Chọn mặt hàng</option>
                    <option v-for="c in choices" :key="c.item" :value="c.item">{{ c.item_name }}</option>
                    <option v-if="l.item !== '' && !choices.some((c) => c.item === l.item)" :value="l.item">{{ l.item }}</option>
                  </select>
                  <input v-model="l.qty" inputmode="decimal" :aria-label="`Số lượng dòng ${i + 1}`" autocomplete="off" />
                  <button type="button" class="bbtn ghost" :aria-label="`Xoá dòng ${i + 1}`" @click="dropLine(i)"><BaseIcon name="remove" :size="16" /></button>
                  <BaseStatusPill v-if="!l.matched" label="Không thuộc thầu" tone="warning" />
                </li>
              </ul>
              <p v-if="lineError" class="bnote error" role="alert">{{ lineError }}</p>
              <div class="row-actions">
                <button type="button" class="bbtn" @click="addLine">Thêm dòng</button>
                <button type="button" class="bbtn primary" :disabled="busy" data-testid="save-lines" @click="applyLines">Lưu dòng hàng</button>
              </div>
            </div>
          </template>
        </section>

        <section class="pane right" aria-labelledby="grid-h">
          <h2 id="grid-h">Bảng phân bổ tương tác</h2>
          <p class="hint">Tồn vật lý so với tồn đạt chuẩn Date và hồ sơ CO/CQ tại ngày giao. Bấm một dòng để xem từng lô và mã lý do loại. Nhánh Xanh: giữ đủ. Vàng: thiếu nhưng đặt bổ sung còn kịp. Đỏ: thiếu và không kịp lead time.</p>
          <div class="btable-wrap">
            <table class="btable grid" data-testid="allocation-grid">
              <thead>
                <tr>
                  <th>Mặt hàng</th><th class="num">Cần</th><th class="num">Tồn vật lý</th><th class="num">Đạt chuẩn</th><th class="num">Giữ được</th><th class="num">Thiếu</th><th>Nhánh</th><th>Lead time</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="g in d.grid" :key="g.line" class="click" tabindex="0" :data-branch="g.branch" @click="openInspector(g)" @keydown.enter="openInspector(g)">
                  <td>{{ g.item_name }}<span class="sub">{{ g.item }}</span><span v-if="g.tolerance_warning" class="sub warn">Đang dùng dung sai hạn mức</span></td>
                  <td class="num">{{ formatQty(g.need) }}</td>
                  <td class="num">{{ formatQty(g.physical) }}</td>
                  <td class="num">{{ formatQty(g.eligible) }}<span v-if="Number(g.excluded) > 0" class="sub warn">Loại {{ formatQty(g.excluded) }}</span></td>
                  <td class="num">{{ formatQty(g.allocatable) }}</td>
                  <td class="num" :class="{ short: Number(g.shortage) > 0 }">{{ formatQty(g.shortage) }}</td>
                  <td><BaseStatusPill :label="BRANCH[g.branch].label" :tone="BRANCH[g.branch].tone" :title="BRANCH[g.branch].hint" /></td>
                  <td>
                    <BaseStatusPill :label="LIGHT[g.lead_light].label" :tone="LIGHT[g.lead_light].tone" />
                    <span v-if="g.lead_light !== 'NONE'" class="sub">{{ leadNote(g.mode, g.latest_po_sea) }}<template v-if="g.default_lead_time"> (lead time mặc định)</template></span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <template v-if="d.demands.length > 0">
            <span class="blabel">Nhu cầu mua phát sinh từ phần thiếu</span>
            <ul class="demands" data-testid="co-demands">
              <li v-for="x in d.demands" :key="x.name">
                <span>{{ x.item }}: {{ formatQty(x.qty) }}</span>
                <BaseStatusPill :label="DEMAND_STATUS[x.status]?.label ?? x.status" :tone="DEMAND_STATUS[x.status]?.tone ?? 'neutral'" />
                <BaseStatusPill :label="LIGHT[x.light].label" :tone="LIGHT[x.light].tone" />
              </li>
            </ul>
            <router-link class="bbtn" to="/vita/tender/replenishment">Mở hàng đợi Bổ sung hàng</router-link>
          </template>
        </section>
      </div>

      <footer class="co-foot" data-testid="co-footer">
        <div class="foot-sum">
          <span>Cần <strong>{{ formatQty(d.totals.need) }}</strong></span>
          <span>Giữ được <strong>{{ formatQty(d.totals.allocatable) }}</strong></span>
          <span :class="{ short: gridShortage }">Thiếu <strong>{{ formatQty(d.totals.shortage) }}</strong></span>
          <BaseStatusPill :label="BRANCH[d.worst].label" :tone="BRANCH[d.worst].tone" />
        </div>
        <span v-if="footerReason" class="foot-reason" data-testid="confirm-reason">{{ footerReason }}</span>
        <div class="foot-act">
          <button v-if="d.caps.cancel && d.status === 'Open'" type="button" class="bbtn" :disabled="busy" data-testid="cancel-call-off" @click="cancelOpen = true">Huỷ đơn gọi hàng</button>
          <button type="button" class="bbtn primary" :disabled="busy || !d.caps.confirm" data-testid="confirm-allocation" @click="askConfirm">Xác nhận Giữ chỗ FEFO và Đẩy phần thiếu</button>
        </div>
      </footer>
    </template>

    <LotInspectorDrawer :open="inspect !== null" :title="inspect ? `Lot Inspector: ${inspect.item_name}` : 'Lot Inspector'" :explain="explain" :loading="explainLoading" :error="explainError" @close="inspect = null" />
    <BaseConfirmModal :open="cancelOpen" title="Huỷ đơn gọi hàng" message="Huỷ đơn gọi hàng, nhả toàn bộ giữ chỗ và trả lại số lượng vào hạn mức thầu. Các nhu cầu mua chưa xử lý của đơn cũng bị huỷ." confirm-label="Huỷ đơn" danger :busy="busy" @confirm="doCancel" @cancel="cancelOpen = false" />
    <BaseConfirmModal :open="confirmOpen" title="Xác nhận giữ chỗ FEFO" :message="simSummary" confirm-label="Xác nhận giữ chỗ" :busy="busy" @confirm="doConfirm" @cancel="confirmOpen = false" />
  </div>
</template>

<style scoped>
.co { padding-bottom: 72px; }
.co-head { display: grid; gap: var(--space-6); margin-bottom: var(--space-12); }
.co-head h1 { margin: 0; font-size: var(--font-size-20); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.back { display: inline-flex; align-items: center; gap: var(--space-4); width: fit-content; font-size: var(--font-size-12); color: var(--color-brand-primary); text-decoration: none; }
.back:hover { text-decoration: underline; }
.badges { display: flex; flex-wrap: wrap; gap: var(--space-6); }
.split { display: grid; grid-template-columns: minmax(240px, 300px) minmax(0, 1fr); gap: var(--space-16); align-items: start; }
.grid :deep(th), .grid :deep(td) { padding-inline: var(--space-6); }
.grid td:first-child { min-width: 150px; }
.pane { display: grid; gap: var(--space-10); min-width: 0; padding: var(--space-12) var(--space-16); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.pane h2 { margin: 0; font-size: var(--font-size-14); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.hint { margin: 0; font-size: var(--font-size-12); color: var(--color-text-muted); }
.meta-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-8); margin: 0; }
.meta-list dt { font-size: var(--font-size-11); text-transform: uppercase; color: var(--color-text-subtle); }
.meta-list dd { margin: 0; font-size: var(--font-size-13); color: var(--color-text-strong); overflow-wrap: anywhere; }
.bfield textarea { width: 100%; resize: vertical; }
.proposal ul { list-style: none; margin: 0 0 var(--space-8); padding: 0; display: grid; gap: var(--space-6); }
.proposal li { display: grid; grid-template-columns: minmax(0, 1fr) 90px auto auto; align-items: center; gap: var(--space-6); font-size: var(--font-size-13); }
.proposal select { font: inherit; font-size: var(--font-size-13); padding: var(--space-4) var(--space-6); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--v-bg-page); color: var(--color-text-body); min-width: 0; }
.row-actions { display: flex; flex-wrap: wrap; gap: var(--space-8); }
.proposal input { font: inherit; font-size: var(--font-size-13); padding: var(--space-4) var(--space-8); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); text-align: right; background: var(--v-bg-page); color: var(--color-text-body); min-width: 0; }
.grid .click:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: -2px; }
.sub { display: block; font-size: var(--font-size-12); color: var(--color-text-muted); }
.sub.warn, .short, .short strong { color: var(--color-semantic-danger-text); }
.demands { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-6); font-size: var(--font-size-13); }
.demands li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); }
.co-foot { position: sticky; bottom: 0; z-index: 4; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-8) var(--space-16); margin-top: var(--space-16); padding: var(--space-10) var(--space-16); background: var(--v-bg-page); border: 1px solid var(--color-border-medium); border-radius: var(--radius-card); box-shadow: 0 -2px 8px rgb(0 0 0 / 6%), 0 48px 0 0 var(--v-bg-page); }
.foot-sum { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8) var(--space-16); font-size: var(--font-size-13); color: var(--color-text-muted); }
.foot-sum strong { color: var(--color-text-strong); font-variant-numeric: tabular-nums; }
.foot-act { display: flex; flex-wrap: wrap; gap: var(--space-8); }
.foot-reason { font-size: var(--font-size-12); color: var(--color-text-muted); }
@media (max-width: 1100px) { .split { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 768px) { .co-foot { flex-direction: column; align-items: stretch; } .meta-list { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
