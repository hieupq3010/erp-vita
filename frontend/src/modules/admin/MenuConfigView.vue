<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { callRead } from '../../core/api'
import { describeError } from '../../core/apiError'
import { APPS, visibleMenu } from '../../core/apps'
import { reloadMenuConfig } from '../../core/menuConfig'
import { session } from '../../core/session'
import { getMenuConfig, resetMenuConfig, saveMenuConfig, type MenuConfig } from '../../core/shellApi'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'

interface Row {
  route: string
  label: string
  app: string
  hidden: boolean
}

const READ = 'vita_erp.vita_core.matrix_read_api.'
const positions = ref<string[]>([])
const position = ref('')
const rows = ref<Row[]>([])
const pins = ref<string[]>([])
const busy = ref(false)
const error = ref<string | null>(null)
const MAX_PINS = 5
const preview = ref(false)
const confirmReset = ref<'one' | 'all' | null>(null)
// Xem trước: đúng những gì người ở vị trí này sẽ thấy sau khi lưu (mục hiện, theo thứ tự, nhóm theo ứng dụng).
const previewGroups = computed(() => {
  const out: { app: string; items: Row[] }[] = []
  for (const r of rows.value) {
    if (r.hidden) continue
    const g = out.find((x) => x.app === r.app)
    if (g) g.items.push(r)
    else out.push({ app: r.app, items: [r] })
  }
  return out
})
const pinRows = computed(() => pins.value.map((p) => rows.value.find((r) => r.route === p)).filter((r): r is Row => r !== undefined))

async function doReset(): Promise<void> {
  const mode = confirmReset.value
  confirmReset.value = null
  if (mode === null) return
  busy.value = true
  try {
    const res = await resetMenuConfig(mode === 'one' ? position.value : '')
    toastOk(mode === 'one' ? `Đã đặt lại menu của ${position.value} về mặc định` : `Đã đặt lại ${res.reset} cấu hình menu về mặc định`)
    await pick(position.value)
    await reloadMenuConfig()
  } catch (e) {
    toastError(describeError(e, 'Không đặt lại được menu.'))
  } finally {
    busy.value = false
  }
}

// Danh mục mục menu của người quản trị (đã lọc quyền của họ): server chỉ nhận route /vita/..., FE chỉ áp lên mục sẵn có.
const catalog = computed(() => {
  const b = session.data
  if (b === null) return []
  return APPS.flatMap((a) => visibleMenu(a, b).flatMap((g) => g.items.map((i) => ({ route: i.route, label: i.label, app: a.label }))))
})

function build(cfg: MenuConfig): void {
  const byRoute = new Map(cfg.items.map((c, i) => [c.route, { hidden: c.hidden, order: i }]))
  rows.value = catalog.value
    .map((c, idx) => ({ ...c, hidden: byRoute.get(c.route)?.hidden ?? false, order: byRoute.get(c.route)?.order ?? 1000 + idx }))
    .sort((a, b) => a.order - b.order)
    .map(({ route, label, app, hidden }) => ({ route, label, app, hidden }))
  pins.value = cfg.mobile_pins.filter((p) => rows.value.some((r) => r.route === p))
}

async function pick(name: string): Promise<void> {
  position.value = name
  try {
    build(await getMenuConfig(name))
    error.value = null
  } catch (e) {
    error.value = describeError(e, 'Không tải được cấu hình menu.')
  }
}

function move(i: number, d: number): void {
  const j = i + d
  const a = rows.value[i]
  const b = rows.value[j]
  if (a === undefined || b === undefined) return
  rows.value.splice(i, 1, b)
  rows.value.splice(j, 1, a)
}

function togglePin(route: string): void {
  if (pins.value.includes(route)) pins.value = pins.value.filter((p) => p !== route)
  else if (pins.value.length < MAX_PINS) pins.value = [...pins.value, route]
}

async function save(): Promise<void> {
  busy.value = true
  try {
    await saveMenuConfig(position.value, rows.value.map((r) => ({ route: r.route, hidden: r.hidden })), pins.value)
    toastOk(`Đã lưu menu cho ${position.value}`)
    await reloadMenuConfig()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được menu.'))
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  try {
    const o = await callRead<{ positions: { name: string }[] }>(`${READ}matrix_overview`)
    positions.value = o.positions.map((p) => p.name)
    if (positions.value[0] !== undefined) await pick(positions.value[0])
  } catch (e) {
    error.value = describeError(e, 'Chỉ System Manager được cấu hình menu.')
  }
})
</script>

