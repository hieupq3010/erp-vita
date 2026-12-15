<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { can } from '../../core/access'
import { ApiError, describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseAvatar from '../../design-system/BaseAvatar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { createLeadFromConversation, fetchInbox, getConversation, sendPaymentLink, sendReply, setConversationStatus, tagAttribution, updateContact, assignConversation } from './api'
import { CHANNELS, ago, channelLabel, notConfiguredText, statusLabel, statusTone, validAmount } from './logic'
import type { Channel, ConvStatus, ConversationDetail, InboxItem, InboxList, InboxQuery } from './types'

const POLL_MS = 8000
const STATUSES: readonly ConvStatus[] = ['OPEN', 'WAITING_CUSTOMER', 'DONE']

const query = ref<InboxQuery>({ status: '', channel: '', mine: false, hasPhone: false, q: '' })
const list = ref<InboxList>({ items: [], counts: { OPEN: 0, WAITING_CUSTOMER: 0, DONE: 0 }, by_channel: {} })
const active = ref<string | null>(null)
const detail = ref<ConversationDetail | null>(null)
const draft = ref('')
const sending = ref(false)
const loading = ref(true)
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const infoOpen = ref(false)
const log = ref<HTMLElement | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

const form = ref({ contact_name: '', phone: '', referral_code: '', note: '' })
const attr = ref({ ad_id: '', post_id: '' })
const pay = ref({ amount: '', order_ref: '' })
const paying = ref(false)
const payError = ref<string | null>(null)
const assignee = ref('')

const me = computed(() => session.data?.user ?? '')
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_omnichannel', 'write'))
const totalCount = computed(() => STATUSES.reduce((n, s) => n + list.value.counts[s], 0))
const unreadTotal = computed(() => list.value.items.reduce((n, c) => n + Math.max(0, c.unread), 0))
const channelsShown = computed<Channel[]>(() => CHANNELS.filter((c) => (list.value.by_channel[c] ?? 0) > 0 || query.value.channel === c))
const activeItem = computed<InboxItem | null>(() => list.value.items.find((c) => c.name === active.value) ?? null)

function fail(e: unknown, fallback: string): void {
  if (isForbidden(e)) forbidden.value = e.code
  else error.value = notConfiguredText(e instanceof ApiError ? e.code : '') ?? describeError(e, fallback)
}

async function loadList(): Promise<void> {
  try {
    const r = (await fetchInbox(query.value)) as Partial<InboxList>
    // Phản hồi thiếu trường (API cũ/lỗi một phần) không được làm vỡ màn hình.
    list.value = {
      items: r.items ?? [],
      counts: { OPEN: r.counts?.OPEN ?? 0, WAITING_CUSTOMER: r.counts?.WAITING_CUSTOMER ?? 0, DONE: r.counts?.DONE ?? 0 },
      by_channel: r.by_channel ?? {},
    }
    error.value = null
  } catch (e) {
    fail(e, 'Không tải được hộp thư.')
  } finally {
    loading.value = false
  }
}

function adopt(d: ConversationDetail): void {
  const same = detail.value?.name === d.name
  detail.value = d
  if (!same) {
    form.value = { contact_name: d.contact_name, phone: d.phone, referral_code: d.referral_code, note: d.note }
    attr.value = { ad_id: d.ad_id, post_id: d.post_id }
    assignee.value = d.assigned_to
    payError.value = null
  }
}

async function refreshDetail(scroll = false): Promise<void> {
  if (active.value === null) return
  try {
    const d = await getConversation(active.value)
    const grew = (detail.value?.messages.length ?? 0) !== d.messages.length
    adopt(d)
    if (scroll || grew) await toBottom()
  } catch (e) {
    fail(e, 'Không mở được hội thoại.')
  }
}

async function toBottom(): Promise<void> {
  await nextTick()
  if (log.value) log.value.scrollTop = log.value.scrollHeight
}

async function open(name: string): Promise<void> {
  active.value = name
  detail.value = null
  draft.value = ''
  await refreshDetail(true)
  void loadList()
}

function back(): void {
  active.value = null
  detail.value = null
  infoOpen.value = false
}

async function send(): Promise<void> {
  const text = draft.value.trim()
  if (active.value === null || text === '' || sending.value) return
  sending.value = true
  try {
    await sendReply(active.value, text)
    draft.value = ''
    await refreshDetail(true)
    void loadList()
  } catch (e) {
    toastError(notConfiguredText(e instanceof ApiError ? e.code : '') ?? describeError(e, 'Gửi tin thất bại.'))
  } finally {
    sending.value = false
  }
}

function onKey(e: KeyboardEvent): void {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    void send()
  }
}

