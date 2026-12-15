<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { can } from '../../core/access'
import { callMethod } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import { methodPath } from '../../core/docConfig'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import StatusBadge from '../../core/components/StatusBadge.vue'
import { toastError, toastOk } from '../../design-system/toast'

interface ExceptionRow {
  name: string
  exception_type: string
  reference_doctype: string
  reference_name: string
  detail: string
  reason: string
  status: string
  requester: string
  creation: string
}
// Danh sách loại ngoại lệ khớp domain/ticket_types.EXCEPTION_TYPES (server vẫn kiểm lại).
const TYPES = ['Gọi hàng vượt hợp đồng', 'Giá khác hợp đồng', 'Hàng ngoài hợp đồng', 'Hợp đồng hết hạn', 'Hạn dùng không đạt', 'Công nợ quá hạn', 'Sửa hoặc hủy chứng từ đã duyệt', 'Khác'] as const
const DOCS = ['Vita Sales Quotation', 'Vita Purchase Request', 'Vita Sales Order', 'Vita Contract', 'Khác'] as const

const rows = ref<ExceptionRow[]>([])
const scope = ref<'mine' | 'all'>('mine')
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
const form = reactive({ type: '', doc: '', name: '', detail: '', reason: '' })
const canSeeAll = computed(() => session.data !== null && can(session.data, 'mod_approvals', 'approve'))
const m = (fn: string): string => methodPath('mod_approvals', `endpoints.${fn}`)

async function load(): Promise<void> {
  error.value = null
  try {
    rows.value = await callMethod<ExceptionRow[]>(m('list_exceptions'), { scope: scope.value })
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được danh sách ngoại lệ.')
  }
}
async function submit(): Promise<void> {
  if (!form.type || !form.doc || form.name.trim() === '' || form.detail.trim().length < 3 || form.reason.trim().length < 3) {
    toastError('Chọn loại ngoại lệ, chứng từ và nhập đủ chi tiết, lý do (tối thiểu 3 ký tự).')
    return
  }
  busy.value = true
  try {
    await callMethod(m('create_exception'), { exception_type: form.type, reference_doctype: form.doc, reference_name: form.name.trim(), detail: form.detail.trim(), reason: form.reason.trim() })
    toastOk('Đã gửi đề nghị ngoại lệ, chờ cấp duyệt xử lý.')
    form.name = ''
    form.detail = ''
    form.reason = ''
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không gửi được đề nghị ngoại lệ.'))
  } finally {
    busy.value = false
  }
}
function setScope(next: 'mine' | 'all'): void {
  scope.value = next
  void load()
}
onMounted(load)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="exceptions">
    <BasePageHeader eyebrow="Phê duyệt" title="Duyệt ngoại lệ" subtitle="Đề nghị làm khác quy tắc (giá khác hợp đồng, gọi hàng vượt…) cần cấp duyệt đồng ý trước.">
      <template #actions>
        <div v-if="canSeeAll" class="bchips" role="group" aria-label="Phạm vi">
          <button type="button" class="bchip" :aria-pressed="scope === 'mine'" @click="setScope('mine')">Của tôi</button>
          <button type="button" class="bchip" :aria-pressed="scope === 'all'" data-testid="exc-scope-all" @click="setScope('all')">Tất cả</button>
        </div>
      </template>
    </BasePageHeader>
    <h3 class="blabel">Đề nghị ngoại lệ mới</h3>
    <form class="bform" novalidate @submit.prevent="submit">
      <div class="bfield"><label for="ex-type">Loại ngoại lệ</label><select id="ex-type" v-model="form.type" data-testid="exc-type"><option value="" disabled>Chọn loại</option><option v-for="t in TYPES" :key="t" :value="t">{{ t }}</option></select></div>
      <div class="bfield"><label for="ex-doc">Loại chứng từ</label><select id="ex-doc" v-model="form.doc" data-testid="exc-doc"><option value="" disabled>Chọn chứng từ</option><option v-for="d in DOCS" :key="d" :value="d">{{ d }}</option></select></div>
      <div class="bfield full"><label for="ex-name">Mã chứng từ</label><input id="ex-name" v-model="form.name" name="reference_name" autocomplete="off" spellcheck="false" maxlength="140" data-testid="exc-name" /></div>
      <div class="bfield full"><label for="ex-detail">Chi tiết ngoại lệ</label><textarea id="ex-detail" v-model="form.detail" rows="2" data-testid="exc-detail" /></div>
      <div class="bfield full"><label for="ex-reason">Lý do đề nghị</label><textarea id="ex-reason" v-model="form.reason" rows="2" data-testid="exc-reason" /></div>
      <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy" data-testid="exc-submit">Gửi đề nghị</button></div></div>
    </form>
    <h3 class="blabel">Đề nghị đã gửi</h3>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-else-if="rows.length === 0" class="bempty" data-testid="exc-empty">Chưa có đề nghị nào.</p>
    <div v-else class="btable-wrap">
      <table class="btable" data-testid="exc-list">
        <thead><tr><th>Loại</th><th>Chứng từ</th><th>Người đề nghị</th><th>Lý do</th><th>Trạng thái</th></tr></thead>
        <tbody>
          <tr v-for="r in rows" :key="r.name"><td>{{ r.exception_type }}</td><td>{{ r.reference_doctype }} {{ r.reference_name }}</td><td>{{ r.requester }}</td><td>{{ r.reason }}</td><td><StatusBadge :status="r.status" /></td></tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
