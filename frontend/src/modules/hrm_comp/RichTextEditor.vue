<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { safeHref, sanitizeHtml } from '../../core/sanitizeHtml'
import BaseIcon from '../../design-system/BaseIcon.vue'
import type { IconName } from '../../design-system/iconRegistry'
import './policyProse.css'

/**
 * Trình soạn văn bản giàu định dạng cho Chính sách (contenteditable, không thư viện ngoài).
 * `modelValue` là HTML đã làm sạch (client sanitize mỗi lần đổi; server làm sạch lại khi lưu).
 */
const props = withDefaults(defineProps<{ modelValue: string; label: string; disabled?: boolean }>(), { disabled: false })
const emit = defineEmits<{ 'update:modelValue': [html: string] }>()

interface Tool {
  readonly id: string
  readonly label: string
  readonly icon: IconName
  readonly run: () => void
  readonly state?: string
}

const uid = useId()
const area = ref<HTMLElement | null>(null)
const active = ref<Record<string, boolean>>({})
const linkOpen = ref(false)
const linkUrl = ref('https://')
const linkError = ref('')
const linkInput = ref<HTMLInputElement | null>(null)
let saved: Range | null = null
let last = ''

const exec = (cmd: string, value?: string): void => {
  area.value?.focus()
  document.execCommand(cmd, false, value)
  push()
}
const block = (tag: string): void => {
  const current = document.queryCommandValue('formatBlock').toLowerCase()
  exec('formatBlock', current === tag ? 'p' : tag)
}

const TOOLS: readonly Tool[] = [
  { id: 'bold', label: 'In đậm', icon: 'bold', run: () => exec('bold'), state: 'bold' },
  { id: 'italic', label: 'In nghiêng', icon: 'italic', run: () => exec('italic'), state: 'italic' },
  { id: 'underline', label: 'Gạch chân', icon: 'underline', run: () => exec('underline'), state: 'underline' },
  { id: 'h2', label: 'Tiêu đề mục', icon: 'heading', run: () => block('h2') },
  { id: 'ul', label: 'Danh sách gạch đầu dòng', icon: 'list', run: () => exec('insertUnorderedList'), state: 'insertUnorderedList' },
  { id: 'ol', label: 'Danh sách đánh số', icon: 'listOrdered', run: () => exec('insertOrderedList'), state: 'insertOrderedList' },
  { id: 'quote', label: 'Trích dẫn', icon: 'quote', run: () => block('blockquote') },
  { id: 'hr', label: 'Đường kẻ ngang', icon: 'divider', run: () => exec('insertHorizontalRule') },
  { id: 'clear', label: 'Xóa định dạng', icon: 'clearFormat', run: () => exec('removeFormat') },
]

function push(): void {
  const el = area.value
  if (el === null) return
  const clean = sanitizeHtml(el.innerHTML)
  last = clean
  emit('update:modelValue', clean)
}

function paint(html: string): void {
  const el = area.value
  if (el !== null && html !== last) {
    el.innerHTML = html
    last = html
  }
}

function refresh(): void {
  const next: Record<string, boolean> = {}
  for (const t of TOOLS) if (t.state !== undefined) next[t.id] = document.queryCommandState(t.state)
  active.value = next
}

function onPaste(e: ClipboardEvent): void {
  e.preventDefault() // dán chữ thuần: không mang theo định dạng/HTML lạ từ Word hay web
  const text = e.clipboardData?.getData('text/plain') ?? ''
  document.execCommand('insertText', false, text)
}

function openLink(): void {
  const sel = window.getSelection()
  saved = sel !== null && sel.rangeCount > 0 ? sel.getRangeAt(0).cloneRange() : null
  linkError.value = ''
  linkOpen.value = true
  void nextTick(() => linkInput.value?.focus())
}

