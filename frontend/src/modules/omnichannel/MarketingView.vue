<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { can } from '../../core/access'
import { ApiError, describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import {
  channelOverview, deleteAdSpend, deleteChannelAccount, listAdSpend, listPosts, postComments, saveAdSpend, saveChannelAccount, setPostTopic, syncAdSpend, syncPosts,
} from './api'
import { CHANNELS, channelLabel, fmtVnd, notConfiguredText } from './logic'
import type { AdSpendReport, Channel, ChannelStatus, FbComment, FbPostRow } from './types'

type Tab = 'channels' | 'ads' | 'posts'
const TABS: readonly { id: Tab; label: string }[] = [
  { id: 'channels', label: 'Kênh kết nối' },
  { id: 'ads', label: 'Quảng cáo và CIR' },
  { id: 'posts', label: 'Bài đăng Fanpage' },
]
const tab = ref<Tab>('channels')
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const loading = ref(true)

const channels = ref<ChannelStatus[]>([])
const report = ref<AdSpendReport>({ items: [], campaigns: [], total: { spend: '0', revenue: '0', cir_pct: null } })
const posts = ref<FbPostRow[]>([])
const comments = ref<{ post: string; rows: FbComment[] } | null>(null)

const canManage = computed(() => session.data !== null && can(session.data, 'mod_omnichannel', 'manage_config'))
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_omnichannel', 'create'))
const canDelete = computed(() => session.data !== null && can(session.data, 'mod_omnichannel', 'delete'))
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_omnichannel', 'write'))

const today = new Date().toISOString().slice(0, 10)
const range = ref({ from: new Date(Date.now() - 29 * 86400000).toISOString().slice(0, 10), to: today })

function fail(e: unknown, fallback: string): void {
  if (isForbidden(e)) forbidden.value = e.code
  else error.value = notConfiguredText(e instanceof ApiError ? e.code : '') ?? describeError(e, fallback)
}

async function loadAll(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [c, r, p] = await Promise.all([channelOverview(), listAdSpend(range.value.from, range.value.to), listPosts()])
    channels.value = c.channels
    report.value = r
    posts.value = p
  } catch (e) {
    fail(e, 'Không tải được dữ liệu kênh và quảng cáo.')
  } finally {
    loading.value = false
  }
}
async function reloadAds(): Promise<void> {
  try {
    report.value = await listAdSpend(range.value.from, range.value.to)
  } catch (e) {
    fail(e, 'Không tải được chi phí quảng cáo.')
  }
}

// ---- Kênh
const acc = ref({ channel: 'zalo' as Channel, account_id: '', display_name: '' })
async function addAccount(): Promise<void> {
  try {
    await saveChannelAccount({ ...acc.value, enabled: true })
    toastOk('Đã thêm tài khoản kênh.')
    acc.value = { channel: acc.value.channel, account_id: '', display_name: '' }
    channels.value = (await channelOverview()).channels
  } catch (e) {
    toastError(describeError(e, 'Không thêm được tài khoản.'))
  }
}
async function toggleAccount(ch: ChannelStatus, a: ChannelStatus['accounts'][number]): Promise<void> {
  try {
    await saveChannelAccount({ channel: a.channel, account_id: a.account_id, display_name: a.display_name, enabled: !a.enabled, note: a.note }, a.name)
    channels.value = (await channelOverview()).channels
    toastOk(`${a.enabled ? 'Đã tắt' : 'Đã bật'} ${a.display_name || a.account_id} (${channelLabel(ch.channel)}).`)
  } catch (e) {
    toastError(describeError(e, 'Không đổi được trạng thái tài khoản.'))
  }
}
const confirmDel = ref<{ kind: 'account' | 'spend'; name: string; label: string } | null>(null)
async function doDelete(): Promise<void> {
  const c = confirmDel.value
  confirmDel.value = null
  if (c === null) return
  try {
    if (c.kind === 'account') {
      await deleteChannelAccount(c.name)
      channels.value = (await channelOverview()).channels
    } else {
      await deleteAdSpend(c.name)
      await reloadAds()
    }
    toastOk('Đã xoá.')
  } catch (e) {
    toastError(describeError(e, 'Không xoá được.'))
  }
}

