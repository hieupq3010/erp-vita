<script setup lang="ts">
import { computed, onMounted, ref, useId } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fetchAiStatus, simulateAi } from './api'
import { budgetUsedPercent, isOverBudget } from './logic'
import type { AiStatus, SimulateResult } from './types'

const uid = useId()
const status = ref<AiStatus | null>(null)
const sim = ref<SimulateResult | null>(null)
const prompt = ref('')
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)

const used = computed(() => (status.value ? budgetUsedPercent(status.value.spent, status.value.budget_cap) : 0))
const over = computed(() => (status.value ? isOverBudget(status.value.spent, status.value.budget_cap) : false))

async function load(): Promise<void> {
  try {
    status.value = await fetchAiStatus()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được cấu hình AI.')
  }
}

async function runSimulate(): Promise<void> {
  error.value = null
  try {
    sim.value = await simulateAi(prompt.value)
  } catch (e) {
    error.value = describeError(e, 'Không ước tính được chi phí.')
  }
}

onMounted(load)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="ai-title" data-testid="ai-settings">
    <div class="page-head"><h1 id="ai-title">Cấu hình AI</h1></div>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <dl v-if="status" class="fields panel">
      <div><dt>Trạng thái</dt><dd>{{ status.enabled ? 'Đang bật' : 'Đã tắt (kill-switch)' }}</dd></div>
      <div><dt>Kỳ</dt><dd>{{ status.period }}</dd></div>
      <div><dt>Đã dùng / Trần</dt><dd>{{ status.spent }} / {{ status.budget_cap }}</dd></div>
      <div><dt>Mức dùng</dt><dd><progress max="100" :value="used" aria-label="Mức dùng ngân sách">{{ used }}%</progress> {{ used }}%</dd></div>
    </dl>
    <p v-if="over" class="state error" role="alert">Đã hết ngân sách kỳ này: yêu cầu AI sẽ bị từ chối.</p>
    <form class="panel" novalidate @submit.prevent="runSimulate">
      <div class="field">
        <label :for="`${uid}-p`">Thử ước tính chi phí (không gọi AI, không ghi)</label>
        <textarea :id="`${uid}-p`" v-model="prompt" name="prompt" rows="3" />
      </div>
      <div class="form-actions"><button type="submit" class="btn primary" :disabled="prompt.trim() === ''">Ước tính</button></div>
      <p v-if="sim" data-testid="ai-sim">{{ sim.allowed ? 'Được phép' : 'Bị từ chối' }}: dự kiến {{ sim.estimated_cost }}, còn lại {{ sim.remaining }}</p>
    </form>
  </section>
</template>
