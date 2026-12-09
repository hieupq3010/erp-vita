<script setup lang="ts">
import { useId } from 'vue'
import BaseIcon from './BaseIcon.vue'

withDefaults(defineProps<{ search?: string; placeholder?: string; hasSearch?: boolean }>(), { search: '', placeholder: 'Tìm kiếm…', hasSearch: true })
const emit = defineEmits<{ 'update:search': [value: string] }>()
const id = useId()
</script>

<template>
  <div class="bfilter" role="search">
    <label v-if="hasSearch" class="bfilter-search" :for="`${id}-q`">
      <BaseIcon name="search" />
      <span class="visually-hidden">Tìm kiếm</span>
      <input :id="`${id}-q`" type="search" :value="search ?? ''" :placeholder="placeholder ?? ''" autocomplete="off" @input="emit('update:search', ($event.target as HTMLInputElement).value)" />
    </label>
    <slot />
    <span class="bfilter-spacer" />
    <slot name="end" />
  </div>
</template>
