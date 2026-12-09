<script setup lang="ts">
import { computed, onMounted, ref, useId } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { assignConversation, fetchConversations, setConversationStatus } from './api'
import { CHANNELS, channelLabel, enabledChannels, filterConversations, maskPhone, statusLabel, unreadTotal } from './logic'
import type { Channel, ConvFilter, ConvStatus, Conversation } from './types'

const uid = useId()
const items = ref<Conversation[]>([])
const filter = ref<ConvFilter>({ status: 'ALL', channel: 'ALL', query: '' })
const flags = ref<Record<string, boolean>>({})
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const enabled = computed<Channel[]>(() => enabledChannels(flags.value))
const shown = computed(() => filterConversations(items.value, filter.value, enabled.value))
const unread = computed(() => unreadTotal(shown.value))
const statuses: readonly ConvStatus[] = ['OPEN', 'WAITING_CUSTOMER', 'DONE']

async function load(): Promise<void> {
  busy.value = true
  error.value = null
  try {
    items.value = await fetchConversations()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được hộp thư.')
  } finally {
    busy.value = false
  }
}

async function changeStatus(c: Conversation, status: ConvStatus): Promise<void> {
  try {
    await setConversationStatus(c.name, status)
    c.status = status
  } catch (e) {
    error.value = describeError(e, 'Không đổi được trạng thái.')
  }
}

async function takeOver(c: Conversation, user: string): Promise<void> {
  if (user.trim() === '') return
  try {
    await assignConversation(c.name, user.trim())
    c.assigned_to = user.trim()
  } catch (e) {
    error.value = describeError(e, 'Không gán được người xử lý.')
  }
}

onMounted(load)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="inbox-title" data-testid="inbox">
    <div class="page-head">
      <h1 id="inbox-title">Hộp thư đa kênh</h1>
      <span class="state" data-testid="inbox-unread">{{ unread }} tin chưa đọc</span>
    </div>
    <form class="panel" novalidate @submit.prevent="load">
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-q`">Tìm khách</label>
          <input :id="`${uid}-q`" v-model="filter.query" name="q" autocomplete="off" />
        </div>
        <div class="field">
          <label :for="`${uid}-st`">Trạng thái</label>
          <select :id="`${uid}-st`" v-model="filter.status" name="status">
            <option value="ALL">Tất cả</option>
            <option v-for="s in statuses" :key="s" :value="s">{{ statusLabel(s) }}</option>
          </select>
        </div>
        <div class="field">
          <label :for="`${uid}-ch`">Kênh</label>
          <select :id="`${uid}-ch`" v-model="filter.channel" name="channel">
            <option value="ALL">Tất cả</option>
            <option v-for="c in CHANNELS.filter((x) => enabled.includes(x))" :key="c" :value="c">{{ channelLabel(c) }}</option>
          </select>
        </div>
      </div>
      <div class="form-actions"><button type="submit" class="btn primary" :disabled="busy">Tải lại</button></div>
    </form>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <p v-else-if="!busy && shown.length === 0" class="state">Chưa có hội thoại.</p>
    <ul v-else class="panel" aria-label="Danh sách hội thoại">
      <li v-for="c in shown" :key="c.name" :data-testid="`conv-${c.name}`">
        <strong>{{ c.contact_name || c.name }}</strong>
        <span> · {{ channelLabel(c.channel) }} · {{ statusLabel(c.status) }}</span>
        <span v-if="c.phone"> · {{ maskPhone(c.phone) }}</span>
        <span v-if="c.unread > 0"> · {{ c.unread }} mới</span>
        <label class="sr-only" :for="`${uid}-s-${c.name}`">Đổi trạng thái</label>
        <select :id="`${uid}-s-${c.name}`" :value="c.status" @change="changeStatus(c, ($event.target as HTMLSelectElement).value as ConvStatus)">
          <option v-for="s in statuses" :key="s" :value="s">{{ statusLabel(s) }}</option>
        </select>
        <label class="sr-only" :for="`${uid}-a-${c.name}`">Gán cho</label>
        <input :id="`${uid}-a-${c.name}`" :value="c.assigned_to" placeholder="Người xử lý" autocomplete="off" @change="takeOver(c, ($event.target as HTMLInputElement).value)" />
      </li>
    </ul>
  </section>
</template>
