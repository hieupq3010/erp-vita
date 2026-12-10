<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { runAction } from '../../core/useAsync'
import BaseField from '../../design-system/BaseField.vue'
import BaseKanbanBoard, { type KanbanColumn, type KanbanMove } from '../../design-system/BaseKanbanBoard.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { toastOk } from '../../design-system/toast'
import { usePromiseGate } from '../../design-system/usePromiseGate'
import { loadBoard, moveTender } from './api'
import { SLA_LABEL, canDrag, canDropOn, defaultStatus, deadlineTone, needsResult, statusChoices } from './logic'
import { createPackage } from './packageApi'
import { emptyFields, fieldsPayload, validateFields } from './packageLogic'
import type { Board, BoardKind, BoardQuery, ColumnKey, KetQua, SlaBucket, TenderCard } from './types'

interface KCard extends TenderCard {
  col: ColumnKey
}

const KINDS: readonly { key: BoardKind; label: string }[] = [
  { key: 'tat_ca', label: 'Tất cả' },
  { key: 'dang_theo', label: 'Đang theo' },
  { key: 'cho_ket_qua', label: 'Chờ kết quả' },
  { key: 'cua_toi', label: 'Của tôi' },
]

const router = useRouter()
const query = reactive<BoardQuery>({ kind: 'dang_theo', search: '', hospital: '', sla: '', owner: '' })
const board = ref<Board | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref(false)
const resultGate = usePromiseGate<{ kq: KetQua; status: string }>()
const ketQua = ref<KetQua>('thang')
const trangThai = ref('')
const creating = ref(false)
const form = reactive(emptyFields())
const formError = ref<string | null>(null)
const busy = ref(false)

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_tender_kanban', 'write'))
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_tender_kanban', 'create'))
const choices = computed(() => statusChoices(ketQua.value))
const columns = computed<KanbanColumn[]>(() => (board.value?.columns ?? []).map((c) => ({ key: c.key, label: c.label })))
const cards = computed<KCard[]>(() => (board.value?.columns ?? []).flatMap((c) => c.cards.map((card) => ({ ...card, col: c.key }))))

async function load(silent = false): Promise<void> {
  if (!silent) loading.value = true
  error.value = null
  try {
    board.value = await loadBoard(query)
  } catch (e) {
    forbidden.value = isForbidden(e)
    error.value = forbidden.value ? 'Bạn không có quyền xem kanban gói thầu.' : describeError(e, 'Không tải được kanban gói thầu.')
  } finally {
    loading.value = false
  }
}

/** Kéo thả: optimistic ở BaseKanbanBoard; server từ chối (RBAC/guard giai đoạn) thì ném lỗi để thẻ hoàn tác + toast lý do. */
async function onMove(m: KanbanMove<KCard>): Promise<boolean> {
  const column = m.to as ColumnKey
  let kq: KetQua | '' = ''
  let status = ''
  if (needsResult(column)) {
    ketQua.value = 'thang'
    trangThai.value = defaultStatus('thang')
    const r = await resultGate.ask()
    if (r === null) return false
    kq = r.kq
    status = r.status
  }
  await moveTender(m.card.name, column, kq, status)
  toastOk(`Đã chuyển "${m.card.tender_name}"`)
  await load(true)
  return true
}

function confirmResult(): void {
  resultGate.answer({ kq: ketQua.value, status: trangThai.value })
}

function openCreate(): void {
  Object.assign(form, emptyFields())
  formError.value = null
  creating.value = true
}

async function submitCreate(): Promise<void> {
  formError.value = validateFields(form)
  if (formError.value !== null) return
  busy.value = true
  let name = ''
  const ok = await runAction(
    async () => {
      const r = await createPackage({ ...emptyFields(), ...fieldsPayload(form) })
      name = r.name
    },
    (m) => (formError.value = m),
    'Không tạo được gói thầu.',
  )
  busy.value = false
  if (ok) {
    creating.value = false
    toastOk('Đã tạo gói thầu')
    void router.push(`/vita/tender/kanban/${name}`)
  }
}

onMounted(() => void load())
</script>

