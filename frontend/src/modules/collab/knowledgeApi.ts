import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'

export type KbStatus = 'draft' | 'pending_review' | 'published' | 'rejected' | 'archived'

export interface KbArticle {
  name: string
  title: string
  status: KbStatus
  category: string
  tags: string
  slug: string
  is_public: boolean
  audience: string
  owner: string
  submitted_by: string
  reviewed_by: string
  review_note: string
  published_at: string
  modified: string
  answer?: string
}

export interface KbList {
  items: KbArticle[]
  counts: Record<KbStatus, number>
  can_review: boolean
}

const p = (fn: string): string => methodPath('mod_collab', `knowledge.${fn}`)

export const listArticles = (q = '', status: KbStatus | '' = ''): Promise<KbList> => callMethod<KbList>(p('list_articles'), { q, status })
export const getArticle = (name: string): Promise<KbArticle> => callMethod<KbArticle>(p('get_article'), { name })
export const saveArticle = (a: { name?: string; title: string; answer: string; category: string; tags: string }): Promise<{ name: string; slug: string; status: KbStatus }> =>
  callMethod(p('save_article'), { name: a.name ?? '', title: a.title, answer: a.answer, category: a.category, tags: a.tags })
export const submitArticle = (name: string): Promise<{ status: KbStatus }> => callMethod(p('submit_article'), { name })
export const reviewArticle = (name: string, decision: 'approve' | 'reject', note = '', makePublic = false): Promise<{ status: KbStatus; is_public: boolean }> =>
  callMethod(p('review_article'), { name, decision, note, make_public: makePublic ? 1 : 0 })
export const archiveArticle = (name: string, restore = false): Promise<{ status: KbStatus }> => callMethod(p('archive_article'), { name, restore: restore ? 1 : 0 })
export const deleteArticle = (name: string): Promise<{ deleted: boolean }> => callMethod(p('delete_article'), { name })
