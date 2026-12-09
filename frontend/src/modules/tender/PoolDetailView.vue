<script setup lang="ts">
import { computed, reactive, ref, useId } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../../core/access'
import { callMethod, getDoc } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import StatusBadge from '../../core/components/StatusBadge.vue'
import { methodPath } from '../../core/docConfig'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { allocateSharedCost } from './allocation'
import { POOL_REASONS } from './fefo'
import { COMMITMENT_STATUS, PARTICIPANT_TYPES, lockLines, poolTotals, progressPercent, type PoolLine } from './pool'

type Doc = Record<string, unknown>

const route = useRoute()
const uid = useId()
const name = computed(() => String(route.params['name'] ?? ''))
const pool = ref<Doc | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const lines = reactive<PoolLine[]>([{ name: '', participant_type: 'INTERNAL', commitment_status: 'PENDING', qty: '', amount: '' }])
const sharedCost = ref('')
const lockReasons = ref<string[] | null>(null)
const lockedNow = ref(false)
const busy = ref(false)

const canLock = computed(() => session.data !== null && can(session.data, 'mod_tender_moq', 'lock_unlock'))
const isLocked = computed(() => lockedNow.value || pool.value?.['locked'] === 1 || pool.value?.['locked'] === true)
const status = computed(() => (isLocked.value ? 'LOCKED' : 'OPEN_POOL'))
const totals = computed(() => poolTotals(lines))
const moq = computed(() => BigInt(String(pool.value?.['moq_qty'] ?? '0').split('.')[0] || '0'))
const mov = computed(() => BigInt(String(pool.value?.['mov_amount'] ?? '0').split('.')[0] || '0'))
const moqPct = computed(() => progressPercent(totals.value.qty, moq.value))
const movPct = computed(() => progressPercent(totals.value.amount, mov.value))
const allocation = computed(() => (sharedCost.value.trim() === '' ? null : allocateSharedCost(sharedCost.value, lines.map((l) => ({ name: l.name || 'Bên chưa đặt tên', qty: l.qty.trim() === '' ? '0' : l.qty })))))

getDoc<Doc>('Vita Purchase Pool', name.value)
  .then((d) => (pool.value = d))
  .catch((e: unknown) => {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được rổ mua chung.')
  })
  .finally(() => (loading.value = false))

function addLine(): void {
  lines.push({ name: '', participant_type: 'INTERNAL', commitment_status: 'PENDING', qty: '', amount: '' })
}
function removeLine(i: number): void {
  if (lines.length > 1) lines.splice(i, 1)
}

