<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { newRequestId } from '../../core/requestId'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { jobAction } from './api'
import type { JobAction } from './types'
import { finishJob, jobDetail, postIssueLines, setShipping } from './wmsApi'
import { STAGE_TONE, deadlineTone, expiryTone, lineLotText, qtyText } from './wmsLogic'
import { parsePositiveQty, toScaled } from './logic'

const route = useRoute()
const router = useRouter()
const name = String(route.params['name'] ?? '')
const load = useAsync(() => jobDetail(name), 'Không tải được việc kho.')
const job = computed(() => load.data.value)
const busy = ref(false)
const panel = ref<'' | 'ship' | 'done' | 'fail'>('')
const confirmCancel = ref(false)
const form = reactive({ carrier: '', tracking: '', fee: '0', payer: '', cash: '0', photo: '', reason: '' })
const pickRequest = newRequestId()

const LABEL: Readonly<Record<JobAction, string>> = {
  pick_done: 'Soạn xong',
  ship: 'Giao cho vận chuyển',
  resend: 'Gửi lại',
  delivered: 'Xác nhận đã giao',
  delivery_failed: 'Báo giao lỗi',
  cancel: 'Hủy việc',
}

async function exec(fn: () => Promise<unknown>, ok: string): Promise<boolean> {
  busy.value = true
  const done = await runAction(fn, toastError)
  busy.value = false
  if (done) {
    toastOk(ok)
    panel.value = ''
    await load.reload()
  }
  return done
}

function run(a: JobAction): void {
  const j = job.value
  if (!j) return
  if (a === 'ship') {
    form.carrier = j.carrier
    form.tracking = j.tracking
    form.fee = j.ship_fee
    form.payer = j.fee_payer
    panel.value = 'ship'
  } else if (a === 'delivered') {
    form.cash = j.cod_amount
    panel.value = 'done'
  } else if (a === 'delivery_failed') panel.value = 'fail'
  else if (a === 'cancel') confirmCancel.value = true
  else if (a === 'pick_done') {
    const lines = j.lines.map((l) => ({ item: l.item, qty: l.qty, lot: l.lot }))
    void exec(() => postIssueLines(j.warehouse, lines, pickRequest, j.name), 'Đã soạn xong, tồn kho đã trừ')
  } else void exec(() => jobAction(j.name, a), 'Đã gửi lại')
}

const feeOk = computed(() => toScaled(form.fee) !== null)
const cashOk = computed(() => toScaled(form.cash) !== null)