function applyLink(): void {
  const href = safeHref(linkUrl.value)
  if (href === null) {
    linkError.value = 'Chỉ nhận liên kết http, https, mailto hoặc tel.'
    return
  }
  area.value?.focus()
  const sel = window.getSelection()
  if (saved !== null && sel !== null) {
    sel.removeAllRanges()
    sel.addRange(saved)
  }
  document.execCommand('createLink', false, linkUrl.value.trim())
  linkOpen.value = false
  push()
}

onMounted(() => {
  paint(props.modelValue)
  document.addEventListener('selectionchange', refresh)
})
onBeforeUnmount(() => document.removeEventListener('selectionchange', refresh))
watch(() => props.modelValue, paint)
</script>

<template>
  <div class="rte" :class="{ off: disabled }">
    <div class="rte-bar" role="toolbar" :aria-label="`Định dạng ${label}`">
      <button v-for="t in TOOLS" :key="t.id" type="button" class="rte-btn" :title="t.label" :aria-label="t.label" :aria-pressed="active[t.id] === true" :disabled="disabled === true" @mousedown.prevent @click="t.run()">
        <BaseIcon :name="t.icon" :size="16" />
      </button>
      <button type="button" class="rte-btn" title="Chèn liên kết" aria-label="Chèn liên kết" :disabled="disabled === true" @mousedown.prevent @click="openLink">
        <BaseIcon name="link" :size="16" />
      </button>
    </div>
    <div v-if="linkOpen" class="rte-link" role="group" aria-label="Chèn liên kết">
      <input :id="`${uid}-url`" ref="linkInput" v-model="linkUrl" type="url" aria-label="Địa chỉ liên kết" autocomplete="off" @keydown.enter.prevent="applyLink" @keydown.esc.stop="linkOpen = false" />
      <button type="button" class="bbtn primary" @click="applyLink"><BaseIcon name="check" :size="16" />Áp dụng</button>
      <button type="button" class="bbtn" @click="linkOpen = false">Hủy</button>
      <span v-if="linkError" class="err" role="alert">{{ linkError }}</span>
    </div>
    <div ref="area" class="rte-area policy-prose" role="textbox" aria-multiline="true" :aria-label="label" :contenteditable="disabled ? 'false' : 'true'" spellcheck="true" @input="push" @blur="push" @paste="onPaste" @keyup="refresh" @mouseup="refresh" />
  </div>
</template>

<style scoped>
.rte { border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--v-bg-page); }
.rte:focus-within { outline: 2px solid var(--color-brand-primary-strong); outline-offset: 1px; }
.rte.off { background: var(--color-surface-muted); }
.rte-bar { display: flex; flex-wrap: wrap; gap: var(--space-2); padding: var(--space-4); border-bottom: 1px solid var(--color-border-subtle); }
.rte-btn { display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border: 0; border-radius: var(--radius-button); background: none; color: var(--color-text-secondary); cursor: pointer; }
.rte-btn:hover:not(:disabled) { background: var(--color-surface-hover); }
.rte-btn[aria-pressed='true'] { background: var(--color-brand-primary-tint10); color: var(--color-brand-primary-strong); }
.rte-btn:disabled { color: var(--color-text-disabled); cursor: not-allowed; }
.rte-btn:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: -2px; }
.rte-link { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-6); padding: var(--space-6) var(--space-8); border-bottom: 1px solid var(--color-border-subtle); background: var(--color-surface-muted); }
.rte-link input { flex: 1 1 200px; min-width: 0; height: 30px; padding: 0 var(--space-8); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); font: inherit; font-size: var(--font-size-13); }
.rte-link .err { flex-basis: 100%; color: var(--color-semantic-danger-text); font-size: var(--font-size-12); }
.rte-area { min-height: 220px; max-height: 46vh; overflow: auto; padding: var(--space-10) var(--space-12); outline: none; }
@media (max-width: 768px) {
  .rte-btn { width: 40px; height: 40px; }
}
</style>
