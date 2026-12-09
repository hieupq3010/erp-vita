<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { session } from '../../core/session'
import { toastOk } from '../../design-system/toast'
import { createTaskFromMessage, findOrCreateDm, listChannels, listThreads, markRead, messages as loadMessages, postMessage } from './api'
import { canSend, channelLabel, kindBadge, lastSeq, mergeMessages, repliesOf, sortChannels, threadUnread, topLevel, totalUnread } from './logic'
import type { Channel, ChatMessage, ThreadItem } from './types'

const POLL_MS = 5000

const route = useRoute()
const channels = ref<Channel[]>([])
const threads = ref<ThreadItem[]>([])
const tab = ref<'channels' | 'threads'>('channels')
const active = ref<string | null>(null)
const openThread = ref<number | null>(null)
const msgs = ref<ChatMessage[]>([])
const draft = ref('')
const reply = ref('')
const dmTarget = ref('')
const error = ref<string | null>(null)
const loading = ref(false)
let timer: ReturnType<typeof setInterval> | null = null

const me = computed(() => session.data?.user ?? '')
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_collab', 'write'))
const sorted = computed(() => sortChannels(channels.value))
const unread = computed(() => totalUnread(channels.value))
const threadBadge = computed(() => threadUnread(threads.value))
const main = computed(() => topLevel(msgs.value))
const replies = computed(() => (openThread.value === null ? [] : repliesOf(msgs.value, openThread.value)))
const root = computed(() => msgs.value.find((m) => m.seq === openThread.value) ?? null)
const activeKind = computed(() => channels.value.find((c) => c.name === active.value)?.kind ?? 'CHANNEL')

function fail(e: unknown): void {
  error.value = isForbidden(e) ? 'Bạn không có quyền dùng chat.' : describeError(e, 'Thao tác chat thất bại.')
}

