<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { ENTRY_LABEL, ENTRY_STATUS, FREQ_LABEL, PARTNER_STATUS, PARTNER_TONE, maskAccount } from './logic'
import * as api from './ops'
import type { Row } from './ops'

const COLS = [
  { key: 'full_name', label: 'Họ tên' },
  { key: 'mobile', label: 'Điện thoại' },
  { key: 'referral_code', label: 'Mã giới thiệu' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'balance', label: 'Số dư ví', align: 'right' as const },
]
const perm = (a: string): boolean => session.data !== null && can(session.data, 'mod_retail', a)
const status = ref('')
const search = ref('')
const rows = ref<Row[]>([])
const loading = ref(false)
const busy = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await api.listPartners(status.value, search.value.trim())
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách CTV.'))
  } finally {
    loading.value = false
  }
}
watch(status, () => void load())
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load(), 250)
})

// tạo hồ sơ
const createOpen = ref(false)
const form = reactive({ full_name: '', mobile: '' })
const formError = ref('')
async function create(): Promise<void> {
  formError.value = ''
  busy.value = true
  try {
    const r = await api.createPartner(form.full_name, form.mobile)
    toastOk(`Đã tạo hồ sơ, mã giới thiệu ${String(r['referral_code'])}`)
    createOpen.value = false
    form.full_name = form.mobile = ''
    await load()
  } catch (e) {
    formError.value = describeError(e, 'Không tạo được hồ sơ.')
  } finally {
    busy.value = false
  }
}

// chi tiết
const detail = ref<Row | null>(null)
const edit = reactive({ bank_name: '', bank_account_no: '', bank_account_holder: '', tax_id: '', payout_frequency: 'WEEKLY', pit_request: false, tax_commit_year: '', tax_commit_limit: '' })
const reason = ref('')
async function open(name: string): Promise<void> {
  try {
    const p = await api.getPartner(name)
    detail.value = p
    Object.assign(edit, {
      bank_name: p['bank_name'] ?? '', bank_account_no: p['bank_account_no'] ?? '', bank_account_holder: p['bank_account_holder'] ?? '', tax_id: p['tax_id'] ?? '',
      payout_frequency: p['payout_frequency'] ?? 'WEEKLY', pit_request: Boolean(p['pit_request']), tax_commit_year: p['tax_commit_year'] ? String(p['tax_commit_year']) : '', tax_commit_limit: p['tax_commit_limit'] ? String(p['tax_commit_limit']) : '',
    })
  } catch (e) {
    toastError(describeError(e, 'Không mở được hồ sơ.'))
  }
}
async function act(action: string): Promise<void> {
  busy.value = true
  try {
    await api.partnerAction(String(detail.value?.['name']), action, reason.value)
    toastOk('Đã cập nhật trạng thái')
    reason.value = ''
    await load()
    await open(String(detail.value?.['name']))
  } catch (e) {
    toastError(describeError(e, 'Không thực hiện được.'))
  } finally {
    busy.value = false
  }
}
async function save(): Promise<void> {
  busy.value = true
  try {
    const f: Record<string, unknown> = { ...edit, pit_request: edit.pit_request ? 1 : 0, tax_commit_year: Number(edit.tax_commit_year || 0), tax_commit_limit: edit.tax_commit_limit || '0' }
    if (String(edit.bank_account_no).includes('•') || String(edit.bank_account_no).includes('*')) delete f['bank_account_no'] // số đã che: không ghi đè
    await api.updatePartner(String(detail.value?.['name']), f)
    toastOk('Đã lưu hồ sơ')
    await open(String(detail.value?.['name']))
  } catch (e) {
    toastError(describeError(e, 'Không lưu được hồ sơ.'))
  } finally {
    busy.value = false
  }
}
const d = computed(() => detail.value ?? {})
const wallet = computed(() => (d.value['wallet'] ?? {}) as Row)
const st = computed(() => String(d.value['status'] ?? ''))

if (perm('create')) usePageAction({ label: 'Thêm CTV', run: () => (createOpen.value = true) })
onMounted(() => void load())
</script>