// ---- Quảng cáo
const blank = () => ({ spend_date: today, channel: 'fb_ads' as Channel, campaign_id: '', campaign_name: '', spend: '', impressions: 0, clicks: 0, leads: 0, orders: 0, revenue: '' })
const spend = ref(blank())
const syncing = ref(false)
async function saveSpend(): Promise<void> {
  try {
    const r = await saveAdSpend({ ...spend.value, spend: spend.value.spend || '0', revenue: spend.value.revenue || '0' })
    toastOk(r.created ? 'Đã thêm dòng chi phí.' : 'Đã cập nhật dòng chi phí cùng ngày/chiến dịch.')
    spend.value = { ...blank(), campaign_id: spend.value.campaign_id, campaign_name: spend.value.campaign_name }
    await reloadAds()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được chi phí.'))
  }
}
async function sync(preset: 'today' | 'yesterday'): Promise<void> {
  syncing.value = true
  try {
    const r = await syncAdSpend(preset)
    toastOk(`Đồng bộ xong: ${r.created} dòng mới, ${r.updated} dòng cập nhật.`)
    await reloadAds()
  } catch (e) {
    toastError(notConfiguredText(e instanceof ApiError ? e.code : '') ?? describeError(e, 'Không đồng bộ được quảng cáo.'))
  } finally {
    syncing.value = false
  }
}
const cirText = (v: string | null): string => (v === null ? '—' : `${v}%`)
const adCols = [
  { key: 'campaign', label: 'Chiến dịch' },
  { key: 'channelLabel', label: 'Kênh' },
  { key: 'spendText', label: 'Chi phí' },
  { key: 'revenueText', label: 'Doanh thu' },
  { key: 'cir', label: 'CIR' },
  { key: 'leads', label: 'Lead' },
  { key: 'cplText', label: 'Chi phí/lead' },
] as const
const adRows = computed(() =>
  report.value.campaigns.map((c) => ({
    id: `${c.channel}:${c.campaign_id}`,
    campaign: c.campaign_name || c.campaign_id,
    channelLabel: channelLabel(c.channel),
    spendText: fmtVnd(c.spend),
    revenueText: fmtVnd(c.revenue),
    cir: cirText(c.cir_pct),
    leads: c.leads,
    cplText: c.cpl === null ? '—' : fmtVnd(c.cpl),
  })),
)
const lineCols = [
  { key: 'spend_date', label: 'Ngày' },
  { key: 'campaign_id', label: 'Mã chiến dịch' },
  { key: 'spendText', label: 'Chi phí' },
  { key: 'revenueText', label: 'Doanh thu' },
  { key: 'source', label: 'Nguồn' },
] as const
const lineRows = computed(() => report.value.items.map((r) => ({ ...r, spendText: fmtVnd(r.spend), revenueText: fmtVnd(r.revenue) })))

// ---- Bài đăng
const syncingPosts = ref(false)
async function doSyncPosts(): Promise<void> {
  syncingPosts.value = true
  try {
    const r = await syncPosts()
    toastOk(`Đã đồng bộ bài đăng: ${r.created} mới, ${r.updated} cập nhật.`)
    posts.value = await listPosts()
  } catch (e) {
    toastError(notConfiguredText(e instanceof ApiError ? e.code : '') ?? describeError(e, 'Không đồng bộ được bài đăng.'))
  } finally {
    syncingPosts.value = false
  }
}
async function saveTopic(p: FbPostRow, topic: string): Promise<void> {
  if (topic === p.topic) return
  try {
    await setPostTopic(p.name, topic)
    p.topic = topic
    toastOk('Đã lưu chủ đề bài.')
  } catch (e) {
    toastError(describeError(e, 'Không lưu được chủ đề.'))
  }
}
async function showComments(p: FbPostRow): Promise<void> {
  try {
    comments.value = { post: p.post_id, rows: await postComments(p.post_id) }
  } catch (e) {
    toastError(notConfiguredText(e instanceof ApiError ? e.code : '') ?? describeError(e, 'Không tải được bình luận.'))
  }
}