async function refreshChannels(): Promise<void> {
  try {
    channels.value = await listChannels()
    threads.value = await listThreads()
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

async function open(name: string, thread: number | null = null): Promise<void> {
  active.value = name
  openThread.value = thread
  msgs.value = []
  error.value = null
  tab.value = 'channels'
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

async function sendReply(): Promise<void> {
  if (active.value === null || openThread.value === null || !canSend(reply.value)) return
  try {
    await postMessage(active.value, reply.value, openThread.value)
    reply.value = ''
    await poll()
  } catch (e) {
    fail(e)
  }
}

async function makeTask(m: ChatMessage): Promise<void> {
  if (active.value === null) return
  try {
    const r = await createTaskFromMessage(active.value, m.seq)
    toastOk(r.created ? `Đã tạo việc ${r.task}.` : `Tin này đã có việc ${r.task}.`)
    msgs.value = msgs.value.map((x) => (x.seq === m.seq ? { ...x, task_ref: r.task } : x))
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
  const k = route.params.kenh
  if (typeof k === 'string' && k !== '') await open(decodeURIComponent(k))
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
        <div class="tabs" role="tablist">
          <button type="button" role="tab" :aria-selected="tab === 'channels'" @click="tab = 'channels'">Kênh<span v-if="unread > 0" class="badge">{{ unread }}</span></button>
          <button type="button" role="tab" data-testid="tab-threads" :aria-selected="tab === 'threads'" @click="tab = 'threads'">Threads<span v-if="threadBadge > 0" class="badge">{{ threadBadge }}</span></button>
        </div>
        <form v-if="canWrite && tab === 'channels'" class="dm" @submit.prevent="startDm">
          <label>
            <span class="sr-only">Người nhận tin 1-1</span>
            <input v-model="dmTarget" placeholder="Nhắn 1-1: email người dùng" />
          </label>
          <button type="submit" class="btn">Mở</button>
        </form>
        <ul v-if="tab === 'channels'">
          <li v-for="c in sorted" :key="c.name">
            <button type="button" class="chan" :aria-current="active === c.name" @click="open(c.name)">
              <span>{{ channelLabel(c, me) }}<small v-if="kindBadge(c.kind)" class="kind">{{ kindBadge(c.kind) }}</small></span>
              <span v-if="c.unread > 0" class="badge" :aria-label="`${c.unread} tin chưa đọc`">{{ c.unread }}</span>
            </button>
          </li>
        </ul>
        <ul v-else data-testid="thread-list">
          <li v-if="threads.length === 0" class="hint">Chưa có luồng trả lời nào.</li>
          <li v-for="t in threads" :key="`${t.channel}:${t.root_seq}`">
            <button type="button" class="chan thread" @click="open(t.channel, t.root_seq)">
              <span><strong>{{ t.root_sender }}</strong> · {{ t.channel_title }}<small class="line">{{ t.root_body }}</small><small>{{ t.replies }} trả lời</small></span>
              <span v-if="t.unread > 0" class="badge" :aria-label="`${t.unread} trả lời chưa đọc`">{{ t.unread }}</span>
            </button>
          </li>
        </ul>
      </nav>

      <div class="pane" data-testid="chat-pane">
        <p v-if="active === null" class="state">Chọn một kênh để bắt đầu.</p>
        <template v-else>
          <p v-if="activeKind !== 'CHANNEL'" class="hint">{{ kindBadge(activeKind) }}</p>
          <div class="body">
            <ol class="log" aria-live="polite">
              <li v-for="m in main" :key="m.seq" :data-mine="m.sender === me">
                <strong>{{ m.sender }}</strong>
                <span class="hint">{{ m.creation }}</span>
                <p>{{ m.body }}</p>
                <div class="acts">
                  <button v-if="canWrite" type="button" class="link" @click="openThread = m.seq">{{ m.replies > 0 ? `${m.replies} trả lời` : 'Trả lời' }}</button>
                  <span v-else-if="m.replies > 0" class="hint">{{ m.replies }} trả lời</span>
                  <span v-if="m.task_ref" class="hint">Việc {{ m.task_ref }}</span>
                  <button v-else-if="canWrite" type="button" class="link" @click="makeTask(m)">Tạo việc</button>
                </div>
              </li>
            </ol>
            <aside v-if="root" class="thread" aria-label="Luồng trả lời" data-testid="thread-pane">
              <header><strong>Luồng của {{ root.sender }}</strong> <button type="button" class="link" @click="openThread = null">Đóng</button></header>
              <p>{{ root.body }}</p>
              <ol class="log">
                <li v-for="r in replies" :key="r.seq" :data-mine="r.sender === me"><strong>{{ r.sender }}</strong><p>{{ r.body }}</p></li>
              </ol>
              <form v-if="canWrite" class="send" @submit.prevent="sendReply">
                <label class="grow"><span class="sr-only">Nội dung trả lời</span><input v-model="reply" maxlength="4000" placeholder="Trả lời trong luồng" /></label>
                <button type="submit" class="btn" :disabled="!canSend(reply)">Gửi</button>
              </form>
            </aside>
          </div>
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
.tabs { display: flex; gap: var(--space-4); margin-bottom: var(--space-8); }
.tabs button { flex: 1; padding: var(--space-6) var(--space-8); border: 0; border-bottom: 2px solid transparent; background: transparent; cursor: pointer; }
.tabs button[aria-selected='true'] { border-bottom-color: var(--color-text-primary); font-weight: var(--font-weight-bold); }
.dm { display: flex; gap: var(--space-4); margin-bottom: var(--space-8); }
.chan { width: 100%; display: flex; justify-content: space-between; gap: var(--space-8); text-align: left; padding: var(--space-6) var(--space-8); border-radius: var(--radius-card); border: 0; background: transparent; cursor: pointer; }
.chan[aria-current='true'] { background: var(--color-surface-muted); }
.chan small { display: block; color: var(--color-text-subtle); }
.chan .kind { display: inline; margin-left: var(--space-6); }
.chan .line { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 200px; }
.badge { color: var(--color-semantic-danger-text); font-weight: var(--font-weight-bold); margin-left: var(--space-4); }
.pane { display: flex; flex-direction: column; gap: var(--space-8); min-height: 320px; }
.body { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-12); flex: 1; }
.body:has(.thread) { grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); }
.log { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-6); overflow-y: auto; }
.log li[data-mine='true'] { align-self: flex-end; }
.log p { margin: 0; }
.acts { display: flex; gap: var(--space-8); }
.link { border: 0; background: transparent; padding: 0; color: var(--color-text-link, inherit); text-decoration: underline; cursor: pointer; font-size: var(--font-size-13); }
.thread { border-left: 1px solid var(--color-border-subtle); padding-left: var(--space-12); display: flex; flex-direction: column; gap: var(--space-8); }
.send { display: flex; gap: var(--space-4); }
.grow { flex: 1; }
.grow input { width: 100%; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media (max-width: 768px) {
  .cols { grid-template-columns: 1fr; }
  .body:has(.thread) { grid-template-columns: 1fr; }
  .thread { border-left: 0; padding-left: 0; }
}
</style>