<template>
  <ForbiddenView v-if="forbidden" />
  <div v-else class="bpage wide" data-testid="tender-kanban">
    <BasePageHeader eyebrow="Thầu" title="Kanban gói thầu" subtitle="Kéo thẻ sang cột khác để đổi giai đoạn; thay đổi được lưu ngay vào hệ thống">
      <template #actions><button v-if="canCreate" type="button" class="bbtn primary" @click="openCreate">Tạo gói thầu</button></template>
    </BasePageHeader>

    <form class="bfilter" @submit.prevent="load()">
      <div class="bchips" role="group" aria-label="Bộ lọc nhanh">
        <button v-for="k in KINDS" :key="k.key" type="button" class="bchip" :aria-pressed="query.kind === k.key" @click="((query.kind = k.key), load())">{{ k.label }}</button>
      </div>
      <input v-model="query.search" type="search" placeholder="Tìm gói thầu" aria-label="Tìm kiếm" />
      <input v-model="query.hospital" type="text" placeholder="Bệnh viện" aria-label="Bệnh viện" />
      <input v-model="query.owner" type="text" placeholder="Phụ trách" aria-label="Phụ trách" />
      <select v-model="query.sla" aria-label="SLA hạn đóng thầu" @change="load()">
        <option value="">Mọi hạn đóng thầu</option>
        <option v-for="(label, k) in SLA_LABEL" :key="k" :value="k as SlaBucket">{{ label }}</option>
      </select>
      <button type="submit" class="bbtn">Lọc</button>
    </form>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load()">Thử lại</button></p>
    <p v-if="loading" class="bnote" aria-busy="true">Đang tải…</p>
    <BaseKanbanBoard
      v-else-if="board"
      :columns="columns"
      :cards="cards"
      :card-key="(c: KCard) => c.name"
      :column-of="(c: KCard) => c.col"
      :can-drag="(c: KCard) => canDrag(c, canWrite)"
      :can-drop="(c: KCard, to: string) => canDropOn(c, to as ColumnKey, canWrite)"
      label="Gói thầu theo giai đoạn"
      empty-text="Không có gói thầu"
      :on-move="onMove"
      @open="(c: KCard) => router.push(`/vita/tender/kanban/${c.name}`)"
    >
      <template #card="{ card }">
        <strong>{{ card.tender_name }}</strong>
        <span class="meta">{{ card.customer }}<template v-if="card.notice_no"> - {{ card.notice_no }}</template></span>
        <span v-if="card.deadline.kind !== 'none' && card.deadline.kind !== 'hidden'" class="deadline" :data-tone="deadlineTone(card.deadline.kind)">
          {{ card.deadline.text }}<span v-if="card.bid_close" class="visually-hidden"> (hạn đóng {{ formatDate(card.bid_close) }})</span>
        </span>
        <span v-if="card.bid_value !== null" class="meta">{{ formatVnd(card.bid_value) }}</span>
        <span v-else-if="card.restricted" class="meta">Chỉ xem rút gọn</span>
      </template>
    </BaseKanbanBoard>

    <BaseSlideOverDrawer :open="resultGate.isOpen.value" title="Kết quả gói thầu" @close="resultGate.answer(null)">
      <form class="bform" @submit.prevent="confirmResult">
        <fieldset class="full">
          <legend class="meta">Kết quả</legend>
          <label class="bcheck"><input v-model="ketQua" type="radio" value="thang" @change="trangThai = defaultStatus('thang')" /> Thắng thầu</label>
          <label class="bcheck"><input v-model="ketQua" type="radio" value="thua" @change="trangThai = defaultStatus('thua')" /> Không trúng thầu</label>
        </fieldset>
        <BaseField label="Trạng thái" full>
          <select v-model="trangThai"><option v-for="s in choices" :key="s" :value="s">{{ s }}</option></select>
        </BaseField>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="resultGate.answer(null)">Hủy</button>
        <button type="button" class="bbtn primary" @click="confirmResult">Xác nhận</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="creating" title="Tạo gói thầu" @close="creating = false">
      <form class="bform" novalidate @submit.prevent="submitCreate">
        <BaseField label="Tên gói thầu *" full><input v-model="form.tender_name" autocomplete="off" /></BaseField>
        <BaseField label="Đơn vị mời thầu (bệnh viện) *" full><input v-model="form.customer" autocomplete="off" /></BaseField>
        <BaseField label="Số thông báo mời thầu"><input v-model="form.notice_no" autocomplete="off" /></BaseField>
        <BaseField label="Hạn đóng thầu"><input v-model="form.bid_close" type="date" /></BaseField>
        <BaseField label="Giá trị gói thầu (đồng)"><input v-model="form.bid_value" inputmode="numeric" autocomplete="off" /></BaseField>
        <BaseField label="Bảo lãnh dự thầu (đồng)"><input v-model="form.guarantee_amount" inputmode="numeric" autocomplete="off" /></BaseField>
        <BaseField label="Ngân hàng bảo lãnh" full><input v-model="form.guarantee_bank" autocomplete="off" /></BaseField>
        <p v-if="formError" class="bnote error full" role="alert">{{ formError }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="creating = false">Hủy</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="submitCreate">Tạo gói thầu</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.wide { max-width: none; }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.full { grid-column: 1 / -1; }
.deadline[data-tone='late'] { color: var(--color-semantic-danger-text); }
.deadline[data-tone='warn'] { color: var(--color-text-strong); font-weight: var(--font-weight-bold); }
.deadline[data-tone='ok'] { color: var(--color-semantic-success-text); }
fieldset { border: 0; padding: 0; margin: 0; }
</style>