async function changeStatus(status: ConvStatus): Promise<void> {
  if (active.value === null) return
  try {
    await setConversationStatus(active.value, status)
    await refreshDetail()
    void loadList()
  } catch (e) {
    toastError(describeError(e, 'Không đổi được trạng thái.'))
  }
}

async function takeOver(user: string): Promise<void> {
  const u = user.trim()
  if (active.value === null || u === '') return
  try {
    await assignConversation(active.value, u)
    assignee.value = u
    toastOk(`Đã giao cho ${u}.`)
    void loadList()
  } catch (e) {
    toastError(describeError(e, 'Không gán được người xử lý.'))
  }
}

async function saveContact(): Promise<void> {
  if (active.value === null) return
  try {
    await updateContact(active.value, { ...form.value })
    toastOk('Đã lưu hồ sơ khách.')
    await refreshDetail()
    void loadList()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được hồ sơ.'))
  }
}

async function makeLead(): Promise<void> {
  if (active.value === null) return
  creatingLead.value = true
  try {
    const r = await createLeadFromConversation(active.value)
    toastOk(r.created ? `Đã tạo lead ${r.lead} và giao cho người đang trực.` : `Đã gắn với lead đang mở ${r.lead}.`)
    await refreshDetail()
  } catch (e) {
    toastError(describeError(e, 'Không tạo được lead từ hội thoại.'))
  } finally {
    creatingLead.value = false
  }
}

async function saveAttr(): Promise<void> {
  if (active.value === null) return
  try {
    await tagAttribution(active.value, attr.value.ad_id, attr.value.post_id)
    toastOk('Đã lưu nguồn quảng cáo/bài đăng.')
    void loadList()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được nguồn.'))
  }
}

async function sendLink(): Promise<void> {
  if (active.value === null || !validAmount(pay.value.amount)) return
  paying.value = true
  payError.value = null
  try {
    const r = await sendPaymentLink(active.value, pay.value.amount.trim(), pay.value.order_ref.trim())
    toastOk(`Đã gửi link thanh toán (lệnh ${r.order_code}).`)
    pay.value = { amount: '', order_ref: '' }
    await refreshDetail(true)
  } catch (e) {
    payError.value = notConfiguredText(e instanceof ApiError ? e.code : '') ?? describeError(e, 'Không gửi được link thanh toán.')
  } finally {
    paying.value = false
  }
}

const creatingLead = ref(false)
let debounce: ReturnType<typeof setTimeout> | null = null
watch(
  query,
  () => {
    if (debounce !== null) clearTimeout(debounce)
    debounce = setTimeout(() => void loadList(), 250)
  },
  { deep: true },
)

