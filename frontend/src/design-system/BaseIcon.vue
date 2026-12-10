<script setup lang="ts">
import { computed } from 'vue'
import { ICON_MAP, ICON_STROKE, type IconName, type IconSize } from './iconRegistry'

const props = defineProps<{ name: IconName; size?: IconSize }>()
const icon = computed(() => ICON_MAP[props.name])
const px = computed<number>(() => props.size ?? 18)
</script>

<template>
  <component :is="icon" class="vicon" :size="px" :stroke-width="ICON_STROKE" aria-hidden="true" focusable="false" />
</template>
