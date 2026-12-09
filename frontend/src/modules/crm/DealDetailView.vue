<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import NotesThread from '../../core/components/NotesThread.vue'
import SeenChip from '../../core/components/SeenChip.vue'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { moveDeal } from './api'
import { needsLostReason } from './logic'
import { getDeal, reopenDeal, softDelete } from './wapi'
import type { DealDetail } from './wtypes'

const route = useRoute()
const router = useRouter()
const name = computed(() => String(route.params['name'] ?? ''))
const data = ref<DealDetail | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
const target = ref('')
const reason = ref('')
const stageOpen = ref(false)
const deleteOpen = ref(false)
const deleteReason = ref('')

const d = computed(() => data.value?.deal ?? {})
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_crm', 'write'))
const canDelete = computed(() => session.data !== null && can(session.data, 'mod_crm', 'delete'))
const tone = computed(() => (d.value['status'] === 'Won' ? 'success' : d.value['status'] === 'Lost' ? 'danger' : 'info'))

async function load(): Promise<void> {
  try {
    data.value = await getDeal(name.value)
    error.value = null
  } catch (e) {
    error.value = describeError(e, 'Không tải được deal.')
  }
}

function startMove(to: string): void {
  target.value = to
  reason.value = ''
  stageOpen.value = true
}

async function confirmMove(): Promise<void> {
  busy.value = true
  try {
    await moveDeal(name.value, target.value, reason.value.trim())
    toastOk(`Đã chuyển sang ${target.value}`)
    stageOpen.value = false
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không chuyển được bước.'))
  } finally {
    busy.value = false
  }
}

async function doReopen(): Promise<void> {
  busy.value = true
  try {
    await reopenDeal(name.value)
    toastOk('Đã mở lại deal')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không mở lại được deal.'))
  } finally {
    busy.value = false
  }
}

async function doDelete(): Promise<void> {
  busy.value = true
  try {
    await softDelete('deal', name.value, deleteReason.value)
    toastOk('Đã chuyển deal vào thùng rác')
    void router.push('/vita/crm')
  } catch (e) {
    toastError(describeError(e, 'Không xoá được deal.'))
  } finally {
    busy.value = false
    deleteOpen.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Chi tiết deal" :subtitle="d['title'] ?? ''">
      <template #actions>
        <button v-if="canDelete && d['status'] !== 'Won'" type="button" class="bbtn danger" @click="deleteOpen = true">Xoá deal</button>
      </template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-else-if="data === null" class="hint" role="status">Đang tải…</p>
    <template v-else>
      <dl class="bstats">
        <div class="bstat"><dt>Giá trị</dt><dd>{{ formatVnd(d['amount']) }}</dd></div>
        <div class="bstat"><dt>Xác suất</dt><dd>{{ d['probability'] }}%</dd></div>
        <div class="bstat"><dt>Bước hiện tại</dt><dd style="font-size: var(--font-size-16)">{{ d['stage'] }}</dd></div>
        <div class="bstat"><dt>Trạng thái</dt><dd style="font-size: var(--font-size-16)"><BaseStatusPill :label="d['status'] ?? ''" :tone="tone" /></dd></div>
      </dl>
      <p class="hint">
        Khách <router-link :to="`/vita/crm/customers/${encodeURIComponent(d['customer'] ?? '')}`">{{ d['customer'] }}</router-link> · luồng {{ d['pipeline'] }} · phụ trách {{ d['sales_person'] }}
        <template v-if="data.sla.max_days !== null"> · ở bước {{ data.sla.days_in_stage }}/{{ data.sla.max_days }} ngày{{ data.sla.overdue ? `, quá hạn ${data.sla.days_over} ngày` : '' }}</template>
      </p>
      <SeenChip ref-doctype="Vita Deal" :ref-name="name" />
      <p v-if="d['lost_reason']" class="bnote">Lý do thua: {{ d['lost_reason'] }}</p>

      <div v-if="canWrite && d['status'] !== 'Open'" class="bchips"><button type="button" class="bchip" :disabled="busy" @click="doReopen">Mở lại deal</button></div>
      <div v-if="canWrite && data.reachable.length > 0" class="bchips" role="group" aria-label="Chuyển bước">
        <button v-for="s in data.reachable" :key="s" type="button" class="bchip" @click="startMove(s)">Chuyển tới {{ s }}</button>
      </div>

      <h3 class="blabel">Sản phẩm</h3>
      <div class="btable-wrap">
        <table class="btable">
          <thead><tr><th>Mã hàng</th><th class="num">Số lượng</th><th class="num">Đơn giá</th><th class="num">Thành tiền</th></tr></thead>
          <tbody>
            <tr v-for="(l, i) in data.lines" :key="i"><td>{{ l.item }}</td><td class="num">{{ l.qty }}</td><td class="num">{{ formatVnd(l.rate) }}</td><td class="num">{{ formatVnd(l.amount) }}</td></tr>
            <tr v-if="data.lines.length === 0"><td colspan="4" class="hint">Deal chưa có dòng sản phẩm, giá trị nhập tay.</td></tr>
          </tbody>
        </table>
      </div>

      <NotesThread ref-doctype="Vita Deal" :ref-name="name" />

      <template v-if="data.tenders.length > 0">
        <h3 class="blabel">Gói thầu liên quan</h3>
        <ul>
          <li v-for="t in data.tenders" :key="t.name"><router-link :to="`/vita/tender/${encodeURIComponent(t.name)}`">{{ t.tender_name }}</router-link> <BaseStatusPill :status="t.status" /></li>
        </ul>
      </template>
    </template>

    <BaseSlideOverDrawer :open="stageOpen" :title="`Chuyển sang ${target}`" @close="stageOpen = false">
      <p>Xác nhận chuyển deal <strong>{{ d['title'] }}</strong> từ {{ d['stage'] }} sang <strong>{{ target }}</strong>.</p>
      <div v-if="needsLostReason(target)" class="bfield full"><label for="mv-reason">Lý do thua (bắt buộc)</label><textarea id="mv-reason" v-model="reason" rows="3" /></div>
      <template #footer>
        <button type="button" class="bbtn" @click="stageOpen = false">Hủy</button>
        <button type="button" class="bbtn primary" :disabled="busy || (needsLostReason(target) && reason.trim() === '')" @click="confirmMove">Xác nhận</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="deleteOpen" title="Xoá deal" @close="deleteOpen = false">
      <div class="bfield full"><label for="dd-reason">Lý do xoá (bắt buộc)</label><textarea id="dd-reason" v-model="deleteReason" rows="3" /></div>
      <p class="hint">Deal vào thùng rác CRM và có thể khôi phục. Deal đã thắng không xoá được.</p>
      <template #footer>
        <button type="button" class="bbtn" @click="deleteOpen = false">Hủy</button>
        <button type="button" class="bbtn danger" :disabled="busy || deleteReason.trim().length < 3" @click="doDelete">Chuyển vào thùng rác</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>