<template>
  <div class="bpage" data-testid="partners">
    <BasePageHeader title="Cộng tác viên" subtitle="Hồ sơ CTV, duyệt, ví hoa hồng. Chi hoa hồng theo lô ở mục Lô chi hoa hồng." />
    <router-link v-if="perm('approve')" class="bbtn" to="/vita/retail/payouts">Lô chi hoa hồng</router-link>
    <BaseFilterBar v-model:search="search" placeholder="Tìm tên, điện thoại, mã giới thiệu…">
      <div class="bchips" role="group" aria-label="Trạng thái hồ sơ">
        <button type="button" class="bchip" :aria-pressed="status === ''" @click="status = ''">Tất cả</button>
        <button v-for="(v, k) in PARTNER_STATUS" :key="k" type="button" class="bchip" :aria-pressed="status === k" @click="status = String(k)">{{ v }}</button>
      </div>
      <template #end><span class="hint">{{ rows.length }} hồ sơ</span></template>
    </BaseFilterBar>
    <BaseDataTable :columns="COLS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="loading" clickable empty-title="Chưa có cộng tác viên" @row-click="(r: Row) => open(String(r['name']))">
      <template #cell-status="{ row }"><BaseStatusPill :label="PARTNER_STATUS[String(row['status'])] ?? ''" :tone="PARTNER_TONE[String(row['status'])] ?? 'neutral'" /></template>
      <template #cell-balance="{ row }">{{ formatVnd(String(row['balance'])) }}</template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="createOpen" title="Thêm cộng tác viên" @close="createOpen = false">
      <form id="partner-form" class="bform" novalidate @submit.prevent="create">
        <div class="bfield full"><label for="p-n">Họ tên *</label><input id="p-n" v-model="form.full_name" data-field="full_name" /></div>
        <div class="bfield full"><label for="p-m">Điện thoại *</label><input id="p-m" v-model="form.mobile" inputmode="tel" data-field="mobile" /></div>
        <p class="hint full">Hồ sơ mới ở trạng thái chờ duyệt; người duyệt phải khác người tạo.</p>
        <p v-if="formError" class="notice" role="alert" data-testid="partner-error">{{ formError }}</p>
      </form>
      <template #footer><button type="submit" form="partner-form" class="bbtn primary" :disabled="busy">Tạo hồ sơ</button></template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="detail !== null" :title="String(d['full_name'] ?? 'Cộng tác viên')" @close="detail = null">
      <div v-if="detail" data-testid="partner-detail">
        <p><BaseStatusPill :label="PARTNER_STATUS[st] ?? st" :tone="PARTNER_TONE[st] ?? 'neutral'" /> {{ d['mobile'] }} · mã <strong>{{ d['referral_code'] }}</strong><span v-if="d['referred_by']"> · giới thiệu bởi {{ d['referred_by'] }}</span></p>
        <div v-if="perm('approve')" style="display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px">
          <template v-if="st === 'PENDING'">
            <button type="button" class="bbtn primary" :disabled="busy" data-testid="partner-approve" @click="act('approve')">Duyệt</button>
            <input v-model="reason" placeholder="Lý do từ chối" aria-label="Lý do từ chối" data-field="reject-reason" />
            <button type="button" class="bbtn danger" :disabled="busy" data-testid="partner-reject" @click="act('reject')">Từ chối</button>
          </template>
          <button v-if="st === 'ACTIVE'" type="button" class="bbtn danger" :disabled="busy" data-testid="partner-lock" @click="act('lock')">Khóa</button>
          <button v-if="st === 'LOCKED'" type="button" class="bbtn" :disabled="busy" @click="act('unlock')">Mở khóa</button>
        </div>
        <p v-if="d['reject_reason']" class="notice">Lý do từ chối: {{ d['reject_reason'] }}</p>
        <h3>Ví hoa hồng</h3>
        <p data-testid="wallet-summary">Giữ lại {{ formatVnd(String(wallet['held'])) }} · Chờ chi {{ formatVnd(String(wallet['pending'])) }} · Đã gom lô {{ formatVnd(String(wallet['batched'])) }} · Đã chi {{ formatVnd(String(wallet['paid'])) }}</p>
        <table class="stack-table">
          <thead><tr><th>Ngày</th><th>Loại</th><th>Đơn</th><th>Trạng thái</th><th class="num">Số tiền</th></tr></thead>
          <tbody>
            <tr v-for="e in ((wallet['entries'] ?? []) as Row[])" :key="String(e['name'])"><td>{{ e['posting_date'] }}</td><td>{{ ENTRY_LABEL[String(e['role'])] ?? e['role'] }}</td><td>{{ e['ref_name'] || '—' }}</td><td>{{ ENTRY_STATUS[String(e['status'])] ?? e['status'] }}</td><td class="num">{{ formatVnd(String(e['amount'])) }}</td></tr>
            <tr v-if="!((wallet['entries'] ?? []) as Row[]).length"><td colspan="5" class="hint">Chưa có dòng hoa hồng.</td></tr>
          </tbody>
        </table>
        <h3>Hồ sơ chi trả và thuế TNCN</h3>
        <form v-if="perm('write')" class="bform" @submit.prevent="save">
          <div class="bfield"><label for="b-bn">Ngân hàng</label><input id="b-bn" v-model="edit.bank_name" /></div>
          <div class="bfield"><label for="b-no">Số tài khoản ({{ maskAccount(String(d["bank_account_no"] ?? "")) }})</label><input id="b-no" v-model="edit.bank_account_no" inputmode="numeric" autocomplete="off" /></div>
          <div class="bfield"><label for="b-h">Chủ tài khoản</label><input id="b-h" v-model="edit.bank_account_holder" /></div>
          <div class="bfield"><label for="b-t">Mã số thuế</label><input id="b-t" v-model="edit.tax_id" /></div>
          <div class="bfield"><label for="b-f">Kỳ chi</label><select id="b-f" v-model="edit.payout_frequency"><option v-for="(v, k) in FREQ_LABEL" :key="k" :value="k">{{ v }}</option></select></div>
          <div class="bfield"><label for="b-cy">Cam kết mẫu 08: năm</label><input id="b-cy" v-model="edit.tax_commit_year" inputmode="numeric" /></div>
          <div class="bfield"><label for="b-cl">Hạn mức thu nhập cam kết (VND)</label><input id="b-cl" v-model="edit.tax_commit_limit" inputmode="numeric" /></div>
          <label class="full"><input v-model="edit.pit_request" type="checkbox" /> Cá nhân yêu cầu khấu trừ thuế dưới ngưỡng</label>
          <button type="submit" class="bbtn primary" :disabled="busy" data-testid="partner-save">Lưu hồ sơ</button>
        </form>
      </div>
    </BaseSlideOverDrawer>
  </div>
</template>
