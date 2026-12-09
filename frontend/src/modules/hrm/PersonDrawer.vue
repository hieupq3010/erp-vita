<script setup lang="ts">
import BaseAvatar from '../../design-system/BaseAvatar.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { formatDate } from '../../core/format'
import type { Person } from './employees'

defineProps<{ person: Person | null; manager: Person | null }>()
const emit = defineEmits<{ close: []; pick: [id: string] }>()
</script>

<template>
  <BaseSlideOverDrawer :open="person !== null" :title="person?.name ?? ''" @close="emit('close')">
    <template v-if="person">
      <div style="display: flex; align-items: center; gap: var(--space-12); margin-bottom: var(--space-16)">
        <BaseAvatar :name="person.name" :size="56" />
        <div><strong>{{ person.designation || '—' }}</strong><div class="bpage-eyebrow">{{ person.department || 'Chưa có phòng ban' }}</div></div>
      </div>
      <dl class="bstats">
        <div class="bstat"><dt>Mã nhân viên</dt><dd style="font-size: var(--font-size-16)">{{ person.id }}</dd></div>
        <div class="bstat"><dt>Trạng thái</dt><dd style="font-size: var(--font-size-16)">{{ person.status || '—' }}</dd></div>
        <div class="bstat"><dt>Vào làm</dt><dd style="font-size: var(--font-size-16)">{{ formatDate(person.joined) }}</dd></div>
        <div class="bstat"><dt>Điện thoại</dt><dd style="font-size: var(--font-size-16)">{{ person.phone || '—' }}</dd></div>
      </dl>
      <p>Email: {{ person.email || '—' }}</p>
      <p v-if="manager">Quản lý trực tiếp: <button type="button" class="bbtn ghost" @click="emit('pick', manager.id)">{{ manager.name }}</button></p>
    </template>
    <template #footer>
      <router-link v-if="person" :to="`/vita/hrm/profile/${person.id}`" class="bbtn">Xem hồ sơ</router-link>
      <router-link v-if="person" :to="{ path: '/vita/hrm/org', query: { focus: person.id } }" class="bbtn">Xem trên sơ đồ</router-link>
      <button type="button" class="bbtn primary" @click="emit('close')">Đóng</button>
    </template>
  </BaseSlideOverDrawer>
</template>
