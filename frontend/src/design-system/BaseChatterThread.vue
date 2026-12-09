<script setup lang="ts">
import { ref, useId } from 'vue'

export interface ThreadEntry {
  readonly id: string
  readonly author: string
  readonly content: string
  readonly at: string
  readonly mine: boolean
}

const props = withDefaults(defineProps<{ entries: readonly ThreadEntry[]; busy?: boolean; maxLength?: number }>(), { busy: false, maxLength: 2000 })
const emit = defineEmits<{ post: [text: string]; edit: [id: string, text: string]; remove: [id: string] }>()

const id = useId()
const draft = ref('')
const editing = ref<string | null>(null)
const editText = ref('')

function send(): void {
  const t = draft.value.trim()
  if (t === '') return
  emit('post', t)
  draft.value = ''
}
function startEdit(e: ThreadEntry): void {
  editing.value = e.id
  editText.value = e.content
}
function saveEdit(): void {
  const t = editText.value.trim()
  if (editing.value !== null && t !== '') emit('edit', editing.value, t)
  editing.value = null
}
</script>

<template>
  <section class="bthread" :aria-labelledby="`${id}-h`">
    <h3 :id="`${id}-h`" class="blabel">Trao đổi</h3>
    <p v-if="entries.length === 0" class="hint">Chưa có trao đổi nào.</p>
    <ul v-else class="bthread-list">
      <li v-for="e in entries" :key="e.id" class="bthread-item" :data-mine="e.mine">
        <header><strong>{{ e.author }}</strong><time>{{ e.at }}</time></header>
        <div v-if="editing === e.id" class="bthread-edit">
          <textarea v-model="editText" rows="2" :maxlength="props.maxLength" :aria-label="`Sửa ghi chú của ${e.author}`" />
          <div class="bthread-actions">
            <button type="button" class="bbtn primary" :disabled="props.busy" @click="saveEdit">Lưu</button>
            <button type="button" class="bbtn" @click="editing = null">Huỷ</button>
          </div>
        </div>
        <p v-else class="bthread-text">{{ e.content }}</p>
        <div v-if="e.mine && editing !== e.id" class="bthread-actions">
          <button type="button" class="bbtn" :disabled="props.busy" @click="startEdit(e)">Sửa</button>
          <button type="button" class="bbtn danger" :disabled="props.busy" @click="emit('remove', e.id)">Xoá</button>
        </div>
      </li>
    </ul>
    <form class="bthread-compose" @submit.prevent="send">
      <label class="visually-hidden" :for="`${id}-d`">Viết trao đổi</label>
      <textarea :id="`${id}-d`" v-model="draft" rows="2" :maxlength="props.maxLength" placeholder="Viết trao đổi…" />
      <button type="submit" class="bbtn primary" :disabled="props.busy || draft.trim() === ''">Gửi</button>
    </form>
  </section>
</template>
