<script setup lang="ts">
import { computed, nextTick, reactive, ref, useId, watch } from 'vue'
import { useRouter } from 'vue-router'
import { callMethod, listDocs } from '../api'
import { describeError, isForbidden } from '../apiError'
import LineItemsTable from '../components/LineItemsTable.vue'
import { methodPath, type DocConfig, type FormField } from '../docConfig'
import ForbiddenView from '../ForbiddenView.vue'
import { amountOfRow, errorOfRow, linesError, summaryRows, type Row } from '../lineHelpers'
import { formatVnd } from '../money'
import { session } from '../session'

const props = defineProps<{ config: DocConfig }>()
const router = useRouter()
const uid = useId()

const form = reactive<Record<string, string>>({})
const lines = ref<Row[]>([])
const taxInclusive = ref(false)
const errors = ref<Record<string, string>>({})
const lineProblem = ref<string | null>(null)
const submitting = ref(false)
const serverError = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const items = ref<{ value: string; label: string }[]>([])
const choices = reactive<Record<string, { value: string; label: string }[]>>({})
const preview = ref<string[] | null>(null)

const create = computed(() => props.config.create)
const threshold = computed(() => session.data?.settings?.['purchase_approval_threshold'] ?? null)
const summary = computed(() => (create.value?.lines ? summaryRows(create.value.lines.mode, lines.value, taxInclusive.value) : []))
const total = computed(() => summary.value.find((s) => s.key === 'total')?.value ?? null)
const notices = computed(() => (props.config.notices ? props.config.notices({ doc: { status: 'Draft', total: total.value }, threshold: threshold.value }) : []))

watch(
  () => props.config.slug,
  () => {
    for (const k of Object.keys(form)) delete form[k]
    for (const f of create.value?.fields ?? []) form[f.key] = ''
    lines.value = create.value?.lines ? [{ ...Object.fromEntries(create.value.lines.columns.map((c) => [c.key, c.key === 'qty' ? '1' : ''])) }] : []
    errors.value = {}
    lineProblem.value = null
    serverError.value = null
    preview.value = null
    for (const f of create.value?.fields ?? []) {
      const from = f.optionsFrom
      if (from) {
        void listDocs<Record<string, string>>(from.doctype)
          .then((r) => (choices[f.key] = r.map((x) => ({ value: String(x[from.value] ?? ''), label: String(x[from.label] ?? x[from.value] ?? '') }))))
          .catch(() => (choices[f.key] = []))
      }
    }
    const lc = create.value?.lines
    if (lc) {
      void listDocs<{ item_code: string; item_name: string }>(lc.itemDoctype)
        .then((r) => (items.value = r.map((i) => ({ value: i.item_code, label: i.item_name }))))
        .catch(() => (items.value = []))
    }
  },
  { immediate: true },
)

function inputAttrs(f: FormField): Record<string, string | boolean> {
  const o: Record<string, string | boolean> = {}
  if (f.type === 'decimal') o['inputmode'] = 'decimal'
  if (f.required === true) o['required'] = true
  if (errors.value[f.key]) o['aria-describedby'] = `${uid}-${f.key}-e`
  else if (f.hint) o['aria-describedby'] = `${uid}-${f.key}-h`
  return o
}

function validate(): boolean {
  const c = create.value
  if (!c) return false
  const e: Record<string, string> = {}
  for (const f of c.fields) if (f.required && (form[f.key] ?? '').trim() === '') e[f.key] = `${f.label} là bắt buộc`
  Object.assign(e, c.validate ? Object.fromEntries(Object.entries(c.validate(form)).filter(([k]) => e[k] === undefined)) : {})
  errors.value = e
  lineProblem.value = c.lines ? linesError(lines.value) : null
  return Object.keys(e).length === 0 && lineProblem.value === null
}

function optionsOf(f: FormField): readonly { value: string; label: string }[] {
  return f.options ?? choices[f.key] ?? []
}

async function simulate(): Promise<void> {
  const c = create.value
  const sim = c?.simulate
  if (!c || !sim || !validate()) {
    await nextTick()
    document.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    return
  }
  submitting.value = true
  serverError.value = null
  preview.value = null
  try {
    const res = await callMethod<Record<string, unknown>>(methodPath(props.config.module, sim.method), (sim.buildArgs ?? c.buildArgs)(form, lines.value, taxInclusive.value))
    preview.value = sim.format(res)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Không mô phỏng được.')
  } finally {
    submitting.value = false
  }
}

