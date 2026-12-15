import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type {
  AdSpendInput,
  AdSpendReport,
  Channel,
  ChannelStatus,
  ContactPatch,
  ConvStatus,
  ConversationDetail,
  FbComment,
  FbPostRow,
  InboxList,
  InboxQuery,
} from './types'

const M = 'mod_omnichannel'
const p = (fn: string): string => methodPath(M, fn)


export const assignConversation = (conv: string, user: string): Promise<{ name: string; assigned_to: string }> =>
  callMethod(p('assign'), { conv, user })

export const setConversationStatus = (conv: string, status: ConvStatus): Promise<{ name: string; status: string }> =>
  callMethod(p('set_status'), { conv, status })

export const fetchInbox = (q: InboxQuery): Promise<InboxList> =>
  callMethod<InboxList>(p('list_inbox'), { status: q.status, channel: q.channel, mine: q.mine ? 1 : 0, has_phone: q.hasPhone ? 1 : 0, q: q.q })

export const getConversation = (conv: string): Promise<ConversationDetail> => callMethod<ConversationDetail>(p('get_conversation'), { conv })

export const sendReply = (conv: string, text: string): Promise<{ name: string; external_id: string }> => callMethod(p('send_reply'), { conv, text })

export const createLeadFromConversation = (conv: string): Promise<{ name: string; lead: string; created: boolean; lead_owner?: string }> =>
  callMethod(p('create_lead_from_conversation'), { conv })

export const updateContact = (conv: string, patch: ContactPatch): Promise<Record<string, string>> => callMethod(p('update_contact'), { conv, ...patch })

export const tagAttribution = (conv: string, adId: string, postId: string): Promise<{ ad_id: string; post_id: string }> =>
  callMethod(p('tag_attribution'), { conv, ad_id: adId, post_id: postId })

export const sendPaymentLink = (conv: string, amount: string, orderRef: string): Promise<{ order_code: string; checkout_url: string }> =>
  callMethod(p('send_payment_link'), { conv, amount, order_ref: orderRef })

export const channelOverview = (): Promise<{ channels: ChannelStatus[] }> => callMethod(p('channel_overview'), {})

export const saveChannelAccount = (data: { channel: Channel; account_id: string; display_name: string; enabled: boolean; note?: string }, name = ''): Promise<{ name: string }> =>
  callMethod(p('save_channel_account'), { data: { ...data, enabled: data.enabled ? '1' : '0' }, name })

export const deleteChannelAccount = (name: string): Promise<{ deleted: boolean }> => callMethod(p('delete_channel_account'), { name })

export const listAdSpend = (dateFrom = '', dateTo = '', channel = ''): Promise<AdSpendReport> =>
  callMethod<AdSpendReport>(p('list_ad_spend'), { date_from: dateFrom, date_to: dateTo, channel })

export const saveAdSpend = (data: AdSpendInput): Promise<{ name: string; created: boolean }> => callMethod(p('save_ad_spend'), { data })

export const deleteAdSpend = (name: string): Promise<{ deleted: boolean }> => callMethod(p('delete_ad_spend'), { name })

export const syncAdSpend = (preset: 'today' | 'yesterday'): Promise<{ created: number; updated: number }> => callMethod(p('sync_ad_spend'), { date_preset: preset })

export const listPosts = (): Promise<FbPostRow[]> => callMethod<FbPostRow[]>(p('list_posts'), {})

export const syncPosts = (): Promise<{ created: number; updated: number }> => callMethod(p('sync_posts'), {})

export const setPostTopic = (name: string, topic: string): Promise<{ topic: string }> => callMethod(p('set_post_topic'), { name, topic })

export const postComments = (postId: string): Promise<FbComment[]> => callMethod<FbComment[]>(p('post_comments'), { post_id: postId })
