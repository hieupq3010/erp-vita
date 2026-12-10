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
import { PHASE_LABEL, PHASE_TONE, tierError } from './logic'
import * as api from './ops'
import type { Row } from './ops'
import { STACKING_LABELS, STACKING_NOTES } from './promo'

const COLS = [
  { key: 'title', label: 'Khuyến mại' },
  { key: 'percent', label: 'Giảm (%)', align: 'right' as const },
  { key: 'stacking_mode', label: 'Cách chồng' },
  { key: 'priority', label: 'Ưu tiên', align: 'right' as const },
  { key: 'valid_to', label: 'Đến ngày' },
  { key: 'phase', label: 'Trạng thái' },
]
const perm = (a: string): boolean => session.data !== null && can(session.data, 'mod_retail', a)
const phase = ref('')
const search = ref('')
const rows = ref<Row[]>([])
const counts = ref<Record<string, number>>({})
const loading = ref(false)
const busy = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    const r = await api.listPromotions(phase.value, search.value.trim())
    rows.value = r.rows
    counts.value = r.counts
  } catch (e) {
    toastError(describeError(e, 'Không tải được khuyến mại.'))
  } finally {
    loading.value = false
  }
}
watch(phase, () => void load())
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load(), 250)
})

const open = ref(false)
const editing = ref<Row | null>(null)
const f = reactive({ title: '', percent: '5', stacking_mode: 'COMPOUNDING', max_discount_cap: '50', priority: '10', valid_from: '', valid_to: '' })
const tiers = reactive<{ name: string; min_bags: string }[]>([])
const items = ref('')
const err = ref('')
const preview = ref<Row | null>(null)
const previewPrice = ref('100000')

function openNew(): void {
  editing.value = null
  Object.assign(f, { title: '', percent: '5', stacking_mode: 'COMPOUNDING', max_discount_cap: '50', priority: '10', valid_from: '', valid_to: '' })
  tiers.splice(0)
  items.value = ''
  err.value = ''
  preview.value = null
  open.value = true
}
async function openEdit(r: Row): Promise<void> {
  try {
    const p = await api.getPromotion(String(r['name']))
    editing.value = p
    Object.assign(f, { title: p['title'] ?? '', percent: String(p['percent']), stacking_mode: p['stacking_mode'] ?? 'COMPOUNDING', max_discount_cap: String(p['max_discount_cap']), priority: String(p['priority'] ?? 10), valid_from: p['valid_from'] ?? '', valid_to: p['valid_to'] ?? '' })
    tiers.splice(0, tiers.length, ...(p['tiers'] as { name: string; min_bags: string }[]))
    items.value = ((p['items'] as string[]) ?? []).join(', ')
    err.value = ''
    preview.value = null
    open.value = true
  } catch (e) {
    toastError(describeError(e, 'Không mở được khuyến mại.'))
  }
}
const payload = (): Record<string, unknown> => {
  const its = items.value.split(',').map((s) => s.trim()).filter((s) => s !== '')
  return { ...f, priority: Number(f.priority), valid_from: f.valid_from, valid_to: f.valid_to, accumulation_tiers_json: its.length > 0 || tiers.length > 0 ? JSON.stringify(its.length > 0 ? { items: its, tiers } : tiers) : '' }
}
async function save(): Promise<void> {
  err.value = ''
  const te = tierError(tiers)
  if (te !== null) {
    err.value = te
    return
  }
  busy.value = true
  try {
    await api.savePromotion(payload(), editing.value ? String(editing.value['name']) : '')
    toastOk('Đã lưu khuyến mại')
    open.value = false
    await load()
  } catch (e) {
    err.value = describeError(e, 'Không lưu được khuyến mại.')
  } finally {
    busy.value = false
  }
}
async function toggle(r: Row): Promise<void> {
  try {
    await api.promotionAction(String(r['name']), r['phase'] === 'OFF' ? 'enable' : 'disable')
    toastOk(r['phase'] === 'OFF' ? 'Đã bật khuyến mại' : 'Đã tắt khuyến mại')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không thực hiện được.'))
  }
}
async function runPreview(): Promise<void> {
  try {
    preview.value = await api.previewStack(previewPrice.value, [{ id: 'này', priority: Number(f.priority), percent: f.percent }], f.stacking_mode, f.max_discount_cap)
  } catch (e) {
    err.value = describeError(e, 'Không thử được.')
  }
}
const note = computed(() => STACKING_NOTES[f.stacking_mode] ?? '')
if (perm('create')) usePageAction({ label: 'Soạn khuyến mại', run: openNew })
onMounted(() => void load())
</script>