onMounted(async () => {
  await loadList()
  timer = setInterval(() => {
    void loadList()
    void refreshDetail()
  }, POLL_MS)
})
onBeforeUnmount(() => {
  if (timer !== null) clearInterval(timer)
  if (debounce !== null) clearTimeout(debounce)
})
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage inbox-page" data-testid="inbox">
    <BasePageHeader eyebrow="Khách hàng" title="Hộp thư đa kênh" :subtitle="`${totalCount} hội thoại, ${unreadTotal} tin chưa đọc`">
      <template #actions>
        <RouterLink class="bbtn" to="/vita/omnichannel/marketing">Kênh và quảng cáo</RouterLink>
      </template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert" data-testid="inbox-error">{{ error }}</p>

    <div class="cols" :class="{ 'has-active': active !== null }">
      <!-- Cột 1: danh sách -->
      <section class="col list" aria-label="Danh sách hội thoại">
        <div class="btabs" role="tablist" aria-label="Trạng thái">
          <button type="button" role="tab" class="btab" :aria-selected="query.status === ''" data-testid="tab-all" @click="query.status = ''">Tất cả {{ totalCount }}</button>
          <button v-for="s in STATUSES" :key="s" type="button" role="tab" class="btab" :aria-selected="query.status === s" :data-testid="`tab-${s}`" @click="query.status = s">
            {{ statusLabel(s) }} {{ list.counts[s] }}
          </button>
        </div>
        <div class="filters">
          <label class="bfield grow"><span class="visually-hidden">Tìm khách</span><input v-model="query.q" type="search" placeholder="Tìm tên hoặc số điện thoại" autocomplete="off" data-testid="inbox-q" /></label>
          <label class="bfield"><span class="visually-hidden">Kênh</span>
            <select v-model="query.channel" aria-label="Kênh" data-testid="inbox-channel">
              <option value="">Mọi kênh</option>
              <option v-for="c in channelsShown" :key="c" :value="c">{{ channelLabel(c) }} ({{ list.by_channel[c] ?? 0 }})</option>
            </select>
          </label>
          <label class="bcheck"><input v-model="query.mine" type="checkbox" data-testid="inbox-mine" /> Của tôi</label>
          <label class="bcheck"><input v-model="query.hasPhone" type="checkbox" /> Có SĐT</label>
        </div>
        <div v-if="loading" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 52px; margin-bottom: 8px" /></div>
        <p v-else-if="list.items.length === 0" class="empty" data-testid="inbox-empty">Chưa có hội thoại phù hợp.</p>
        <ul v-else class="convs">
          <li v-for="c in list.items" :key="c.name">
            <button type="button" class="conv" :aria-current="active === c.name" :data-testid="`conv-${c.name}`" @click="open(c.name)">
              <BaseAvatar :name="c.contact_name || c.name" :size="36" />
              <span class="meta">
                <span class="row1"><strong>{{ c.contact_name || c.name }}</strong><time class="faint">{{ ago(c.modified) }}</time></span>
                <span class="snippet">{{ c.last_text || 'Chưa có tin' }}</span>
                <span class="row3">
                  <span class="chip">{{ channelLabel(c.channel) }}</span>
                  <BaseStatusPill :label="statusLabel(c.status)" :tone="statusTone(c.status)" />
                  <span v-if="c.unread > 0" class="unread" :aria-label="`${c.unread} tin chưa đọc`">{{ c.unread }}</span>
                </span>
              </span>
            </button>
          </li>
        </ul>
      </section>

      <!-- Cột 2: hội thoại -->
      <section class="col thread" aria-label="Hội thoại" data-testid="thread">
        <p v-if="active === null" class="empty">Chọn một hội thoại ở danh sách bên trái.</p>
        <template v-else>
          <header class="thead">
            <button type="button" class="bbtn ghost only-narrow" @click="back">Danh sách</button>
            <div class="who">
              <strong data-testid="thread-name">{{ detail?.contact_name || activeItem?.contact_name || active }}</strong>
              <span class="faint">{{ detail ? channelLabel(detail.channel) : '' }}</span>
            </div>
            <label v-if="detail" class="bfield st"><span class="visually-hidden">Trạng thái</span>
              <select :value="detail.status" :disabled="!canWrite" aria-label="Trạng thái hội thoại" data-testid="thread-status" @change="changeStatus(($event.target as HTMLSelectElement).value as ConvStatus)">
                <option v-for="s in STATUSES" :key="s" :value="s">{{ statusLabel(s) }}</option>
              </select>
            </label>
            <button type="button" class="bbtn only-mid" @click="infoOpen = true">Hồ sơ khách</button>
          </header>
          <ol v-if="detail" ref="log" class="log" aria-live="polite" data-testid="thread-log">
            <li v-if="detail.messages.length === 0" class="empty">Chưa có tin nhắn.</li>
            <li v-for="m in detail.messages" :key="m.name" class="bubble" :data-dir="m.direction">
              <p>{{ m.text }}</p>
              <time class="faint">{{ m.creation.slice(11, 16) }}</time>
            </li>
          </ol>
          <div v-else class="log" aria-busy="true"><span v-for="n in 3" :key="n" class="bskel" style="height: 36px; margin-bottom: 8px" /></div>
          <form v-if="canWrite" class="composer" @submit.prevent="send">
            <label class="grow"><span class="visually-hidden">Nội dung trả lời</span>
              <textarea v-model="draft" aria-label="Nội dung trả lời" rows="2" maxlength="2000" placeholder="Nhập tin trả lời. Enter để gửi, Shift+Enter xuống dòng." data-testid="reply-text" @keydown="onKey" />
            </label>
            <button type="submit" class="bbtn primary" :disabled="sending || draft.trim() === ''" data-testid="reply-send">Gửi</button>
          </form>
          <p v-else class="faint pad">Bạn chỉ có quyền xem hộp thư.</p>
        </template>
      </section>

      <!-- Cột 3: hồ sơ khách, nguồn quảng cáo, link thanh toán -->
      <aside class="col info" :class="{ open: infoOpen }" aria-label="Hồ sơ khách" data-testid="info-col">
        <p v-if="detail === null" class="empty">Chọn hội thoại để xem hồ sơ khách.</p>
        <template v-else>
          <header class="ihead">
            <h2>Hồ sơ khách</h2>
            <button type="button" class="bbtn ghost only-mid" @click="infoOpen = false">Đóng</button>
          </header>
          <form class="bform" @submit.prevent="saveContact">
            <div class="bfield full"><label for="ct-name">Tên khách</label><input id="ct-name" v-model="form.contact_name" maxlength="140" autocomplete="off" :disabled="!canWrite" data-testid="ct-name" /></div>
            <div class="bfield full"><label for="ct-phone">Số điện thoại</label><input id="ct-phone" v-model="form.phone" inputmode="tel" autocomplete="off" :disabled="!canWrite" data-testid="ct-phone" /></div>
            <div class="bfield full"><label for="ct-ref">Mã giới thiệu (CTV)</label><input id="ct-ref" v-model="form.referral_code" maxlength="64" autocomplete="off" :disabled="!canWrite" data-testid="ct-ref" /></div>
            <div class="bfield full"><label for="ct-note">Ghi chú</label><textarea id="ct-note" v-model="form.note" rows="2" maxlength="500" :disabled="!canWrite" data-testid="ct-note" /></div>
            <button v-if="canWrite" type="submit" class="bbtn primary" data-testid="ct-save">Lưu hồ sơ</button>
          </form>

          <section class="grp" aria-label="Người xử lý">
            <h3>Người xử lý</h3>
            <div class="inline">
              <label class="bfield grow"><span class="visually-hidden">Người xử lý</span><input v-model="assignee" placeholder="Email người xử lý" autocomplete="off" :disabled="!canWrite" data-testid="assignee" @keydown.enter.prevent="takeOver(assignee)" /></label>
              <button v-if="canWrite" type="button" class="bbtn" data-testid="take-over" @click="takeOver(me)">Nhận về tôi</button>
            </div>
          </section>

          <section class="grp" aria-label="Lead CRM" data-testid="lead-box">
            <h3>Lead CRM</h3>
            <RouterLink v-if="detail.lead" class="bbtn" :to="`/vita/crm/leads/${encodeURIComponent(detail.lead)}`" data-testid="lead-link">Mở lead {{ detail.lead }}</RouterLink>
            <button v-else-if="canWrite" type="button" class="bbtn primary" :disabled="creatingLead" data-testid="lead-create" @click="makeLead">Tạo lead từ hội thoại</button>
            <p v-else class="hint">Chưa có lead.</p>
          </section>

          <form class="grp bform" aria-label="Nguồn quảng cáo" @submit.prevent="saveAttr">
            <h3>Nguồn khách</h3>
            <div class="bfield full"><label for="at-ad">Mã quảng cáo</label><input id="at-ad" v-model="attr.ad_id" maxlength="64" autocomplete="off" :disabled="!canWrite" data-testid="at-ad" /></div>
            <div class="bfield full"><label for="at-post">Mã bài đăng</label><input id="at-post" v-model="attr.post_id" maxlength="64" autocomplete="off" :disabled="!canWrite" data-testid="at-post" /></div>
            <button v-if="canWrite" type="submit" class="bbtn" data-testid="at-save">Lưu nguồn</button>
          </form>

          <form v-if="canWrite" class="grp bform" aria-label="Link thanh toán" @submit.prevent="sendLink">
            <h3>Gửi link thanh toán</h3>
            <div class="bfield full"><label for="pay-amt">Số tiền (VND)</label><input id="pay-amt" v-model="pay.amount" inputmode="numeric" autocomplete="off" data-testid="pay-amount" /></div>
            <div class="bfield full"><label for="pay-ref">Mã đơn (tuỳ chọn)</label><input id="pay-ref" v-model="pay.order_ref" maxlength="64" autocomplete="off" data-testid="pay-ref" /></div>
            <button type="submit" class="bbtn primary" :disabled="paying || !validAmount(pay.amount)" data-testid="pay-send">Tạo và gửi link</button>
            <p v-if="payError" class="bnote error" role="alert" data-testid="pay-error">{{ payError }}</p>
          </form>
        </template>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.cols { display: grid; grid-template-columns: minmax(280px, 340px) minmax(0, 1fr) minmax(260px, 320px); gap: var(--space-12); height: calc(100dvh - 190px); min-height: 460px; }