async function submit(): Promise<void> {
  const c = create.value
  if (!c || !validate()) {
    await nextTick()
    document.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    return
  }
  submitting.value = true
  serverError.value = null
  try {
    const res = await callMethod<{ name: string }>(methodPath(props.config.module, c.method), c.buildArgs(form, lines.value, taxInclusive.value))
    await router.push(`${props.config.basePath}/${encodeURIComponent(res.name)}`)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Không lưu được chứng từ.')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else-if="create" aria-labelledby="create-title" data-testid="doc-create">
    <router-link :to="config.basePath" class="crumb">&larr; {{ config.title }}</router-link>
    <div class="page-head"><h1 id="create-title">Tạo {{ config.singular }}</h1></div>
    <form class="panel" novalidate @submit.prevent="submit">
      <p v-if="serverError" class="state error" role="alert" data-testid="server-error">{{ serverError }}</p>
      <div class="form-grid">
        <div v-for="f in create.fields" :key="f.key" class="field">
          <label :for="`${uid}-${f.key}`">{{ f.label }}<span v-if="f.required" aria-hidden="true"> *</span></label>
          <select
            v-if="f.type === 'select'"
            :id="`${uid}-${f.key}`"
            v-model="form[f.key]"
            :aria-invalid="errors[f.key] !== undefined"
            :name="f.key"
            :data-field="f.key"
            v-bind="inputAttrs(f)"
          >
            <option value="">Chọn…</option>
            <option v-for="o in optionsOf(f)" :key="o.value" :value="o.value">{{ o.label }}</option>
          </select>
          <input
            v-else-if="f.type === 'check'"
            :id="`${uid}-${f.key}`"
            type="checkbox"
            class="check-box"
            :checked="form[f.key] === '1'"
            :name="f.key"
            :data-field="f.key"
            @change="form[f.key] = ($event.target as HTMLInputElement).checked ? '1' : ''"
          />
          <input
            v-else
            :id="`${uid}-${f.key}`"
            v-model="form[f.key]"
            :type="f.type === 'date' ? 'date' : 'text'"
            :aria-invalid="errors[f.key] !== undefined"
            :name="f.key"
            autocomplete="off"
            :data-field="f.key"
            v-bind="inputAttrs(f)"
          />
          <p v-if="f.hint" :id="`${uid}-${f.key}-h`" class="hint">{{ f.hint }}</p>
          <p v-if="errors[f.key]" :id="`${uid}-${f.key}-e`" class="field-error" role="alert">{{ errors[f.key] }}</p>
        </div>
      </div>
      <label v-if="create.taxInclusiveToggle" class="check"><input v-model="taxInclusive" type="checkbox" data-field="tax_inclusive" /> Đơn giá đã gồm thuế</label>

      <template v-if="create.lines">
        <h2>Dòng hàng</h2>
        <LineItemsTable v-model="lines" :columns="create.lines.columns" :readonly="false" :item-options="items" :amount-of="amountOfRow" :error-of="errorOfRow">
          <template #totals>
            <div class="totals" data-testid="totals">
              <div v-for="s in summary" :key="s.key" :class="{ grand: s.key === 'total' }"><span>{{ s.label }}</span><strong :data-total="s.key">{{ formatVnd(s.value) }}</strong></div>
            </div>
          </template>
        </LineItemsTable>
        <p v-if="lineProblem" class="field-error" role="alert" data-testid="lines-error">{{ lineProblem }}</p>
      </template>
      <p v-for="(n, i) in notices" :key="i" class="notice" role="note" data-testid="create-note">{{ n }}</p>

      <div v-if="preview" class="notice" role="status" data-testid="simulate-result">
        <p v-for="(t, i) in preview" :key="i">{{ t }}</p>
      </div>
      <div class="form-actions">
        <button v-if="create.simulate" type="button" class="btn" :disabled="submitting" data-testid="simulate-btn" @click="simulate">Xem trước (không ghi dữ liệu)</button>
        <button type="submit" class="btn primary" :disabled="submitting" data-testid="save-btn">{{ create.submitLabel ?? 'Lưu nháp' }}</button>
        <router-link :to="config.basePath" class="btn">Huỷ</router-link>
      </div>
    </form>
  </section>
</template>
