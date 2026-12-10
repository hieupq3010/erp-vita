import type { HomeBlock } from '../shellApi'

/** Một dòng hàng đợi duyệt (`my_queue`); server quyết định trường, FE chỉ hiển thị. */
export interface QueueRow {
  name: string
  ref_doctype?: string
  ref_name?: string
  amount?: string | number | null
  status?: string
  sla_deadline?: string
}

export type HomeBlockItem = HomeBlock['items'][number]
