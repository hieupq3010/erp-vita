<script setup lang="ts">
import { computed, useId } from 'vue'
import type { LineColumn } from '../docConfig'
import { formatVnd } from '../money'

type Row = Record<string, string>

const props = defineProps<{
  modelValue: readonly Row[]
  columns: readonly LineColumn[]
  readonly: boolean
  itemOptions: readonly { value: string; label: string }[]
  /** Thành tiền một dòng (chuỗi thập phân, tính bằng số nguyên lớn ở money.ts). */
  amountOf: (row: Row) => string
  errorOf: (row: Row) => string | null
}>()
const emit = defineEmits<{ 'update:modelValue': [rows: Row[]] }>()

const uid = useId()
const listId = `${uid}-items`
const blank = computed<Row>(() => Object.fromEntries(props.columns.map((c) => [c.key, c.key === 'qty' ? '1' : ''])))

function setCell(i: number, key: string, value: string): void {
  emit('update:modelValue', props.modelValue.map((r, idx) => (idx === i ? { ...r, [key]: value } : r)))
}
function extra(c: LineColumn, i: number, row: Row): Record<string, string> {
  const o: Record<string, string> = { inputmode: c.kind === 'decimal' ? 'decimal' : 'text' }
  if (props.errorOf(row) !== null) o['aria-describedby'] = `${uid}-err-${i}`
  if (c.kind === 'item') o['list'] = listId
  if (c.placeholder !== undefined) o['placeholder'] = c.placeholder
  return o
}
function addRow(): void {
  emit('update:modelValue', [...props.modelValue, { ...blank.value }])
}
function removeRow(i: number): void {
  emit('update:modelValue', props.modelValue.filter((_, idx) => idx !== i))
}
</script>

<template>
  <div class="lines" data-testid="line-items">
    <datalist :id="listId"><option v-for="o in itemOptions" :key="o.value" :value="o.value">{{ o.label }}</option></datalist>
    <table class="lines-table">
      <caption class="visually-hidden">Dòng hàng</caption>
      <thead>
        <tr>
          <th scope="col">#</th>
          <th v-for="c in columns" :key="c.key" scope="col">{{ c.label }}</th>
          <th scope="col" class="num">Thành tiền</th>
          <th v-if="!readonly" scope="col"><span class="visually-hidden">Xoá dòng</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="modelValue.length === 0"><td :colspan="columns.length + 3" class="hint">Chưa có dòng hàng.</td></tr>
        <template v-for="(row, i) in modelValue" :key="i">
          <tr data-testid="line-row">
            <td data-label="#">{{ i + 1 }}</td>
            <td v-for="c in columns" :key="c.key" :data-label="c.label">
              <template v-if="readonly">{{ row[c.key] ?? '' }}</template>
              <input
                v-else
                class="cell-input"
                :value="row[c.key] ?? ''"
                :aria-label="`${c.label}, dòng ${i + 1}`"
                :aria-invalid="errorOf(row) !== null"
                :name="`${c.key}-${i + 1}`"
                autocomplete="off"
                spellcheck="false"
                :data-col="c.key"
                v-bind="extra(c, i, row)"
                @input="setCell(i, c.key, ($event.target as HTMLInputElement).value)"
              />
            </td>
            <td class="amount" data-label="Thành tiền" data-testid="line-amount">{{ formatVnd(amountOf(row)) }}</td>
            <td v-if="!readonly" data-label="">
              <button type="button" class="btn" :aria-label="`Xoá dòng ${i + 1}`" @click="removeRow(i)">Xoá</button>
            </td>
          </tr>
          <tr v-if="!readonly && errorOf(row) !== null"><td :colspan="columns.length + 3"><p :id="`${uid}-err-${i}`" class="field-error" role="alert">Dòng {{ i + 1 }}: {{ errorOf(row) }}</p></td></tr>
        </template>
      </tbody>
    </table>
    <button v-if="!readonly" type="button" class="btn" data-testid="add-line" @click="addRow">Thêm dòng</button>
    <slot name="totals" />
  </div>
</template>
