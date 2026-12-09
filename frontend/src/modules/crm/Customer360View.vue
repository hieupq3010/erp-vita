<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { describeError, isForbidden } from '../../core/apiError'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { customer360 } from './api'
import { cycleText, cycleTone, missingSources, profileTone } from './logic'
import type { Customer360 } from './types'

const route = useRoute()
const customer = ref(String(route.query['customer'] ?? ''))
const data = ref<Customer360 | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const missing = computed(() => (data.value ? missingSources(data.value) : []))

async function search(): Promise<void> {
  const id = customer.value.trim()
  if (id === '') return
  loading.value = true
  error.value = null
  try {
    data.value = await customer360(id)
  } catch (e) {
    data.value = null
    error.value = isForbidden(e) ? 'Bạn không có quyền xem hồ sơ khách hàng.' : describeError(e, 'Không tải được hồ sơ khách hàng.')
  } finally {
    loading.value = false
  }
}
onMounted(() => {
  if (customer.value !== '') void search()
})
</script>

<template>
  <section class="c360" aria-labelledby="c360-h">
    <header class="page-head">
      <h1 id="c360-h">Hồ sơ khách hàng 360°</h1>
      <form class="head-actions" @submit.prevent="search">
        <label>
          <span class="hint">Mã khách hàng</span>
          <input v-model="customer" type="text" autocomplete="off" data-testid="c360-input" />
        </label>
        <button type="submit" class="btn primary" :disabled="loading">Xem</button>
      </form>
    </header>

    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <template v-else-if="data">
      <p v-if="missing.length" class="notice" role="note" data-testid="c360-missing">
        Chưa kết nối: {{ missing.join(', ') }}. Số liệu các mục này tạm hiện 0.
      </p>
      <div class="stats" data-testid="c360-stats">
        <div class="panel"><span class="hint">Tổng chi tiêu (LTV)</span><strong>{{ formatVnd(data.ltv) }}</strong></div>
        <div class="panel"><span class="hint">Giá trị TB/đơn (AOV)</span><strong>{{ formatVnd(data.aov) }}</strong></div>
        <div class="panel"><span class="hint">Số đơn</span><strong>{{ data.order_count }}</strong></div>
        <div class="panel"><span class="hint">Công nợ</span><strong>{{ formatVnd(data.receivable) }}</strong></div>
        <div class="panel"><span class="hint">Ticket mở</span><strong>{{ data.open_tickets }}</strong></div>
        <div class="panel"><span class="hint">Hợp đồng hiệu lực</span><strong>{{ data.active_contracts }}</strong></div>
        <div class="panel"><span class="hint">Đầy đủ hồ sơ</span><strong :data-tone="profileTone(data.profile_score)">{{ data.profile_score }}/100</strong></div>
      </div>

      <section class="panel" aria-labelledby="cycle-h">
        <h2 id="cycle-h">Chu kỳ uống</h2>
        <p :data-tone="cycleTone(data.cycle)" data-testid="c360-cycle">{{ cycleText(data.cycle) }}</p>
      </section>

      <section class="panel" aria-labelledby="tl-h">
        <h2 id="tl-h">Dòng thời gian</h2>
        <p v-if="data.timeline.length === 0" class="hint">Chưa có hoạt động.</p>
        <ol v-else class="timeline">
          <li v-for="t in data.timeline" :key="t.kind + t.ref">
            <span class="hint">{{ formatDate(t.day) }}</span> {{ t.title }}
          </li>
        </ol>
      </section>
    </template>
  </section>
</template>

<style scoped>
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: var(--space-12); margin-bottom: var(--space-12); }
.stats .panel { display: flex; flex-direction: column; gap: var(--space-4); }
.stats strong { font-size: var(--font-size-16); }
[data-tone='late'] { color: var(--color-semantic-danger-text); }
[data-tone='low'] { color: var(--color-semantic-warning); }
.timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-6); }
</style>
