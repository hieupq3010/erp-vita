<script setup lang="ts">
import { ref } from 'vue'
import { describeError } from '../../core/apiError'
import { fetchSuggestion } from './api'
import { knownActions } from './logic'
import type { CopilotSuggestion } from './types'

const props = defineProps<{ conversationId: string }>()
const emit = defineEmits<{ pick: [text: string] }>()

const suggestion = ref<CopilotSuggestion | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)

async function load(): Promise<void> {
  busy.value = true
  error.value = null
  try {
    suggestion.value = await fetchSuggestion(props.conversationId)
  } catch (e) {
    error.value = describeError(e, 'Không lấy được gợi ý.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <aside class="panel" aria-label="Gợi ý Copilot" data-testid="copilot-panel">
    <h2>Gợi ý trả lời</h2>
    <button type="button" class="btn" :disabled="busy" @click="load">Gợi ý</button>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <template v-if="suggestion">
      <p v-if="suggestion.summary">{{ suggestion.summary }}</p>
      <ul>
        <li v-for="(r, i) in suggestion.replies" :key="i">
          <span>{{ r }}</span>
          <!-- nhân viên chọn: Copilot không tự gửi -->
          <button type="button" class="btn" @click="emit('pick', r)">Dùng câu này</button>
        </li>
      </ul>
      <ul aria-label="Hành động gợi ý">
        <li v-for="a in knownActions(suggestion.actions)" :key="a.kind">{{ a.label }}</li>
      </ul>
    </template>
  </aside>
</template>