onMounted(loadAll)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="marketing">
    <BasePageHeader eyebrow="Khách hàng" title="Kênh và quảng cáo" subtitle="Tài khoản kênh, chi phí quảng cáo, CIR và bài đăng Fanpage">
      <template #actions><RouterLink class="bbtn" to="/vita/omnichannel">Về hộp thư</RouterLink></template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert" data-testid="mk-error">{{ error }}</p>
    <div class="btabs" role="tablist" aria-label="Phần">
      <button v-for="t in TABS" :key="t.id" type="button" role="tab" class="btab" :aria-selected="tab === t.id" :data-testid="`mk-tab-${t.id}`" @click="tab = t.id">{{ t.label }}</button>
    </div>
    <div v-if="loading" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 40px; margin-bottom: 8px" /></div>

    <!-- Kênh -->
    <section v-else-if="tab === 'channels'" class="stack" aria-label="Kênh kết nối">
      <article v-for="c in channels" :key="c.channel" class="card" :data-testid="`ch-${c.channel}`">
        <header class="card-h">
          <h2>{{ channelLabel(c.channel) }}</h2>
          <BaseStatusPill v-if="c.needs_keys" :label="c.configured ? 'Đã đủ khoá kết nối' : 'Chưa cấu hình khoá'" :tone="c.configured ? 'success' : 'warning'" />
          <BaseStatusPill v-else label="Không cần khoá" tone="neutral" />
          <BaseStatusPill :label="c.enabled ? 'Kênh đang bật' : 'Kênh đang tắt'" :tone="c.enabled ? 'info' : 'neutral'" />
        </header>
        <p v-if="!c.configured" class="hint">Thiếu khoá: {{ c.missing.join(', ') }}. Nhập trong Cài đặt tích hợp (khoá không lưu ở màn này).</p>
        <ul v-if="c.accounts.length > 0" class="rows">
          <li v-for="a in c.accounts" :key="a.name">
            <span><strong>{{ a.display_name || a.account_id }}</strong> <span class="hint">{{ a.account_id }}</span></span>
            <span class="acts">
              <BaseStatusPill :label="a.enabled ? 'Bật' : 'Tắt'" :tone="a.enabled ? 'success' : 'neutral'" />
              <button v-if="canManage" type="button" class="bbtn" :data-testid="`acc-toggle-${a.account_id}`" @click="toggleAccount(c, a)">{{ a.enabled ? 'Tắt' : 'Bật' }}</button>
              <button v-if="canManage" type="button" class="bbtn ghost" @click="confirmDel = { kind: 'account', name: a.name, label: a.display_name || a.account_id }">Xoá</button>
            </span>
          </li>
        </ul>
        <p v-else class="hint">Chưa khai tài khoản nào cho kênh này.</p>
      </article>
      <form v-if="canManage" class="card bform" aria-label="Thêm tài khoản kênh" @submit.prevent="addAccount">
        <h2 class="full">Thêm tài khoản kênh</h2>
        <div class="bfield">
          <label for="ac-ch">Kênh</label>
          <select id="ac-ch" v-model="acc.channel" data-testid="acc-channel"><option v-for="c in CHANNELS" :key="c" :value="c">{{ channelLabel(c) }}</option></select>
        </div>
        <div class="bfield"><label for="ac-id">Mã tài khoản</label><input id="ac-id" v-model="acc.account_id" required maxlength="64" autocomplete="off" data-testid="acc-id" /></div>
        <div class="bfield"><label for="ac-name">Tên hiển thị</label><input id="ac-name" v-model="acc.display_name" maxlength="140" autocomplete="off" data-testid="acc-name" /></div>
        <div class="full"><button type="submit" class="bbtn primary" data-testid="acc-add">Thêm tài khoản</button></div>
      </form>
    </section>

    <!-- Quảng cáo -->
    <section v-else-if="tab === 'ads'" class="stack" aria-label="Quảng cáo và CIR">
      <div class="kpis" data-testid="ad-kpis">
        <div class="kpi"><span class="hint">Chi phí</span><strong data-testid="kpi-spend">{{ fmtVnd(report.total.spend) }}</strong></div>
        <div class="kpi"><span class="hint">Doanh thu</span><strong>{{ fmtVnd(report.total.revenue) }}</strong></div>
        <div class="kpi"><span class="hint">CIR</span><strong data-testid="kpi-cir">{{ cirText(report.total.cir_pct) }}</strong></div>
      </div>
      <div class="bar">
        <label class="bfield"><span>Từ ngày</span><input v-model="range.from" type="date" @change="reloadAds" /></label>
        <label class="bfield"><span>Đến ngày</span><input v-model="range.to" type="date" @change="reloadAds" /></label>
        <span v-if="canManage" class="acts">
          <button type="button" class="bbtn" :disabled="syncing" data-testid="sync-yesterday" @click="sync('yesterday')">Đồng bộ hôm qua</button>
          <button type="button" class="bbtn" :disabled="syncing" @click="sync('today')">Đồng bộ hôm nay</button>
        </span>
      </div>
      <BaseDataTable :columns="adCols" :rows="adRows" :row-key="(r) => r.id" empty-title="Chưa có chi phí quảng cáo" empty-text="Nhập tay ở form bên dưới hoặc đồng bộ từ Meta Ads (cần khoá kết nối)." />
      <form v-if="canCreate" class="card bform" aria-label="Nhập chi phí quảng cáo" @submit.prevent="saveSpend">
        <h2 class="full">Nhập chi phí theo ngày</h2>
        <div class="bfield"><label for="sp-d">Ngày</label><input id="sp-d" v-model="spend.spend_date" type="date" required data-testid="sp-date" /></div>
        <div class="bfield">
          <label for="sp-ch">Kênh</label>
          <select id="sp-ch" v-model="spend.channel"><option v-for="c in CHANNELS" :key="c" :value="c">{{ channelLabel(c) }}</option></select>
        </div>
        <div class="bfield"><label for="sp-id">Mã chiến dịch</label><input id="sp-id" v-model="spend.campaign_id" required maxlength="64" autocomplete="off" data-testid="sp-id" /></div>
        <div class="bfield"><label for="sp-n">Tên chiến dịch</label><input id="sp-n" v-model="spend.campaign_name" maxlength="140" autocomplete="off" data-testid="sp-name" /></div>
        <div class="bfield"><label for="sp-s">Chi phí (VND)</label><input id="sp-s" v-model="spend.spend" inputmode="numeric" required data-testid="sp-spend" /></div>
        <div class="bfield"><label for="sp-r">Doanh thu (VND)</label><input id="sp-r" v-model="spend.revenue" inputmode="numeric" data-testid="sp-revenue" /></div>
        <div class="bfield"><label for="sp-l">Số lead</label><input id="sp-l" v-model.number="spend.leads" type="number" min="0" data-testid="sp-leads" /></div>
        <div class="bfield"><label for="sp-o">Số đơn</label><input id="sp-o" v-model.number="spend.orders" type="number" min="0" /></div>
        <div class="bfield"><label for="sp-i">Lượt hiển thị</label><input id="sp-i" v-model.number="spend.impressions" type="number" min="0" /></div>
        <div class="bfield"><label for="sp-c">Lượt nhấp</label><input id="sp-c" v-model.number="spend.clicks" type="number" min="0" /></div>
        <div class="full"><button type="submit" class="bbtn primary" data-testid="sp-save">Lưu chi phí</button></div>
      </form>
      <h2 class="h2">Từng dòng theo ngày</h2>
      <BaseDataTable :columns="lineCols" :rows="lineRows" :row-key="(r) => r.name" empty-title="Chưa có dòng nào" />
      <ul v-if="canDelete && report.items.length > 0" class="rows" aria-label="Xoá dòng chi phí">
        <li v-for="r in report.items.slice(0, 8)" :key="r.name">
          <span>{{ r.spend_date }} · {{ r.campaign_id }}</span>
          <button type="button" class="bbtn ghost" :data-testid="`sp-del-${r.campaign_id}-${r.spend_date}`" @click="confirmDel = { kind: 'spend', name: r.name, label: `${r.campaign_id} ${r.spend_date}` }">Xoá</button>
        </li>
      </ul>
    </section>

    <!-- Bài đăng -->
    <section v-else class="stack" aria-label="Bài đăng Fanpage">
      <div class="bar">
        <button v-if="canManage" type="button" class="bbtn primary" :disabled="syncingPosts" data-testid="sync-posts" @click="doSyncPosts">Đồng bộ bài đăng từ Fanpage</button>
        <span class="hint">Bài đăng và bình luận lấy qua kết nối Meta; chưa cấu hình khoá thì hệ thống báo rõ và không có dữ liệu giả.</span>
      </div>
      <p v-if="posts.length === 0" class="empty" data-testid="posts-empty">Chưa có bài đăng nào được đồng bộ.</p>
      <ul v-else class="rows">
        <li v-for="p in posts" :key="p.name" class="post">
          <span class="grow">
            <strong>{{ p.message.slice(0, 120) || p.post_id }}</strong>
            <span class="hint">{{ p.created_time.slice(0, 10) }} · {{ p.conversations }} hội thoại</span>
          </span>
          <label class="bfield"><span class="visually-hidden">Chủ đề</span><input :value="p.topic" placeholder="Chủ đề" :disabled="!canWrite" maxlength="140" @change="saveTopic(p, ($event.target as HTMLInputElement).value)" /></label>
          <button type="button" class="bbtn" @click="showComments(p)">Bình luận</button>
        </li>
      </ul>
      <article v-if="comments" class="card" aria-label="Bình luận">
        <header class="card-h"><h2>Bình luận bài {{ comments.post }}</h2><button type="button" class="bbtn ghost" @click="comments = null">Đóng</button></header>
        <p v-if="comments.rows.length === 0" class="hint">Bài chưa có bình luận.</p>
        <ul v-else class="rows"><li v-for="c in comments.rows" :key="c.id"><span><strong>{{ c.from_name }}</strong> {{ c.message }}</span></li></ul>
      </article>
    </section>

    <BaseConfirmModal
      :open="confirmDel !== null"
      title="Xoá mục này?"
      :message="`Xoá ${confirmDel?.label ?? ''}. Thao tác này không hoàn tác được.`"
      confirm-label="Xoá"
      danger
      @confirm="doDelete"
      @cancel="confirmDel = null"
    />
  </div>
