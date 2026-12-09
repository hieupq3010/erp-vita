<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { can } from '../access'
import { callMethod, listDocs } from '../api'
import { describeError, isForbidden } from '../apiError'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import ModuleListPage from '../components/ModuleListPage.vue'
import { methodPath, type DocConfig } from '../docConfig'
import { toCsv } from '../format'
import ForbiddenView from '../ForbiddenView.vue'
import { session } from '../session'
import DocDetailView from './DocDetailView.vue'

type Row = Record<string, unknown>

const props = defineProps<{ config: DocConfig }>()

const activeTab = ref(props.config.sources[0]?.id ?? '')
const rows = ref<Row[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const peeked = ref<string | null>(null)
let seq = 0

const source = computed(() => props.config.sources.find((s) => s.id === activeTab.value) ?? props.config.sources[0])
const canCreate = computed(() => props.config.create !== null && session.data !== null && can(session.data, props.config.module, 'create'))
const canExport = computed(() => session.data !== null && can(session.data, props.config.module, 'export'))

async function load(): Promise<void> {
  const src = source.value
  if (!src) return
  const mine = ++seq
  loading.value = true
  error.value = null
  forbidden.value = null
  try {
    let data: Row[]
    if (src.method) {
      data = (await callMethod<{ items: Row[] }>(methodPath(props.config.module, src.method))).items
    } else {
      data = await listDocs<Row>(src.doctype ?? props.config.doctype, src.mineField ? { [src.mineField]: session.data?.user ?? '' } : {})
    }
    const derive = props.config.derive
    if (mine === seq) rows.value = derive ? data.map((r) => ({ ...r, ...derive(r) })) : data
  } catch (e) {
    if (mine !== seq) return
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được danh sách.')
  } finally {
    if (mine === seq) loading.value = false
  }
}

watch(
  () => [props.config.slug, activeTab.value],
  () => {
    if (!props.config.sources.some((s) => s.id === activeTab.value)) activeTab.value = props.config.sources[0]?.id ?? ''
    void load()
  },
  { immediate: true },
)

function exportCsv(list: readonly Row[]): void {
  const csv = toCsv(list, props.config.columns)
  const url = URL.createObjectURL(new Blob(['﻿', csv], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = `${props.config.slug}.csv`
  a.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <ModuleListPage
    v-else
    :key="config.slug"
    v-model:active-tab="activeTab"
    :title="config.title"
    :rows="rows"
    :columns="config.columns"
    :status-filters="config.statusFilters"
    :search-keys="config.searchKeys"
    :loading="loading"
    :error="error"
    :empty-text="source?.emptyText ?? ''"
    :tabs="config.sources.map((s) => ({ id: s.id, label: s.label }))"
    :create-to="canCreate ? `${config.basePath}/new` : null"
    :create-label="`Tạo ${config.singular}`"
    :can-export="canExport"
    :row-to="(r) => `${config.basePath}/${encodeURIComponent(String(r['name']))}`"
    :peek="config.peek === true"
    @open="peeked = String($event['name'])"
    @retry="load"
    @export="exportCsv"
  >
    <template #actions>
      <router-link
        v-for="l in (config.extraLinks ?? []).filter((x) => session.data && can(session.data, config.module, x.perm))"
        :key="l.to"
        :to="l.to"
        class="btn"
      >
        {{ l.label }}
      </router-link>
    </template>
  </ModuleListPage>
  <BaseSlideOverDrawer v-if="config.peek" :open="peeked !== null" :title="`${config.singular} ${peeked ?? ''}`" @close="peeked = null; void load()">
    <DocDetailView v-if="peeked !== null" :config="config" :doc-name="peeked" embedded />
    <template #footer>
      <router-link v-if="peeked !== null" :to="`${config.basePath}/${encodeURIComponent(peeked)}`" class="bbtn">Mở toàn trang</router-link>
    </template>
  </BaseSlideOverDrawer>
</template>
