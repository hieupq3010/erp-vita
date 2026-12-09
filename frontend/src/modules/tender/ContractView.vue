<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../../core/access'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseField from '../../design-system/BaseField.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { addAnnex, loadContract, simulateAnnex } from './towerApi'
import { signedNonZero } from './towerLogic'
import type { Annex, AnnexSim, ContractCallOff } from './towerTypes'
import UsageMeter from './UsageMeter.vue'

type Tab = 'overview' | 'quota' | 'calloffs' | 'annexes'
const TABS: readonly { key: Tab; label: string }[] = [
  { key: 'overview', label: 'Tổng quan' },
  { key: 'quota', label: 'Hạn mức' },
  { key: 'calloffs', label: 'Gọi hàng' },
  { key: 'annexes', label: 'Phụ lục' },
]

const route = useRoute()
const name = computed(() => String(route.params['name'] ?? ''))
const load = useAsync(() => loadContract(name.value), 'Không tải được hợp đồng thầu.')
const c = computed(() => load.data.value)
const tab = ref<Tab>('overview')
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_tender_moq', 'write'))

const form = reactive({ annex_no: '', delta: '', signed_on: '', note: '' })
const sim = ref<AnnexSim | null>(null)
const formError = ref<string | null>(null)
const confirm = ref(false)
const busy = ref(false)

const COLS_CO: TableColumn[] = [
  { key: 'name', label: 'Mã đơn' },
  { key: 'qty', label: 'Số lượng', align: 'right' },
  { key: 'delivery_date', label: 'Ngày giao' },
  { key: 'status', label: 'Trạng thái' },
]
const COLS_AN: TableColumn[] = [
  { key: 'annex_no', label: 'Số phụ lục' },
  { key: 'delta_qty', label: 'Điều chỉnh SL', align: 'right' },
  { key: 'signed_on', label: 'Ngày ký' },
  { key: 'note', label: 'Nội dung' },
  { key: 'by', label: 'Người nhập' },
]
const rowName = (r: { name: string }): string => r.name

function resetSim(): void {
  sim.value = null
  formError.value = null
}

async function runSim(): Promise<void> {
  formError.value = null
  sim.value = null
  const d = signedNonZero(form.delta)
  if (form.annex_no.trim() === '') {
    formError.value = 'Nhập số phụ lục'
    return
  }
  if (d === null) {
    formError.value = 'Điều chỉnh phải là số khác 0 (số âm = giảm hạn mức)'
    return
  }
  busy.value = true
  await runAction(async () => (sim.value = await simulateAnnex(name.value, d)), (m) => (formError.value = m), 'Không mô phỏng được phụ lục.')
  busy.value = false
}

