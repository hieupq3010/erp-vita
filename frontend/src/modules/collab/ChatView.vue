<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { session } from '../../core/session'
import { findOrCreateDm, listChannels, markRead, messages as loadMessages, postMessage } from './api'
import { canSend, channelLabel, lastSeq, mergeMessages, sortChannels, totalUnread } from './logic'
import type { Channel, ChatMessage } from './types'

const POLL_MS = 5000

const channels = ref<Channel[]>([])
const active = ref<string | null>(null)
const msgs = ref<ChatMessage[]>([])
const draft = ref('')
const dmTarget = ref('')
const error = ref<string | null>(null)
const loading = ref(false)
let timer: ReturnType<typeof setInterval> | null = null

const me = computed(() => session.data?.user ?? '')
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_collab', 'write'))
const sorted = computed(() => sortChannels(channels.value))
const unread = computed(() => totalUnread(channels.value))

function fail(e: unknown): void {
  error.value = isForbidden(e) ? 'Bạn không có quyền dùng chat.' : describeError(e, 'Thao tác chat thất bại.')
}

async function refreshChannels(): Promise<void> {
  try {
    channels.value = await listChannels()
  } catch (e) {
    fail(e)
  }
}

async function poll(): Promise<void> {
  if (active.value === null) return
  try {
    const fresh = await loadMessages(active.value, lastSeq(msgs.value))
    if (fresh.length > 0) {
      msgs.value = mergeMessages(msgs.value, fresh)
      await markRead(active.value, lastSeq(msgs.value))
    }
    await refreshChannels()
  } catch (e) {
    fail(e)
  }
}

async function open(name: string): Promise<void> {
  active.value = name
  msgs.value = []
  error.value = null
  await poll()
}

async function send(): Promise<void> {
  if (active.value === null || !canSend(draft.value)) return
  try {
    await postMessage(active.value, draft.value)
    draft.value = ''
    await poll()
  } catch (e) {
    fail(e)
  }
}

async function startDm(): Promise<void> {
  const other = dmTarget.value.trim()
  if (other === '') return
  try {
    const r = await findOrCreateDm(other)
    dmTarget.value = ''
    await refreshChannels()
    await open(r.name)
  } catch (e) {
    fail(e)
  }
}

onMounted(async () => {
  loading.value = true
  await refreshChannels()
  loading.value = false
  timer = setInterval(() => void poll(), POLL_MS)
})
onBeforeUnmount(() => {
  if (timer !== null) clearInterval(timer)
})
</script>

<template>
  <section class="chat" aria-labelledby="chat-h">
    <header class="page-head">
      <h1 id="chat-h">Chat nội bộ</h1>
      <span class="hint" role="status">{{ unread }} tin chưa đọc</span>
    </header>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <div v-else class="cols">
      <nav class="side" aria-label="Kênh">
        <form v-if="canWrite" class="dm" @submit.prevent="startDm">
          <label>
            <span class="sr-only">Người nhận tin 1-1</span>
            <input v-model="dmTarget" placeholder="Nhắn 1-1: email người dùng" />
          </label>
          <button type="submit" class="btn">Mở</button>
        </form>
        <ul>
          <li v-for="c in sorted" :key="c.name">
            <button type="button" class="chan" :aria-current="active === c.name" @click="open(c.name)">
              {{ channelLabel(c, me) }}
              <span v-if="c.unread > 0" class="badge" :aria-label="`${c.unread} tin chưa đọc`">{{ c.unread }}</span>
            </button>
          </li>
        </ul>
      </nav>

      <div class="pane" data-testid="chat-pane">
        <p v-if="active === null" class="state">Chọn một kênh để bắt đầu.</p>
        <template v-else>
          <ol class="log" aria-live="polite">
            <li v-for="m in msgs" :key="m.seq" :data-mine="m.sender === me">
              <strong>{{ m.sender }}</strong>
              <span class="hint">{{ m.creation }}</span>
              <p>{{ m.body }}</p>
            </li>
          </ol>
          <form v-if="canWrite" class="send" @submit.prevent="send">
            <label class="grow">
              <span class="sr-only">Nội dung tin nhắn</span>
              <input v-model="draft" maxlength="4000" placeholder="Nhập tin nhắn" />
            </label>
            <button type="submit" class="btn" :disabled="!canSend(draft)">Gửi</button>
          </form>
        </template>
      </div>
    </div>
  </section>
</template>

<style scoped>
.cols { display: grid; grid-template-columns: minmax(200px, 280px) 1fr; gap: var(--space-12); }
.side ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.dm { display: flex; gap: var(--space-4); margin-bottom: var(--space-8); }
.chan { width: 100%; display: flex; justify-content: space-between; text-align: left; padding: var(--space-6) var(--space-8); border-radius: var(--radius-card); border: 0; background: transparent; cursor: pointer; }
.chan[aria-current='true'] { background: var(--color-surface-muted); }
.badge { color: var(--color-semantic-danger-text); font-weight: var(--font-weight-bold); }
.pane { display: flex; flex-direction: column; gap: var(--space-8); min-height: 320px; }
.log { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-6); flex: 1; overflow-y: auto; }
.log li[data-mine='true'] { align-self: flex-end; }
.log p { margin: 0; }
.send { display: flex; gap: var(--space-4); }
.grow { flex: 1; }
.grow input { width: 100%; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media (max-width: 768px) {
  .cols { grid-template-columns: 1fr; }
}
</style>
