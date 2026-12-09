<script setup lang="ts">
import { ref } from 'vue'
import BaseAvatar from '../../design-system/BaseAvatar.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import { countNodes, type OrgNode } from './employees'

const props = defineProps<{ node: OrgNode; focus: string; depth: number }>()
const emit = defineEmits<{ pick: [id: string] }>()
const open = ref(props.depth < 2)
</script>

<template>
  <li class="org-node">
    <div class="org-row" :class="{ focus: node.person.id === focus }">
      <button v-if="node.children.length > 0" type="button" class="btop-btn org-toggle" :aria-expanded="open" :aria-label="`${open ? 'Thu gọn' : 'Mở rộng'} nhóm của ${node.person.name}`" @click="open = !open">
        <BaseIcon name="chevron" :style="{ transform: open ? 'rotate(90deg)' : 'none' }" />
      </button>
      <span v-else class="org-toggle" />
      <button type="button" class="org-person" @click="emit('pick', node.person.id)">
        <BaseAvatar :name="node.person.name" :size="32" />
        <span><strong>{{ node.person.name }}</strong><small>{{ node.person.designation || node.person.department || '—' }}</small></span>
      </button>
      <span v-if="node.children.length > 0" class="org-count">{{ countNodes(node) - 1 }} người</span>
    </div>
    <ul v-if="open && node.children.length > 0" class="org-list">
      <OrgBranch v-for="c in node.children" :key="c.person.id" :node="c" :focus="focus" :depth="depth + 1" @pick="(id: string) => emit('pick', id)" />
    </ul>
  </li>
</template>

<style scoped>
.org-list { list-style: none; margin: 0; padding: 0 0 0 var(--space-24); border-left: 1px solid var(--color-border-subtle); margin-left: var(--space-16); }
.org-row { display: flex; align-items: center; gap: var(--space-6); min-height: 44px; border-radius: var(--radius-card); }
.org-row.focus { background: var(--color-brand-primary-tint10); }
.org-toggle { width: 28px; min-width: 28px; height: 28px; flex: none; }
.org-person { display: flex; align-items: center; gap: var(--space-10); border: 0; background: none; text-align: left; font: inherit; cursor: pointer; padding: var(--space-4) var(--space-8); border-radius: var(--radius-card); min-width: 0; }
.org-person:hover { background: var(--color-surface-hover); }
.org-person span { display: flex; flex-direction: column; min-width: 0; }
.org-person small { color: var(--color-text-muted); font-size: var(--font-size-12); }
.org-count { color: var(--color-text-subtle); font-size: var(--font-size-12); margin-left: auto; padding-right: var(--space-8); white-space: nowrap; }
</style>