async function save(): Promise<void> {
  confirm.value = false
  busy.value = true
  const ok = await runAction(
    () => addAnnex(name.value, form.annex_no.trim(), form.delta.trim(), form.note.trim(), form.signed_on),
    (m) => toastError(m),
    'Không lưu được phụ lục.',
  )
  busy.value = false
  if (ok) {
    toastOk('Đã lưu phụ lục')
    Object.assign(form, { annex_no: '', delta: '', signed_on: '', note: '' })
    sim.value = null
    await load.reload()
  }
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="contract-view">
    <BasePageHeader eyebrow="Hợp đồng thầu" :title="c?.tender_name ?? 'Hợp đồng thầu'" :subtitle="c ? `${c.customer} - mã ${c.name}` : ''">
      <template #actions>
        <router-link class="bbtn" to="/vita/tender">Danh sách</router-link>
        <router-link class="bbtn" to="/vita/tender/workspace">Đơn gọi hàng</router-link>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-else-if="c">
      <div class="btabs" role="tablist" aria-label="Nội dung hợp đồng">
        <button v-for="t in TABS" :key="t.key" type="button" class="btab" role="tab" :aria-selected="tab === t.key" @click="tab = t.key">
          {{ t.label }}<template v-if="t.key === 'calloffs'"> ({{ c.call_offs.length }})</template><template v-if="t.key === 'annexes'"> ({{ c.annexes.length }})</template>
        </button>
      </div>

      <section v-if="tab === 'overview'" role="tabpanel" aria-label="Tổng quan">
        <dl class="bstats">
          <div class="bstat"><dt>SL trúng thầu</dt><dd>{{ c.won_qty }}</dd></div>
          <div class="bstat"><dt>Điều chỉnh phụ lục</dt><dd>{{ c.amended_delta }}</dd></div>
          <div class="bstat"><dt>Hiệu lực</dt><dd>{{ c.quota.effective }}</dd></div>
          <div class="bstat"><dt>Đã gọi</dt><dd>{{ c.called_qty }}</dd></div>
          <div class="bstat"><dt>Dung sai</dt><dd>{{ c.tolerance_percent }}%</dd></div>
        </dl>
        <p><BaseStatusPill :status="c.status" /> Khách hàng: <strong>{{ c.customer }}</strong></p>
        <UsageMeter :pct="c.quota.usage_pct" :tone="c.tone" :label="`Đã dùng ${c.quota.usage_pct}% hạn mức`" />
        <p class="meta">Đã dùng {{ c.quota.usage_pct }}% số lượng hiệu lực.</p>
      </section>

      <section v-else-if="tab === 'quota'" role="tabpanel" aria-label="Hạn mức">
        <dl class="bstats">
          <div class="bstat"><dt>Hiệu lực</dt><dd>{{ c.quota.effective }}</dd></div>
          <div class="bstat"><dt>Tối đa (có dung sai)</dt><dd>{{ c.quota.max_allowed }}</dd></div>
          <div class="bstat"><dt>Còn lại (gốc)</dt><dd>{{ c.quota.remaining_base }}</dd></div>
          <div class="bstat"><dt>Còn lại (có dung sai)</dt><dd>{{ c.quota.remaining_max }}</dd></div>
          <div class="bstat"><dt>Đã dùng dung sai</dt><dd>{{ c.quota.tolerance_used }}</dd></div>
        </dl>
        <UsageMeter :pct="c.quota.usage_pct" :tone="c.tone" :label="`Đã dùng ${c.quota.usage_pct}% hạn mức`" />
        <p class="bnote warn">Đơn gọi hàng vượt mức tối đa (đã gồm dung sai) bị từ chối. Phụ lục tăng hoặc giảm số lượng hiệu lực; không thể giảm xuống dưới số đã gọi.</p>
      </section>

      <section v-else-if="tab === 'calloffs'" role="tabpanel" aria-label="Gọi hàng">
        <BaseDataTable :columns="COLS_CO" :rows="c.call_offs" :row-key="rowName" empty-title="Chưa có đơn gọi hàng">
          <template #cell-qty="{ row }">{{ row['qty'] }}</template>
          <template #cell-delivery_date="{ row }">{{ formatDate(row['delivery_date']) }}</template>
          <template #cell-status="{ row }"><BaseStatusPill :status="(row as ContractCallOff).status" /></template>
        </BaseDataTable>
      </section>

      <section v-else role="tabpanel" aria-label="Phụ lục">
        <form v-if="canWrite" class="bform annex-form" novalidate @submit.prevent="runSim">
          <BaseField label="Số phụ lục *"><input v-model="form.annex_no" autocomplete="off" @input="resetSim" /></BaseField>
          <BaseField label="Điều chỉnh số lượng * (âm = giảm)"><input v-model="form.delta" inputmode="decimal" autocomplete="off" @input="resetSim" /></BaseField>
          <BaseField label="Ngày ký"><input v-model="form.signed_on" type="date" /></BaseField>
          <BaseField label="Nội dung"><input v-model="form.note" autocomplete="off" /></BaseField>
          <p v-if="formError" class="bnote error full" role="alert">{{ formError }}</p>
          <div v-if="sim" class="bnote full" role="status" data-testid="annex-sim">
            Sau phụ lục: hiệu lực <strong>{{ sim.effective }}</strong>, tối đa <strong>{{ sim.max_allowed }}</strong>, còn gọi được <strong>{{ sim.remaining_max }}</strong> ({{ sim.usage_pct }}% đã dùng).
          </div>
          <div class="bfield full actions">
            <button type="submit" class="bbtn" :disabled="busy">Mô phỏng</button>
            <button type="button" class="bbtn primary" :disabled="busy || sim === null" @click="confirm = true">Lưu phụ lục</button>
          </div>
        </form>
        <BaseDataTable :columns="COLS_AN" :rows="c.annexes" :row-key="rowName" empty-title="Chưa có phụ lục">
          <template #cell-delta_qty="{ row }"><BaseStatusPill :label="(Number((row as Annex).delta_qty) > 0 ? '+' : '') + (row as Annex).delta_qty" :tone="Number((row as Annex).delta_qty) > 0 ? 'success' : 'warning'" /></template>
          <template #cell-signed_on="{ row }">{{ formatDate(row['signed_on']) }}</template>
        </BaseDataTable>
      </section>
    </template>
    <BaseConfirmModal :open="confirm" title="Lưu phụ lục" :message="`Ghi phụ lục ${form.annex_no} điều chỉnh ${form.delta} vào hợp đồng? Thao tác đổi hạn mức hiệu lực ngay.`" confirm-label="Lưu phụ lục" :busy="busy" @confirm="save" @cancel="confirm = false" />
  </div>
</template>

<style scoped>
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.annex-form { margin: var(--space-16) 0; }
.full { grid-column: 1 / -1; }
.actions { flex-direction: row; gap: var(--space-8); }
</style>