<template>
  <div class="bpage" data-testid="promotions">
    <BasePageHeader title="Khuyến mại" subtitle="Soạn khuyến mại phần trăm chồng nhau và bậc tích luỹ theo Túi. Khuyến mại mới ở dạng nháp cho đến khi người có quyền duyệt bật." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm khuyến mại…">
      <div class="bchips" role="group" aria-label="Trạng thái khuyến mại">
        <button type="button" class="bchip" :aria-pressed="phase === ''" @click="phase = ''">Tất cả</button>
        <button v-for="(v, k) in PHASE_LABEL" :key="k" type="button" class="bchip" :aria-pressed="phase === k" :data-phase="k" @click="phase = String(k)">{{ v }}<span v-if="counts[k]" class="hint"> {{ counts[k] }}</span></button>
      </div>
      <template #end><router-link class="bbtn" to="/vita/retail/pricing">Tính giá đơn hàng</router-link></template>
    </BaseFilterBar>
    <BaseDataTable :columns="COLS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="loading" clickable empty-title="Chưa có khuyến mại" @row-click="openEdit">
      <template #cell-stacking_mode="{ row }">{{ STACKING_LABELS[String(row['stacking_mode'])] ?? row['stacking_mode'] }}</template>
      <template #cell-phase="{ row }">
        <BaseStatusPill :label="PHASE_LABEL[String(row['phase'])] ?? ''" :tone="PHASE_TONE[String(row['phase'])] ?? 'neutral'" />
        <button v-if="perm(row['phase'] === 'OFF' ? 'approve' : 'write')" type="button" class="bbtn" style="margin-left: 8px" :aria-label="`${row['phase'] === 'OFF' ? 'Bật' : 'Tắt'} ${String(row['title'])}`" @click.stop="toggle(row)">{{ row['phase'] === 'OFF' ? 'Bật' : 'Tắt' }}</button>
      </template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="open" :title="editing ? 'Sửa khuyến mại' : 'Soạn khuyến mại'" @close="open = false">
      <form id="promo-form" class="bform" novalidate @submit.prevent="save">
        <div class="bfield full"><label for="m-t">Tên khuyến mại *</label><input id="m-t" v-model="f.title" data-field="title" /></div>
        <div class="bfield"><label for="m-p">Giảm (%) *</label><input id="m-p" v-model="f.percent" inputmode="decimal" data-field="percent" /></div>
        <div class="bfield"><label for="m-c">Trần giảm giá (%)</label><input id="m-c" v-model="f.max_discount_cap" inputmode="decimal" /></div>
        <div class="bfield"><label for="m-m">Cách chồng</label><select id="m-m" v-model="f.stacking_mode"><option v-for="(v, k) in STACKING_LABELS" :key="k" :value="k">{{ v }}</option></select></div>
        <div class="bfield"><label for="m-pr">Ưu tiên (nhỏ trước)</label><input id="m-pr" v-model="f.priority" inputmode="numeric" /></div>
        <div class="bfield"><label for="m-f">Từ ngày</label><input id="m-f" v-model="f.valid_from" type="date" /></div>
        <div class="bfield"><label for="m-to">Đến ngày</label><input id="m-to" v-model="f.valid_to" type="date" /></div>
        <p class="hint full">{{ note }}</p>
        <fieldset class="full" style="border: 0; padding: 0">
          <legend class="hint">Bậc tích luỹ (Túi, tính cả mốc)</legend>
          <div v-for="(t, i) in tiers" :key="i" style="display: grid; grid-template-columns: 2fr 1fr auto; gap: 8px; margin-top: 6px">
            <input v-model="t.name" :aria-label="`Tên bậc ${i + 1}`" placeholder="Tên bậc" data-tier-name />
            <input v-model="t.min_bags" inputmode="numeric" :aria-label="`Từ Túi bậc ${i + 1}`" placeholder="Từ (Túi)" data-tier-min />
            <button type="button" class="bbtn" :aria-label="`Xoá bậc ${i + 1}`" @click="tiers.splice(i, 1)">Xoá</button>
          </div>
          <button type="button" class="bbtn" style="margin-top: 6px" data-testid="add-tier" @click="tiers.push({ name: '', min_bags: '' })">Thêm bậc</button>
        </fieldset>
        <div v-if="tiers.length > 0" class="bfield full"><label for="m-i">SKU tham gia tích luỹ (cách nhau dấu phẩy; trống = mọi SKU)</label><input id="m-i" v-model="items" /></div>
        <div class="bfield full">
          <label for="m-pv">Thử trên giá (VND)</label>
          <div style="display: flex; gap: 8px"><input id="m-pv" v-model="previewPrice" inputmode="numeric" /><button type="button" class="bbtn" data-testid="promo-preview" @click="runPreview">Thử</button></div>
          <p v-if="preview" class="notice" data-testid="promo-preview-result">Giá sau giảm {{ formatVnd(String(preview['final_price'])) }} (giảm {{ formatVnd(String(preview['total_discount'])) }}){{ preview['capped'] ? ', bị chặn bởi trần giảm' : '' }}.</p>
        </div>
        <p v-if="err" class="notice" role="alert" data-testid="promo-error">{{ err }}</p>
      </form>
      <template #footer><button type="submit" form="promo-form" class="bbtn primary" :disabled="busy || !perm(editing ? 'write' : 'create')" data-testid="promo-save">Lưu khuyến mại</button></template>
    </BaseSlideOverDrawer>
  </div>
</template>
