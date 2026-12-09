<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { describeError } from '../../core/apiError'
import { fetchKb } from './api'
import { totalPages } from './logic'
import type { KbPage } from './types'

const uid = useId()
const q = ref('')
const page = ref(1)
const data = ref<KbPage | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
const pages = computed(() => (data.value ? totalPages(data.value.total, data.value.page_size) : 0))

async function search(target = 1): Promise<void> {
  busy.value = true
  error.value = null
  page.value = target
  try {
    data.value = await fetchKb(q.value, target, 20)
  } catch (e) {
    error.value = describeError(e, 'Không tải được bài viết.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section aria-labelledby="kb-title" data-testid="kb-public">
    <div class="page-head"><h1 id="kb-title">Kho tri thức công khai</h1></div>
    <form class="panel" novalidate @submit.prevent="search(1)">
      <div class="field">
        <label :for="`${uid}-q`">Tìm bài viết</label>
        <input :id="`${uid}-q`" v-model="q" name="q" maxlength="200" autocomplete="off" />
      </div>
      <div class="form-actions"><button type="submit" class="btn primary" :disabled="busy">Tìm</button></div>
    </form>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <template v-if="data">
      <p class="state" data-testid="kb-disclaimer">{{ data.disclaimer }}</p>
      <p v-if="data.items.length === 0" class="state">Không có bài phù hợp.</p>
      <article v-for="a in data.items" :key="a.name" class="panel">
        <h2>{{ a.title }}</h2>
        <p>{{ a.answer }}</p>
      </article>
      <nav v-if="pages > 1" aria-label="Phân trang">
        <button type="button" class="btn" :disabled="page <= 1 || busy" @click="search(page - 1)">Trước</button>
        <span> {{ page }} / {{ pages }} </span>
        <button type="button" class="btn" :disabled="page >= pages || busy" @click="search(page + 1)">Sau</button>
      </nav>
    </template>
  </section>
</template>