async function lock(): Promise<void> {
  lockReasons.value = null
  if (totals.value.error !== null) {
    error.value = totals.value.error
    return
  }
  error.value = null
  busy.value = true
  try {
    const r = await callMethod<{ locked: boolean; reasons: string[] }>(methodPath('mod_tender_moq', 'tender_moq.lock_pool'), {
      pool: name.value,
      total_qty: String(totals.value.qty),
      total_amount: String(totals.value.amount),
      lines: JSON.stringify(lockLines(lines)),
    })
    lockedNow.value = r.locked
    lockReasons.value = r.locked ? [] : r.reasons
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không khoá được rổ.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="pool-title" data-testid="pool-detail">
    <router-link to="/vita/tender/pools" class="crumb">&larr; Rổ mua chung</router-link>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>
    <p v-else-if="!pool" class="state error" role="alert">{{ error ?? 'Không tìm thấy rổ.' }}</p>
    <template v-else>
      <div class="page-head">
        <h1 id="pool-title">{{ name }}</h1>
        <StatusBadge :status="status" />
        <span class="hint">{{ pool['pool_type'] === 'CO_PURCHASE' ? 'Mua chung với đối tác' : 'Nội bộ' }}</span>
      </div>
      <p v-if="error" class="state error" role="alert" data-testid="pool-error">{{ error }}</p>
      <p v-if="isLocked" class="notice" role="status" data-testid="pool-locked">Rổ đã khoá: không thể thay đổi cam kết.</p>

      <section class="panel" aria-labelledby="prog-h" data-testid="pool-progress">
        <h2 id="prog-h">Tiến độ MOQ và MOV</h2>
        <dl class="fields">
          <div><dt>Pháp nhân nhập khẩu</dt><dd>{{ pool['importer_entity_name'] || '—' }}</dd></div>
          <div><dt>MOQ (số lượng)</dt><dd>{{ totals.qty }} / {{ moq }}</dd></div>
          <div><dt>MOV (giá trị)</dt><dd>{{ formatVnd(String(totals.amount)) }} / {{ formatVnd(String(mov)) }}</dd></div>
        </dl>
        <label :for="`${uid}-moq`">MOQ đạt {{ moqPct }}%</label>
        <progress :id="`${uid}-moq`" max="100" :value="moqPct" data-testid="moq-bar" />
        <label :for="`${uid}-mov`">MOV đạt {{ movPct }}%</label>
        <progress :id="`${uid}-mov`" max="100" :value="movPct" data-testid="mov-bar" />
      </section>

      <section class="panel" aria-labelledby="part-h">
        <h2 id="part-h">Bên tham gia</h2>
        <table class="stack-table" data-testid="pool-lines">
          <caption class="visually-hidden">Cam kết của các bên</caption>
          <thead><tr><th scope="col">Bên</th><th scope="col">Loại</th><th scope="col">Cam kết</th><th scope="col" class="num">Số lượng</th><th scope="col" class="num">Giá trị (VND)</th><th scope="col"><span class="visually-hidden">Xoá</span></th></tr></thead>
          <tbody>
            <tr v-for="(l, i) in lines" :key="i" data-testid="pool-line">
              <td data-label="Bên"><input v-model="l.name" class="cell-input" autocomplete="off" :name="`p-name-${i}`" :aria-label="`Tên bên ${i + 1}`" :disabled="isLocked" /></td>
              <td data-label="Loại">
                <select v-model="l.participant_type" class="cell-input" :name="`p-type-${i}`" :aria-label="`Loại bên ${i + 1}`" :disabled="isLocked">
                  <option v-for="(label, v) in PARTICIPANT_TYPES" :key="v" :value="v">{{ label }}</option>
                </select>
              </td>
              <td data-label="Cam kết">
                <select v-model="l.commitment_status" class="cell-input" :name="`p-status-${i}`" :aria-label="`Cam kết bên ${i + 1}`" :disabled="isLocked">
                  <option v-for="(label, v) in COMMITMENT_STATUS" :key="v" :value="v">{{ label }}</option>
                </select>
              </td>
              <td class="num" data-label="Số lượng"><input v-model="l.qty" class="cell-input" inputmode="numeric" autocomplete="off" :name="`p-qty-${i}`" :aria-label="`Số lượng bên ${i + 1}`" :disabled="isLocked" data-pool-qty /></td>
              <td class="num" data-label="Giá trị (VND)"><input v-model="l.amount" class="cell-input" inputmode="numeric" autocomplete="off" :name="`p-amount-${i}`" :aria-label="`Giá trị bên ${i + 1}`" :disabled="isLocked" data-pool-amount /></td>
              <td><button type="button" class="btn" :disabled="isLocked || lines.length === 1" :aria-label="`Xoá bên ${i + 1}`" @click="removeLine(i)">Xoá</button></td>
            </tr>
          </tbody>
        </table>
        <div class="form-actions">
          <button type="button" class="btn" :disabled="isLocked" data-testid="pool-add" @click="addLine">Thêm bên tham gia</button>
          <button v-if="canLock && !isLocked" type="button" class="btn primary" :disabled="busy" data-testid="pool-lock" @click="lock">Khoá rổ</button>
        </div>
        <p class="hint">Hệ thống chưa lưu danh sách bên tham gia: số liệu nhập ở đây chỉ dùng để kiểm tra điều kiện khoá rổ.</p>
        <div v-if="lockReasons && lockReasons.length > 0" class="state error" role="alert" data-testid="lock-reasons">
          <p>Chưa khoá được rổ:</p>
          <ul><li v-for="r in lockReasons" :key="r">{{ POOL_REASONS[r] ?? r }}</li></ul>
        </div>
      </section>

      <section class="panel" aria-live="polite" aria-labelledby="alloc-h" data-testid="pool-allocation">
        <h2 id="alloc-h">Chia chi phí chung</h2>
        <div class="field">
          <label :for="`${uid}-cost`">Tổng chi phí chung (VND)</label>
          <input :id="`${uid}-cost`" v-model="sharedCost" inputmode="numeric" autocomplete="off" name="shared_cost" data-field="shared_cost" />
        </div>
        <p v-if="typeof allocation === 'string'" class="field-error" role="alert" data-testid="alloc-error">{{ allocation }}</p>
        <table v-else-if="allocation" class="stack-table" data-testid="alloc-table">
          <caption class="visually-hidden">Phân bổ chi phí chung theo số lượng (Largest Remainder)</caption>
          <thead><tr><th scope="col">Bên</th><th scope="col" class="num">Số lượng</th><th scope="col" class="num">Chi phí phân bổ</th></tr></thead>
          <tbody>
            <tr v-for="(a, i) in allocation" :key="i" data-testid="alloc-row"><td data-label="Bên">{{ a.name }}</td><td class="num" data-label="Số lượng">{{ a.qty }}</td><td class="num" data-label="Chi phí phân bổ">{{ formatVnd(a.share) }}</td></tr>
          </tbody>
        </table>
        <p class="hint">Chia theo số lượng cam kết bằng phương pháp Largest Remainder: tổng các phần đúng bằng tổng chi phí, không lệch đồng nào. Tính trên máy này, chưa ghi vào hệ thống.</p>
      </section>
    </template>
  </section>
</template>