.col { min-width: 0; border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--color-surface-page); display: flex; flex-direction: column; overflow: hidden; }
.list { padding: var(--space-8); gap: var(--space-8); overflow-y: auto; }
.filters { display: flex; flex-wrap: wrap; gap: var(--space-6) var(--space-12); align-items: center; }
.filters .grow { flex: 1 1 100%; }
.faint { color: var(--color-text-subtle); font-size: var(--font-size-12); }
.empty { margin: 0; padding: var(--space-16); color: var(--color-text-subtle); text-align: center; }
.convs { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.conv { width: 100%; display: flex; gap: var(--space-8); text-align: left; padding: var(--space-8); border: 0; border-radius: var(--radius-card); background: transparent; cursor: pointer; font: inherit; color: inherit; }
.conv:hover { background: var(--color-surface-hover); }
.conv[aria-current='true'] { background: var(--color-surface-muted); }
.meta { min-width: 0; flex: 1; display: flex; flex-direction: column; gap: var(--space-2); }
.row1 { display: flex; justify-content: space-between; gap: var(--space-8); }
.row1 strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.snippet { color: var(--color-text-muted); font-size: var(--font-size-13); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.row3 { display: flex; align-items: center; gap: var(--space-6); flex-wrap: wrap; }
.chip { font-size: var(--font-size-11); color: var(--color-text-subtle); }
.unread { margin-left: auto; min-width: 20px; padding: 0 var(--space-6); border-radius: 10px; background: var(--color-semantic-danger); color: var(--color-surface-page); font-size: var(--font-size-11); font-weight: var(--font-weight-bold); text-align: center; }
.thead { display: flex; align-items: center; gap: var(--space-8); padding: var(--space-8) var(--space-12); border-bottom: 1px solid var(--color-border-subtle); flex-wrap: wrap; }
.who { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.st { margin: 0; }
.log { list-style: none; margin: 0; padding: var(--space-12); flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: var(--space-8); }
.bubble { max-width: min(78%, 520px); padding: var(--space-8) var(--space-12); border-radius: var(--radius-card); background: var(--color-surface-muted); align-self: flex-start; }
.bubble[data-dir='OUT'] { align-self: flex-end; background: var(--color-brand-primary-tint10); }
.bubble p { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.bubble time { display: block; margin-top: var(--space-2); text-align: right; }
.composer { display: flex; gap: var(--space-8); padding: var(--space-8) var(--space-12); border-top: 1px solid var(--color-border-subtle); align-items: flex-end; }
.composer .grow { flex: 1; }
.composer textarea { width: 100%; resize: none; font: inherit; padding: var(--space-8); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.pad { padding: var(--space-12); margin: 0; }
.info { padding: var(--space-12); overflow-y: auto; gap: var(--space-12); }
.ihead { display: flex; justify-content: space-between; align-items: center; }
.ihead h2 { margin: 0; font-size: var(--font-size-14); }
.grp { border-top: 1px solid var(--color-border-subtle); padding-top: var(--space-12); }
.grp h3 { margin: 0 0 var(--space-8); font-size: var(--font-size-13); }
.inline { display: flex; gap: var(--space-8); align-items: flex-end; }
.inline .grow { flex: 1; }
.only-narrow, .only-mid { display: none; }
@media (max-width: 1280px) {
  .cols { grid-template-columns: minmax(250px, 300px) minmax(0, 1fr) minmax(240px, 280px); }
}
@media (max-width: 1100px) {
  .cols { grid-template-columns: minmax(250px, 300px) minmax(0, 1fr); }
  .info { display: none; }
  .info.open { display: flex; position: fixed; z-index: 40; top: 0; right: 0; bottom: 0; width: min(360px, 100vw); border-radius: 0; box-shadow: var(--shadow-overlay, 0 8px 32px rgb(0 0 0 / 0.2)); }
  .only-mid { display: inline-flex; }
}
@media (max-width: 768px) {
  .cols { grid-template-columns: minmax(0, 1fr); height: auto; min-height: 0; }
  .cols .thread { display: none; min-height: calc(100dvh - 200px); }
  .cols.has-active .thread { display: flex; }
  .cols.has-active .list { display: none; }
  .only-narrow { display: inline-flex; }
}
</style>
