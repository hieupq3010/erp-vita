<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import BaseChatterThread, { type ThreadEntry } from '../../design-system/BaseChatterThread.vue'
import { toastError } from '../../design-system/toast'
import { describeError } from '../apiError'
import { formatDate } from '../format'
import { deleteNote, editNote, listNotes, postNote, type NoteEntry } from '../shellApi'

const props = defineProps<{ refDoctype: string; refName: string }>()
const notes = ref<NoteEntry[]>([])
const busy = ref(false)
const entries = computed<ThreadEntry[]>(() => notes.value.map((n) => ({ id: n.name, author: n.author, content: n.content, at: formatDate(n.at, true), mine: n.mine })))

async function load(): Promise<void> {
  try {
    notes.value = (await listNotes(props.refDoctype, props.refName)).items
  } catch (e) {
    notes.value = []
    toastError(describeError(e, 'Không tải được trao đổi.'))
  }
}
async function run(fn: () => Promise<unknown>): Promise<void> {
  busy.value = true
  try {
    await fn()
    await load()
  } catch (e) {
    toastError(describeError(e, 'Thao tác trao đổi thất bại.'))
  } finally {
    busy.value = false
  }
}
onMounted(() => void load())
watch(() => [props.refDoctype, props.refName], () => void load())
</script>

<template>
  <BaseChatterThread
    :entries="entries"
    :busy="busy"
    @post="(t) => run(() => postNote(refDoctype, refName, t))"
    @edit="(id, t) => run(() => editNote(id, t))"
    @remove="(id) => run(() => deleteNote(id))"
  />
</template>
