<script setup lang="ts" generic="R extends object">
export interface TableColumn {
  readonly key: string
  readonly label: string
  readonly align?: 'left' | 'right'
}

const props = withDefaults(
  defineProps<{
    columns: readonly TableColumn[]
    rows: readonly R[]
    rowKey: (row: R) => string
    loading?: boolean
    emptyTitle?: string
    emptyText?: string
    clickable?: boolean
  }>(),
  { loading: false, emptyTitle: 'Chưa có dữ liệu', emptyText: '', clickable: false },
)
const emit = defineEmits<{ rowClick: [row: R] }>()

function cell(row: R, key: string): string {
  const v = (row as Record<string, unknown>)[key]
  return v === null || v === undefined || v === '' ? '—' : String(v)
}
function open(row: R): void {
  if (props.clickable) emit('rowClick', row)
}
</script>

<template>
  <div v-if="loading" class="btable-wrap" aria-busy="true">
    <table class="btable">
      <thead><tr><th v-for="c in columns" :key="c.key" scope="col">{{ c.label }}</th></tr></thead>
      <tbody>
        <tr v-for="n in 5" :key="n"><td v-for="c in columns" :key="c.key"><span class="bskel" /></td></tr>
      </tbody>
    </table>
  </div>
  <div v-else-if="rows.length === 0" class="bempty"><strong>{{ emptyTitle }}</strong><span v-if="emptyText">{{ emptyText }}</span></div>
  <div v-else class="btable-wrap cardable">
    <table class="btable">
      <thead>
        <tr><th v-for="c in columns" :key="c.key" scope="col" :class="{ num: c.align === 'right' }">{{ c.label }}</th></tr>
      </thead>
      <tbody>
        <tr
          v-for="r in rows"
          :key="rowKey(r)"
          :class="{ click: clickable }"
          v-bind="clickable ? { tabindex: 0 } : {}"
          @click="open(r)"
          @keydown.enter="open(r)"
        >
          <td v-for="c in columns" :key="c.key" :class="{ num: c.align === 'right' }">
            <slot :name="`cell-${c.key}`" :row="r" :value="(r as Record<string, unknown>)[c.key]">{{ cell(r, c.key) }}</slot>
          </td>
        </tr>
      </tbody>
    </table>
    <ul class="btable-cards">
      <li v-for="r in rows" :key="rowKey(r)" v-bind="clickable ? { tabindex: 0 } : {}" @click="open(r)" @keydown.enter="open(r)">
        <dl>
          <template v-for="c in columns" :key="c.key">
            <dt>{{ c.label }}</dt>
            <dd><slot :name="`cell-${c.key}`" :row="r" :value="(r as Record<string, unknown>)[c.key]">{{ cell(r, c.key) }}</slot></dd>
          </template>
        </dl>
      </li>
    </ul>
  </div>
</template>