<template>
  <div class="bpage" data-testid="menu-config">
    <BasePageHeader title="Menu theo vị trí" subtitle="Chọn mục hiện, thứ tự và tối đa 5 mục ghim ở thanh dưới trên điện thoại. Menu chỉ ẩn/sắp xếp; quyền truy cập vẫn do ma trận phân quyền quyết định." />
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <div class="bfilter">
      <label class="hint" for="mc-pos">Vị trí</label>
      <select id="mc-pos" :value="position" @change="pick(($event.target as HTMLSelectElement).value)"><option v-for="p in positions" :key="p" :value="p">{{ p }}</option></select>
      <span class="bfilter-spacer" />
      <button type="button" class="bbtn" data-testid="menu-preview-toggle" :aria-pressed="preview" :disabled="position === ''" @click="preview = !preview">{{ preview ? 'Ẩn xem trước' : 'Xem trước' }}</button>
      <button type="button" class="bbtn" data-testid="menu-reset-one" :disabled="busy || position === ''" @click="confirmReset = 'one'">Đặt lại vị trí này</button>
      <button type="button" class="bbtn danger" data-testid="menu-reset-all" :disabled="busy" @click="confirmReset = 'all'">Đặt lại tất cả</button>
      <button type="button" class="bbtn primary" :disabled="busy || position === ''" @click="save">Lưu menu</button>
    </div>
    <section v-if="preview" class="mc-preview" data-testid="menu-preview" aria-label="Xem trước menu">
      <p class="hint">Chưa lưu: đây là menu của “{{ position }}” nếu bạn bấm Lưu menu.</p>
      <div v-for="g in previewGroups" :key="g.app" class="mc-group">
        <strong>{{ g.app }}</strong>
        <ul><li v-for="r in g.items" :key="r.route">{{ r.label }}</li></ul>
      </div>
      <p v-if="previewGroups.length === 0" class="bnote">Mọi mục đang bị ẩn.</p>
      <p class="hint">Thanh dưới trên điện thoại: {{ pinRows.length > 0 ? pinRows.map((r) => r.label).join(', ') : 'chưa ghim mục nào' }}.</p>
    </section>
    <div class="btable-wrap">
      <table class="btable">
        <thead><tr><th scope="col">Hiện</th><th scope="col">Mục menu</th><th scope="col">Ứng dụng</th><th scope="col">Ghim di động</th><th scope="col">Thứ tự</th></tr></thead>
        <tbody>
          <tr v-for="(r, i) in rows" :key="r.route">
            <td><input v-model="r.hidden" type="checkbox" :true-value="false" :false-value="true" :aria-label="`Hiện ${r.label}`" /></td>
            <td>{{ r.label }}</td>
            <td>{{ r.app }}</td>
            <td><input type="checkbox" :checked="pins.includes(r.route)" :disabled="!pins.includes(r.route) && pins.length >= MAX_PINS" :aria-label="`Ghim ${r.label}`" @change="togglePin(r.route)" /></td>
            <td>
              <button type="button" class="bbtn" :disabled="i === 0" :aria-label="`Đưa ${r.label} lên`" @click="move(i, -1)">Lên</button>
              <button type="button" class="bbtn" :disabled="i === rows.length - 1" :aria-label="`Đưa ${r.label} xuống`" @click="move(i, 1)">Xuống</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <BaseConfirmModal :open="confirmReset !== null" title="Đặt lại menu" :message="confirmReset === 'all' ? 'Mọi vị trí sẽ quay về menu mặc định (hiện toàn bộ mục theo quyền). Không ảnh hưởng quyền truy cập.' : `Menu của ${position} sẽ quay về mặc định. Không ảnh hưởng quyền truy cập.`" confirm-label="Đặt lại" danger @confirm="doReset" @cancel="confirmReset = null" />
  </div>
</template>

<style scoped>
.mc-preview { display: grid; gap: var(--space-8); padding: var(--space-16); margin-bottom: var(--space-16); border: 1px solid var(--color-border-default); border-radius: var(--radius-card, 8px); background: var(--color-surface-page-gray); }
.mc-group ul { margin: var(--space-4) 0 0; padding-left: var(--space-16); columns: 2 220px; }
</style>
