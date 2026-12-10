<script setup lang="ts">
import { formatDate } from '../../core/format'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { formatQty } from './hubLogic'
import { DOC_STATUS_LABEL } from './towerLogic'
import type { LotExplain } from './towerTypes'

/** Lot Inspector: mọi lô của mặt hàng, lô nào được giữ bao nhiêu và lô bị loại vì mã lý do nào. Chỉ đọc, không ghi DB. */
defineProps<{ open: boolean; title: string; explain: LotExplain | null; loading: boolean; error: string | null }>()
const emit = defineEmits<{ close: [] }>()
const docTone = (s: string): 'success' | 'warning' => (s === 'VERIFIED' ? 'success' : 'warning')
const lotCode = (lot: string): string => lot.split('|')[0] ?? lot
</script>

<template>
  <BaseSlideOverDrawer :open="open" :title="title" @close="emit('close')">
    <p v-if="loading" class="bnote" aria-busy="true">Đang kiểm tra các lô…</p>
    <p v-else-if="error" class="bnote error" role="alert">{{ error }}</p>
    <template v-else-if="explain">
      <dl class="bstats">
        <div class="bstat"><dt>Cần giữ</dt><dd class="sm">{{ formatQty(explain.qty) }}</dd></div>
        <div class="bstat"><dt>Giữ được</dt><dd class="sm">{{ formatQty(explain.reserved_qty) }}</dd></div>
        <div class="bstat" :class="{ danger: Number(explain.shortage) > 0 }"><dt>Thiếu</dt><dd class="sm">{{ formatQty(explain.shortage) }}</dd></div>
      </dl>
      <p class="meta">Chuẩn Date tại ngày giao {{ formatDate(explain.requirement.delivery_date) }}: còn từ {{ formatQty(explain.requirement.min_months) }} tháng, từ {{ formatQty(explain.requirement.min_ratio) }} vòng đời<template v-if="explain.requirement.require_full_compliance">, đủ CO và CQ</template>.</p>
      <ul class="lots" data-testid="lot-inspector">
        <li v-for="l in explain.lots" :key="l.lot" class="lot" :data-eligible="l.eligible">
          <div class="lot-head">
            <strong>Lô {{ lotCode(l.lot) }}</strong>
            <BaseStatusPill :label="l.eligible ? (Number(l.allocated) > 0 ? `Giữ ${formatQty(l.allocated)}` : 'Đạt chuẩn, chưa cần giữ') : 'Bị loại'" :tone="l.eligible ? 'success' : 'danger'" />
          </div>
          <p class="meta">Hạn dùng {{ formatDate(l.expiry) }}, khả dụng {{ formatQty(l.available) }}. Tại ngày giao còn {{ l.days_at_delivery }} ngày ({{ l.months_at_delivery }} tháng, {{ l.life_ratio }} vòng đời).</p>
          <ul v-if="l.reasons.length > 0" class="reasons" data-testid="lot-reasons">
            <li v-for="r in l.reasons" :key="r.code"><code translate="no">{{ r.code }}</code> {{ r.text }}</li>
          </ul>
          <p class="docs">
            CO <BaseStatusPill :label="DOC_STATUS_LABEL[l.co_status] ?? l.co_status" :tone="docTone(l.co_status)" />
            CQ <BaseStatusPill :label="DOC_STATUS_LABEL[l.cq_status] ?? l.cq_status" :tone="docTone(l.cq_status)" />
            <span class="meta">Số đăng ký: {{ l.registration_number || 'chưa có' }}</span>
          </p>
        </li>
      </ul>
    </template>
  </BaseSlideOverDrawer>
</template>

<style scoped>
.sm { font-size: var(--font-size-17); }
.bstat.danger dd { color: var(--color-semantic-danger-text); }
.meta { margin: 0; color: var(--color-text-muted); font-size: var(--font-size-12); }
.lots { list-style: none; margin: var(--space-12) 0 0; padding: 0; display: grid; gap: var(--space-8); }
.lot { display: grid; gap: var(--space-6); padding: var(--space-10) var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.lot[data-eligible='false'] { background: var(--color-surface-muted); }
.lot-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-8); }
.reasons { margin: 0; padding-left: var(--space-16); color: var(--color-semantic-danger-text); font-size: var(--font-size-13); display: grid; gap: var(--space-2); }
.reasons code { font-size: var(--font-size-11); color: var(--color-text-muted); margin-right: var(--space-4); }
.docs { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-6) var(--space-8); margin: 0; font-size: var(--font-size-13); }
</style>