</template>

<style scoped>
.stack { display: flex; flex-direction: column; gap: var(--space-12); margin-top: var(--space-12); }
.card { border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12); background: var(--color-surface-page); }
.card-h { display: flex; align-items: center; gap: var(--space-8); flex-wrap: wrap; margin-bottom: var(--space-8); }
.card-h h2, .card > h2 { margin: 0; font-size: var(--font-size-14); flex: 1 1 auto; }
.hint { color: var(--color-text-subtle); font-size: var(--font-size-12); }
.empty { padding: var(--space-16); text-align: center; color: var(--color-text-subtle); margin: 0; }
.rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
.rows li { display: flex; justify-content: space-between; align-items: center; gap: var(--space-8); padding: var(--space-6) 0; border-top: 1px solid var(--color-border-subtle); flex-wrap: wrap; }
.acts { display: flex; gap: var(--space-8); align-items: center; flex-wrap: wrap; }
.kpis { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-12); }
.kpi { border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12); display: flex; flex-direction: column; gap: var(--space-2); }
.kpi strong { font-size: var(--font-size-20); font-variant-numeric: tabular-nums; }
.bar { display: flex; gap: var(--space-12); align-items: flex-end; flex-wrap: wrap; }
.h2 { margin: var(--space-8) 0 0; font-size: var(--font-size-14); }
.post { align-items: flex-start; }
.post .grow { flex: 1 1 240px; display: flex; flex-direction: column; min-width: 0; }
.full { grid-column: 1 / -1; }
@media (max-width: 768px) {
  .kpis { grid-template-columns: 1fr; }
}
</style>