function submitShip(): void {
  const j = job.value
  if (!j || !feeOk.value) return toastError('Phí vận chuyển không hợp lệ')
  void exec(async () => {
    await setShipping(j.name, form.carrier, form.tracking, parsePositiveQty(form.fee) ?? '0', form.payer)
    if (j.stage !== 'Đang giao') await jobAction(j.name, 'ship')
  }, 'Đã chuyển sang Đang giao')
}
function submitDone(): void {
  const j = job.value
  if (!j || !cashOk.value) return toastError('Số tiền thu không hợp lệ')
  void exec(() => finishJob(j.name, 'delivered', { cash: parsePositiveQty(form.cash) ?? '0', photo: form.photo.trim() }), 'Đã xác nhận giao hàng')
}
function submitFail(): void {
  const j = job.value
  if (!j) return
  if (form.reason.trim() === '') return toastError('Cần nhập lý do giao lỗi')
  void exec(() => finishJob(j.name, 'delivery_failed', { reason: form.reason.trim(), photo: form.photo.trim() }), 'Đã báo giao lỗi')
}
function cancelJob(): void {
  const j = job.value
  confirmCancel.value = false
  if (j) void exec(() => jobAction(j.name, 'cancel'), 'Đã hủy việc')
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="wms-job-detail">
    <BasePageHeader eyebrow="Việc kho" :title="job ? job.job_id : name" :subtitle="job ? `Đơn ${job.order_ref || '—'} · ${job.owner || 'Chưa gán chủ hàng'}` : ''">
    </BasePageHeader>
    <p><button type="button" class="bbtn" @click="router.push('/vita/inventory-ops/jobs')">Về danh sách việc</button></p>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-else-if="job">
      <dl class="bstats">
        <div class="bstat"><dt>Bước</dt><dd><BaseStatusPill :label="job.stage" :tone="STAGE_TONE[job.stage]" /></dd></div>
        <div class="bstat"><dt>Cách giao</dt><dd class="txt">{{ job.ship_method }}</dd></div>
        <div class="bstat"><dt>Kho</dt><dd class="txt">{{ job.warehouse || '—' }}</dd></div>
        <div class="bstat"><dt>Thu hộ</dt><dd class="txt">{{ formatVnd(job.cod_amount) }}</dd></div>
      </dl>
      <p v-if="job.stage === 'Chờ gửi'" class="bnote error" role="alert">Chưa gửi được sang chủ hàng. Bấm Gửi lại trước khi báo giao.</p>

      <h2 class="sec">Hàng cần xuất</h2>
      <div class="btable-wrap">
        <table class="btable">
          <thead><tr><th scope="col">Mặt hàng</th><th scope="col" class="num">Số lượng</th><th scope="col">Lô (FEFO gợi ý)</th><th scope="col">Hạn giao</th></tr></thead>
          <tbody>
            <tr v-for="(l, i) in job.lines" :key="i">
              <td>{{ l.item }}</td>
              <td class="num">{{ qtyText(l.qty) }}</td>
              <td>
                {{ lineLotText(l.lot, l.hint?.picks ?? []) }}
                <template v-for="p in l.hint?.picks ?? []" :key="p.lot"><BaseStatusPill :label="expiryTone(p.band).label" :tone="expiryTone(p.band).tone" /> </template>
                <span v-if="l.hint && l.hint.shortage !== '0'" class="bnote error inl">Thiếu {{ qtyText(l.hint.shortage) }}</span>
              </td>
              <td>{{ l.deadline ? formatDate(l.deadline) : '—' }} <BaseStatusPill v-if="deadlineTone(l.deadline_band)" :label="deadlineTone(l.deadline_band)?.label ?? ''" :tone="deadlineTone(l.deadline_band)?.tone ?? 'neutral'" /></td>
            </tr>
          </tbody>
        </table>
      </div>

      <h2 class="sec">Người nhận</h2>
      <p v-if="job.pii_purged" class="bnote">Thông tin người nhận đã xóa sau 30 ngày theo chính sách.</p>
      <p v-else>
        <strong>{{ job.recipient || '—' }}</strong><br />
        {{ job.address || '—' }}<br />
        <a v-if="job.phone" class="bbtn" :href="`tel:${job.phone}`">Gọi {{ job.phone }}</a>
      </p>
      <p v-if="job.carrier || job.tracking" class="meta">Vận chuyển: {{ job.carrier || '—' }} · Vận đơn {{ job.tracking || '—' }} · Phí {{ formatVnd(job.ship_fee) }} ({{ job.fee_payer || 'chưa chọn người trả' }})</p>
      <p v-if="job.stage === 'Hoàn tất'" class="meta">Đã giao {{ formatDate(job.delivered_on) }} · Thu {{ formatVnd(job.cash_collected) }}<template v-if="job.photo"> · Ảnh {{ job.photo }}</template></p>
      <p v-if="job.fail_reason" class="bnote error">Giao lỗi: {{ job.fail_reason }}</p>

      <div class="bar" role="toolbar" aria-label="Thao tác việc kho">
        <button v-for="a in job.actions" :key="a" type="button" class="bbtn" :class="{ primary: a === 'pick_done' || a === 'delivered', danger: a === 'cancel' }" :disabled="busy" @click="run(a)">{{ LABEL[a] }}</button>
      </div>
    </template>

    <BaseSlideOverDrawer :open="panel === 'ship'" title="Giao cho vận chuyển" @close="panel = ''">
      <form class="bform" @submit.prevent="submitShip">
        <div class="bfield"><label for="s-car">Hãng vận chuyển</label><input id="s-car" v-model="form.carrier" /></div>
        <div class="bfield"><label for="s-trk">Mã vận đơn</label><input id="s-trk" v-model="form.tracking" /></div>
        <div class="bfield"><label for="s-fee">Phí (VND)</label><input id="s-fee" v-model="form.fee" inputmode="decimal" /></div>
        <div class="bfield">
          <label for="s-pay">Ai trả phí</label>
          <select id="s-pay" v-model="form.payer"><option value="">Chưa chọn</option><option>Khách</option><option>Chủ hàng</option><option>Thủ kho ứng</option></select>
        </div>
        <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy">Xác nhận giao cho vận chuyển</button></div>
      </form>
    </BaseSlideOverDrawer>
    <BaseSlideOverDrawer :open="panel === 'done'" title="Xác nhận đã giao" @close="panel = ''">
      <form class="bform" @submit.prevent="submitDone">
        <div class="bfield"><label for="d-cash">Tiền thu (VND)</label><input id="d-cash" v-model="form.cash" inputmode="decimal" /></div>
        <div class="bfield"><label for="d-ph">Tên tệp ảnh giao</label><input id="d-ph" v-model="form.photo" /></div>
        <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy">Xác nhận đã giao</button></div>
      </form>
    </BaseSlideOverDrawer>
    <BaseSlideOverDrawer :open="panel === 'fail'" title="Báo giao lỗi" @close="panel = ''">
      <form class="bform" @submit.prevent="submitFail">
        <div class="bfield full"><label for="f-rs">Lý do giao lỗi *</label><textarea id="f-rs" v-model="form.reason" rows="3" /></div>
        <div class="bfield full"><label for="f-ph">Tên tệp ảnh</label><input id="f-ph" v-model="form.photo" /></div>
        <div class="bfield full"><button type="submit" class="bbtn danger" :disabled="busy">Báo giao lỗi</button></div>
      </form>
    </BaseSlideOverDrawer>
    <BaseConfirmModal :open="confirmCancel" title="Hủy việc kho" message="Hủy việc này? Việc đã hủy không soạn hay giao được nữa." confirm-label="Hủy việc" danger :busy="busy" @confirm="cancelJob" @cancel="confirmCancel = false" />
  </div>
</template>

<style scoped>
.sec { font-size: var(--font-size-16); margin: var(--space-16) 0 var(--space-8); }
.txt { font-size: var(--font-size-16); }
.meta { color: var(--color-text-muted); font-size: var(--font-size-13); }
.inl { display: inline-block; margin: 0 0 0 var(--space-8); }
.bar { position: sticky; bottom: 0; display: flex; flex-wrap: wrap; gap: var(--space-8); padding: var(--space-12) 0; background: var(--v-bg-page); border-top: 1px solid var(--color-border-subtle); margin-top: var(--space-16); }
@media (max-width: 768px) { .bar .bbtn { flex: 1 1 100%; } }
</style>
