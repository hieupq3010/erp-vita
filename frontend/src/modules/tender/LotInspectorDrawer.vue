<script setup lang="ts">
import { formatDate } from '../../core/format'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { DOC_STATUS_LABEL } from './towerLogic'
import type { LotRow } from './towerTypes'

defineProps<{ lot: LotRow | null; deliveryDate: string }>()
const emit = defineEmits<{ close: [] }>()
const docTone = (s: string): 'success' | 'warning' => (s === 'VERIFIED' ? 'success' : 'warning')
</script>

<template>
  <BaseSlideOverDrawer :open="lot !== null" :title="lot ? `Lô ${lot.lot.split('|')[0]}` : 'Lô'" @close="emit('close')">
    <template v-if="lot">
      <p class="verdict">
        <BaseStatusPill :label="lot.eligible ? 'Đạt chuẩn giữ chỗ' : 'Bị loại'" :tone="lot.eligible ? 'success' : 'danger'" />
        <span v-if="lot.eligible" class="meta">Giữ {{ lot.allocated }} trên {{ lot.available }} đang có.</span>
      </p>
      <template v-if="lot.reasons.length > 0">
        <span class="blabel">Vì sao bị loại</span>
        <ul class="reasons" data-testid="lot-reasons">
          <li v-for="r in lot.reasons" :key="r.code">{{ r.text }}</li>
        </ul>
      </template>
      <span class="blabel">Hạn dùng tại ngày giao {{ formatDate(deliveryDate) }}</span>
      <dl class="bstats">
        <div class="bstat"><dt>Hạn dùng lô</dt><dd class="sm">{{ formatDate(lot.expiry) }}</dd></div>
        <div class="bstat"><dt>Số ngày còn lại</dt><dd class="sm">{{ lot.days_at_delivery }}</dd></div>
        <div class="bstat"><dt>Số tháng còn lại</dt><dd class="sm">{{ lot.months_at_delivery }}</dd></div>
        <div class="bstat"><dt>Tỷ lệ vòng đời</dt><dd class="sm">{{ lot.life_ratio }}</dd></div>
      </dl>
      <span class="blabel">Hồ sơ chất lượng</span>
      <ul class="docs">
        <li>CO <BaseStatusPill :label="DOC_STATUS_LABEL[lot.co_status] ?? lot.co_status" :tone="docTone(lot.co_status)" /></li>
        <li>CQ <BaseStatusPill :label="DOC_STATUS_LABEL[lot.cq_status] ?? lot.cq_status" :tone="docTone(lot.cq_status)" /></li>
        <li>Số đăng ký <strong>{{ lot.registration_number || 'Chưa có' }}</strong></li>
      </ul>
    </template>
  </BaseSlideOverDrawer>
</template>

<style scoped>
.verdict { display: flex; align-items: center; gap: var(--space-8); margin: 0; }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.reasons { margin: 0; padding-left: var(--space-16); color: var(--color-semantic-danger-text); display: grid; gap: var(--space-4); }
.docs { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.docs li { display: flex; align-items: center; gap: var(--space-8); }
.sm { font-size: var(--font-size-17); }
</style>
