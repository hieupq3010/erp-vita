import { reactive } from 'vue'

export interface ToastItem {
  readonly id: number
  readonly text: string
  readonly kind: 'ok' | 'error'
}

export const toasts = reactive<{ items: ToastItem[] }>({ items: [] })
let seq = 0

function push(text: string, kind: ToastItem['kind'], ms: number): void {
  const id = ++seq
  toasts.items.push({ id, text, kind })
  setTimeout(() => {
    toasts.items = toasts.items.filter((t) => t.id !== id)
  }, ms)
}

export const toastOk = (text: string): void => push(text, 'ok', 3500)
export const toastError = (text: string): void => push(text, 'error', 6000)
