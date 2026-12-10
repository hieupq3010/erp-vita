<script setup lang="ts">
import { computed, useId } from 'vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import { emptyLine, lineMath, totalsOf, validateDocument, VAT_RATES, vnd } from './logic'
import type { Customer, LineInput } from './types'

/** Form người mua + dòng hàng dùng chung cho Lập hóa đơn, Điều chỉnh và Thay thế. Tính tiền bằng BigInt (khớp server). */
const customer = defineModel<Customer>('customer', { required: true })
const lines = defineModel<LineInput[]>('lines', { required: true })
withDefaults(defineProps<{ showErrors?: boolean }>(), { showErrors: false })

const id = useId()
const errors = computed(() => validateDocument(customer.value, lines.value))
const totals = computed(() => totalsOf(lines.value))
const lineTotal = (l: LineInput): string => {
  const m = lineMath(l)
  return m === null ? '—' : vnd(m.net + m.tax)
}
const add = (): void => void lines.value.push(emptyLine())
const remove = (i: number): void => void lines.value.splice(i, 1)
</script>

<template>
  <div class="inv-form">
    <span class="blabel">Người mua</span>
    <div class="bform">
      <div class="bfield full">
        <label :for="`${id}-n`">Tên đơn vị / người mua</label>
        <input :id="`${id}-n`" v-model="customer.name" autocomplete="off" data-testid="inv-customer" />
        <span v-if="showErrors && errors.customer" class="err" role="alert">{{ errors.customer }}</span>
      </div>
      <div class="bfield">
        <label :for="`${id}-t`">Mã số thuế</label>
        <input :id="`${id}-t`" v-model="customer.tax_code" autocomplete="off" inputmode="numeric" spellcheck="false" data-testid="inv-taxcode" />
        <span v-if="errors.taxCode" class="err" role="alert">{{ errors.taxCode }}</span>
      </div>
      <div class="bfield">
        <label :for="`${id}-e`">Email nhận hóa đơn</label>
        <input :id="`${id}-e`" v-model="customer.email" type="email" autocomplete="off" spellcheck="false" />
        <span v-if="errors.email" class="err" role="alert">{{ errors.email }}</span>
      </div>
      <div class="bfield full">
        <label :for="`${id}-a`">Địa chỉ</label>
        <input :id="`${id}-a`" v-model="customer.address" autocomplete="off" />
      </div>
    </div>

    <span class="blabel">Dòng hàng</span>
    <div class="lines">
      <div v-for="(l, i) in lines" :key="i" class="line" data-testid="inv-line">
        <input v-model="l.name" class="name" :aria-label="`Dòng ${i + 1}: tên hàng`" placeholder="Tên hàng hóa, dịch vụ" />
        <input v-model="l.qty" inputmode="decimal" :aria-label="`Dòng ${i + 1}: số lượng`" placeholder="SL" />
        <input v-model="l.net_rate" inputmode="decimal" :aria-label="`Dòng ${i + 1}: đơn giá`" placeholder="Đơn giá" data-testid="inv-price" />
        <select v-model="l.vat_rate" :aria-label="`Dòng ${i + 1}: thuế suất`"><option v-for="r in VAT_RATES" :key="r" :value="r">{{ r }}%</option></select>
        <output class="sum">{{ lineTotal(l) }}</output>
        <button type="button" class="bbtn" :aria-label="`Xóa dòng ${i + 1}`" :disabled="lines.length <= 1" @click="remove(i)"><BaseIcon name="remove" :size="16" /></button>
      </div>
      <button type="button" class="bbtn add" data-testid="inv-add-line" @click="add"><BaseIcon name="create" :size="16" />Thêm dòng</button>
      <span v-if="showErrors && errors.lines" class="err" role="alert">{{ errors.lines }}</span>
    </div>

    <dl v-if="totals" class="totals" data-testid="inv-totals">
      <div><dt>Cộng tiền hàng</dt><dd>{{ vnd(totals.net) }}</dd></div>
      <div><dt>Tiền thuế GTGT</dt><dd>{{ vnd(totals.tax) }}</dd></div>
      <div class="grand"><dt>Tổng thanh toán</dt><dd data-testid="inv-grand">{{ vnd(totals.grand) }}</dd></div>
    </dl>
  </div>
</template>

<style scoped>
.lines { display: flex; flex-direction: column; gap: var(--space-6); }
.line { display: grid; grid-template-columns: minmax(0, 2fr) 64px minmax(0, 1fr) 70px minmax(0, 1fr) auto; gap: var(--space-4); align-items: center; }
.line input, .line select { font: inherit; font-size: var(--font-size-13); min-height: 34px; padding: var(--space-4) var(--space-6); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--v-bg-page); min-width: 0; width: 100%; }
.sum { font-variant-numeric: tabular-nums; text-align: right; font-size: var(--font-size-13); color: var(--color-text-secondary); overflow-wrap: anywhere; }
.add { align-self: flex-start; }
.err { color: var(--color-semantic-danger-text); font-size: var(--font-size-12); }
.totals { margin: var(--space-12) 0 0; padding: var(--space-8) var(--space-12); border-radius: var(--radius-card); background: var(--color-surface-muted); }
.totals div { display: flex; justify-content: space-between; gap: var(--space-8); font-size: var(--font-size-13); padding: var(--space-2) 0; }
.totals dt { color: var(--color-text-tertiary); }
.totals dd { margin: 0; font-variant-numeric: tabular-nums; }
.totals .grand { border-top: 1px solid var(--color-border-default); margin-top: var(--space-4); padding-top: var(--space-6); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
@media (max-width: 768px) {
  .line { grid-template-columns: minmax(0, 1fr) 64px minmax(0, 1fr) auto; }
  .line .name { grid-column: 1 / -1; }
  .line .sum { grid-column: 1 / 4; text-align: left; }
}
</style>
