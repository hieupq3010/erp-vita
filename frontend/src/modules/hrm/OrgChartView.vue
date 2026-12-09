<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { fetchEmployees } from './api'
import { buildOrg, toPerson, type Person } from './employees'
import OrgBranch from './OrgBranch.vue'
import PersonDrawer from './PersonDrawer.vue'
import { useLoad } from './useLoad'

const route = useRoute()
const load = useLoad(async () => (await fetchEmployees()).map(toPerson).filter((p) => p.status === '' || p.status === 'Active'), 'Không tải được sơ đồ tổ chức.')
const picked = ref<string | null>(null)
const focus = computed(() => String(route.query['focus'] ?? ''))
const people = computed(() => load.data.value ?? [])
const tree = computed(() => buildOrg(people.value))
const current = computed<Person | null>(() => people.value.find((p) => p.id === picked.value) ?? null)
const manager = computed<Person | null>(() => people.value.find((p) => p.id === current.value?.reportsTo) ?? null)
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage narrow" data-testid="org-chart">
    <BasePageHeader eyebrow="Nhân sự" title="Sơ đồ tổ chức" subtitle="Theo quan hệ báo cáo trực tiếp của nhân sự đang làm việc.">
      <template #actions><router-link to="/vita/hrm/directory" class="bbtn">Danh bạ nhân sự</router-link></template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <div v-else-if="load.loading.value" aria-busy="true"><span v-for="n in 5" :key="n" class="bskel" style="height: 40px; margin-bottom: 8px" /></div>
    <div v-else-if="tree.length === 0" class="bempty"><strong>Chưa có nhân sự nào</strong>Danh sách nhân viên đang trống.</div>
    <ul v-else class="org-root" style="list-style: none; margin: 0; padding: 0">
      <OrgBranch v-for="n in tree" :key="n.person.id" :node="n" :focus="focus" :depth="0" @pick="(id: string) => (picked = id)" />
    </ul>
    <PersonDrawer :person="current" :manager="manager" @close="picked = null" @pick="(id: string) => (picked = id)" />
  </div>
</template>
