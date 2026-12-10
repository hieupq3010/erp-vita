<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { describeError } from '../../core/apiError'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { deleteSegment, listSegments, previewSegment, saveSegment, SEGMENT_FIELDS, SEGMENT_OPS, segmentCustomers, type Segment, type SegmentRule } from './opsApi'

const router = useRouter()
const segments = ref<Segment[]>([])
const active = ref<Segment | null>(null)
const hits = ref<{ name: string; customer_name: string }[]>([])
const total = ref(0)
const draftName = ref('')
const shared = ref(false)
const rules = ref<SegmentRule[]>([{ field: 'open_deals', op: 'gte', value: '1' }])
const previewCount = ref<number | null>(null)
const busy = ref(false)
const removing = ref<Segment | null>(null)
const valid = computed(() => rules.value.length > 0 && rules.value.every((r) => r.value.trim() !== ''))

async function load(): Promise<void> {
  try {
    segments.value = await listSegments()
  } catch (e) {
    toastError(describeError(e, 'Không tải được nhóm khách.'))
  }
}
async function show(s: Segment): Promise<void> {
  active.value = s
  try {
    const r = await segmentCustomers(s.name)
    hits.value = r.customers
    total.value = r.total
  } catch (e) {
    toastError(describeError(e, 'Không chạy được nhóm.'))
  }
}
async function preview(): Promise<void> {
  try {
    const r = await previewSegment(rules.value)
    previewCount.value = r.count
  } catch (e) {
    previewCount.value = null
    toastError(describeError(e, 'Điều kiện chưa hợp lệ.'))
  }
}
async function save(): Promise<void> {
  busy.value = true
  try {
    await saveSegment(draftName.value, rules.value, '', shared.value)
    toastOk('Đã lưu nhóm khách')
    draftName.value = ''
    previewCount.value = null
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được nhóm.'))
  } finally {
    busy.value = false
  }
}
async function remove(): Promise<void> {
  const s = removing.value
  removing.value = null
  if (s === null) return
  try {
    await deleteSegment(s.name)
    if (active.value?.name === s.name) active.value = null
    toastOk('Đã xoá nhóm')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không xoá được nhóm.'))
  }
}
const label = (r: SegmentRule): string => `${SEGMENT_FIELDS[r.field] ?? r.field} ${SEGMENT_OPS[r.op] ?? r.op} ${r.value}`
onMounted(() => void load())
</script>

<template>
  <section class="seg" data-testid="segments">
    <h3 class="blabel">Nhóm khách động</h3>
    <p class="hint">Nhóm tự cập nhật theo điều kiện (tất cả điều kiện cùng đúng). Chỉ tính trong phạm vi khách bạn được xem.</p>
    <ul class="seg-list">
      <li v-for="s in segments" :key="s.name">
        <button type="button" class="bchip" :aria-pressed="active?.name === s.name" :data-testid="`segment-${s.segment_name}`" @click="show(s)">{{ s.segment_name }}</button>
        <span class="hint">{{ s.rules.map(label).join(' và ') }}<template v-if="s.is_shared"> · dùng chung</template></span>
        <button v-if="s.mine" type="button" class="bbtn" :aria-label="`Xoá nhóm ${s.segment_name}`" @click="removing = s">Xoá</button>
      </li>
      <li v-if="segments.length === 0" class="hint">Chưa có nhóm nào.</li>
    </ul>
    <div v-if="active" data-testid="segment-result">
      <h4 class="blabel">{{ active.segment_name }}: {{ hits.length }} / {{ total }} khách</h4>
      <ul><li v-for="c in hits" :key="c.name"><a :href="`/vita/crm/customers/${encodeURIComponent(c.name)}`" @click.prevent="router.push(`/vita/crm/customers/${encodeURIComponent(c.name)}`)">{{ c.customer_name }}</a></li></ul>
    </div>
    <form class="bform" data-testid="segment-form" @submit.prevent="save">
      <div class="bfield full"><label for="sg-n">Tên nhóm mới</label><input id="sg-n" v-model="draftName" required maxlength="80" /></div>
      <div v-for="(r, i) in rules" :key="i" class="seg-rule">
        <select v-model="r.field" :aria-label="`Trường điều kiện ${i + 1}`"><option v-for="(l, k) in SEGMENT_FIELDS" :key="k" :value="k">{{ l }}</option></select>
        <select v-model="r.op" :aria-label="`Phép so sánh ${i + 1}`"><option v-for="(l, k) in SEGMENT_OPS" :key="k" :value="k">{{ l }}</option></select>
        <input v-model="r.value" :aria-label="`Giá trị ${i + 1}`" />
        <button type="button" class="bbtn" :disabled="rules.length === 1" :aria-label="`Bỏ điều kiện ${i + 1}`" @click="rules.splice(i, 1)">Bỏ</button>
      </div>
      <div class="bfield full seg-actions">
        <button type="button" class="bbtn" @click="rules.push({ field: 'idle_days', op: 'gte', value: '30' })">Thêm điều kiện</button>
        <button type="button" class="bbtn" :disabled="!valid" data-testid="segment-preview" @click="preview">Xem trước</button>
        <span v-if="previewCount !== null" class="hint" role="status">{{ previewCount }} khách khớp</span>
        <label class="hint"><input v-model="shared" type="checkbox" /> Dùng chung</label>
        <button type="submit" class="bbtn primary" :disabled="busy || !valid || draftName.trim() === ''">Lưu nhóm</button>
      </div>
    </form>
    <BaseConfirmModal :open="removing !== null" title="Xoá nhóm khách" :message="`Nhóm “${removing?.segment_name ?? ''}” sẽ bị xoá; khách hàng không bị ảnh hưởng.`" confirm-label="Xoá" danger @confirm="remove" @cancel="removing = null" />
  </section>
</template>

<style scoped>
.seg { display: grid; gap: var(--space-12); }
.seg-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.seg-list li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); }
.seg-rule { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: var(--space-8); }
.seg-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); }
</style>
