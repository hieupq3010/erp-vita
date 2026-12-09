import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { ConvStatus, Conversation } from './types'

const M = 'mod_omnichannel'
const p = (fn: string): string => methodPath(M, `api.${fn}`)

export const fetchConversations = (status?: ConvStatus): Promise<Conversation[]> =>
  callMethod<Conversation[]>(p('list_conversations'), status ? { status } : {})

export const assignConversation = (conv: string, user: string): Promise<{ name: string; assigned_to: string }> =>
  callMethod(p('assign'), { conv, user })

export const setConversationStatus = (conv: string, status: ConvStatus): Promise<{ name: string; status: string }> =>
  callMethod(p('set_status'), { conv, status })
