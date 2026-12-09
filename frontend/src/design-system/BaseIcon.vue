<script setup lang="ts">
import { computed } from 'vue'
import { ICONS, type IconName } from './icons'

const props = defineProps<{ name: IconName }>()
const d = computed(() => ICONS[props.name])
</script>

<template>
  <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path :d="d" fill-rule="evenodd" /></svg>
</template>
