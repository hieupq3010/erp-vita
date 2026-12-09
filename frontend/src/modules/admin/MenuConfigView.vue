<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { callRead } from '../../core/api'
import { describeError } from '../../core/apiError'
import { APPS, visibleMenu } from '../../core/apps'
import { reloadMenuConfig } from '../../core/menuConfig'
import { session } from '../../core/session'
import { getMenuConfig, saveMenuConfig, type MenuConfig } from '../../core/shellApi'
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
      <button type="button" class="bbtn primary" :disabled="busy || position === ''" @click="save">Lưu menu</button>
    </div>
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
  </div>
</template>
