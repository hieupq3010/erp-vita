<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { describeError } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { funnel } from './wapi'
import type { Funnel } from './wtypes'

const data = ref<Funnel | null>(null)
const scopeAll = ref(false)
const error = ref<string | null>(null)

function sorted(map: Record<string, string>): { key: string; value: string }[] {
  return Object.entries(map)
    .map(([key, value]) => ({ key, value }))
    .sort((a, b) => Number(b.value) - Number(a.value))
}
const byPipeline = computed(() => sorted(data.value?.by_pipeline ?? {}))
const bySales = computed(() => sorted(data.value?.by_sales ?? {}))
const maxPipe = computed(() => Math.max(1, ...byPipeline.value.map((r) => Number(r.value))))

async function load(): Promise<void> {
  try {
    data.value = await funnel(scopeAll.value)
    error.value = null
  } catch (e) {
    error.value = describeError(e, 'Không tải được phễu.')
  }
}
watch(scopeAll, () => void load())
onMounted(() => void load())
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Phễu bán hàng" subtitle="Giá trị có trọng số (giá trị deal nhân xác suất) của các deal đang mở." />
    <div class="bchips" role="group" aria-label="Phạm vi">
      <button type="button" class="bchip" :aria-pressed="!scopeAll" @click="scopeAll = false">Của tôi</button>
      <button type="button" class="bchip" :aria-pressed="scopeAll" @click="scopeAll = true">Toàn công ty</button>
    </div>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-else-if="data === null" class="hint" role="status">Đang tải…</p>
    <template v-else>
      <h3 class="blabel">Theo luồng</h3>
      <p v-if="byPipeline.length === 0" class="hint">Chưa có deal đang mở.</p>
      <ul style="list-style: none; padding: 0; display: grid; gap: var(--space-8)">
        <li v-for="r in byPipeline" :key="r.key">
          <div style="display: flex; justify-content: space-between"><span>{{ r.key }}</span><strong>{{ formatVnd(r.value) }}</strong></div>
          <div class="bskel" :style="{ width: `${Math.max(2, (Number(r.value) / maxPipe) * 100)}%`, height: '8px', animation: 'none', background: 'var(--color-brand-primary-strong)' }" role="presentation" />
        </li>
      </ul>
      <h3 class="blabel">Theo nhân viên kinh doanh</h3>
      <div class="btable-wrap">
        <table class="btable">
          <thead><tr><th>Nhân viên</th><th class="num">Giá trị có trọng số</th></tr></thead>
          <tbody>
            <tr v-for="r in bySales" :key="r.key"><td>{{ r.key }}</td><td class="num">{{ formatVnd(r.value) }}</td></tr>
            <tr v-if="bySales.length === 0"><td colspan="2" class="hint">Không có dữ liệu.</td></tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>
