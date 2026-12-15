import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'

const o = (fn: string): string => methodPath('mod_crm', `crm_ops.${fn}`)

export interface Ticket {
  name: string
  customer: string
  subject: string
  ticket_type: string
  priority: string
  status: string
  technician: string
  device: string
  scheduled_on: string
  description: string
  resolution: string
  resolved_on: string
  deal: string
  owner: string
  modified: string
  next?: string[]
}

export const TICKET_TYPES: Record<string, string> = { INSTALL: 'Lắp đặt', REPAIR: 'Sửa chữa', MAINTENANCE: 'Bảo trì', TRAINING: 'Đào tạo', OTHER: 'Khác' }
export const TICKET_PRIORITIES: Record<string, string> = { LOW: 'Thấp', NORMAL: 'Thường', HIGH: 'Cao', URGENT: 'Khẩn' }
export const TICKET_STATES: Record<string, string> = { NEW: 'Mới', ASSIGNED: 'Đã giao', IN_PROGRESS: 'Đang xử lý', RESOLVED: 'Đã xử lý', CLOSED: 'Đã đóng', CANCELLED: 'Đã huỷ' }

export function listTickets(scope: 'all' | 'mine' | 'opened', status = '', customer = ''): Promise<Ticket[]> {
  return callMethod<Ticket[]>(o('list_tickets'), { scope, status, customer })
}
export function getTicket(name: string): Promise<Ticket> {
  return callMethod<Ticket>(o('get_ticket'), { name })
}
export function createTicket(fields: Record<string, string>): Promise<Ticket> {
  return callMethod<Ticket>(o('create_ticket'), { fields })
}
export function setTicketStatus(name: string, status: string, technician = '', resolution = ''): Promise<Ticket> {
  return callMethod<Ticket>(o('set_ticket_status'), { name, status, technician, resolution })
}

export function setSalesTarget(salesPerson: string, periodType: 'QUARTER' | 'MONTH' | 'YEAR', year: number, index: number, amount: string): Promise<{ name: string }> {
  return callMethod(o('set_sales_target'), { sales_person: salesPerson, period_type: periodType, year, index, amount })
}

// ---------------------------------------------------------------- lead
export interface LeadOutcome {
  name: string
  channel: string
  result: string
  note: string
  next_action_date: string
  logged_by: string
  creation: string
}
export interface DutyUser {
  user: string
  since: string
  open_leads: number
}
export const CHANNELS: Record<string, string> = { CALL: 'Gọi điện', ZALO: 'Zalo', EMAIL: 'Email', VISIT: 'Gặp trực tiếp', OTHER: 'Khác' }
export const RESULTS: Record<string, string> = { NO_ANSWER: 'Không nghe máy', CALL_BACK: 'Hẹn gọi lại', INTERESTED: 'Quan tâm', NOT_INTERESTED: 'Chưa có nhu cầu', QUOTED: 'Đã gửi báo giá', WRONG_NUMBER: 'Sai số' }

export const setLeadTags = (name: string, tags: string[]): Promise<{ name: string; tags: string[] }> => callMethod(o('set_lead_tags'), { name, tags: JSON.stringify(tags) })
export const logLeadOutcome = (name: string, channel: string, result: string, note: string, nextActionDate: string): Promise<{ status: string }> =>
  callMethod(o('log_lead_outcome'), { name, channel, result, note, next_action_date: nextActionDate })
export const listLeadOutcomes = (name: string): Promise<LeadOutcome[]> => callMethod<LeadOutcome[]>(o('list_lead_outcomes'), { name })
export const myDuty = (): Promise<{ on_duty: boolean; since: string }> => callMethod(o('my_duty'))
export const setDuty = (onDuty: boolean): Promise<{ on_duty: boolean; since: string }> => callMethod(o('set_duty'), { on_duty: onDuty ? 1 : 0 })
export const listOnDuty = (): Promise<DutyUser[]> => callMethod<DutyUser[]>(o('list_on_duty'))
export const autoAssignLead = (name: string): Promise<{ lead_owner: string }> => callMethod(o('auto_assign_lead'), { name })
export const reassignLead = (name: string, toUser: string): Promise<{ lead_owner: string }> => callMethod(o('reassign_lead'), { name, to_user: toUser })

// ---------------------------------------------------------------- khách
export interface CustomerOps {
  name: string
  customer_name: string
  customer_type: string
  tax_id: string
  mobile_no: string
  customer_group: string
  open_deals: number
  idle_days: number | string | null
  owner_user: string
  ownership: string
  valid_until: string
  mine: boolean
  care: string[]
}
export interface SegmentRule {
  field: string
  op: string
  value: string
}
export interface Segment {
  name: string
  segment_name: string
  description: string
  rules: SegmentRule[]
  is_shared: boolean
  mine: boolean
}
export interface ChangeRequest {
  name: string
  customer: string
  field_name: string
  old_value: string
  new_value: string
  reason: string
  status: string
  decided_by: string
  decision_note: string
  owner: string
  mine: boolean
  creation: string
}
export const SENSITIVE: Record<string, string> = { tax_id: 'Mã số thuế', mobile_no: 'Điện thoại', email_id: 'Email', customer_type: 'Loại khách' }
export const SEGMENT_FIELDS: Record<string, string> = { open_deals: 'Số deal đang mở', won_deals: 'Số deal đã thắng', idle_days: 'Số ngày không tương tác', has_tax_id: 'Có mã số thuế', customer_type: 'Loại khách', customer_group: 'Nhóm khách', ownership: 'Tình trạng sở hữu' }
export const SEGMENT_OPS: Record<string, string> = { eq: '=', ne: '≠', gte: '≥', lte: '≤', contains: 'chứa' }
export const OWNERSHIP_LABEL: Record<string, string> = { NONE: 'Chưa có chủ', ACTIVE: 'Đang chăm', EXPIRING: 'Sắp hết hạn', EXPIRED: 'Hết hạn', RELEASED: 'Đã nhả' }

export const customersByTab = (tab: string, search = ''): Promise<CustomerOps[]> => callMethod<CustomerOps[]>(o('customers_by_tab'), { tab, search })
export const listSegments = (): Promise<Segment[]> => callMethod<Segment[]>(o('list_segments'))
export const saveSegment = (segmentName: string, rules: SegmentRule[], description: string, shared: boolean): Promise<{ name: string }> =>
  callMethod(o('save_segment'), { segment_name: segmentName, rules: JSON.stringify(rules), description, is_shared: shared ? 1 : 0 })
export const deleteSegment = (name: string): Promise<{ deleted: boolean }> => callMethod(o('delete_segment'), { name })
export const previewSegment = (rules: SegmentRule[]): Promise<{ count: number; total: number }> => callMethod(o('preview_segment'), { rules: JSON.stringify(rules) })
export const segmentCustomers = (name: string): Promise<{ count: number; total: number; customers: { name: string; customer_name: string }[] }> => callMethod(o('segment_customers'), { name })
export const assignCustomerOwner = (customer: string, ownerUser = '', days = ''): Promise<{ owner_user: string; valid_until: string }> => callMethod(o('assign_customer_owner'), { customer, owner_user: ownerUser, days })
export const extendCustomerOwner = (customer: string, days = ''): Promise<{ valid_until: string }> => callMethod(o('extend_customer_owner'), { customer, days })
export const releaseCustomerOwner = (customer: string): Promise<{ released: boolean }> => callMethod(o('release_customer_owner'), { customer })
export const requestCustomerChange = (customer: string, field: string, newValue: string, reason: string): Promise<{ name: string }> => callMethod(o('request_customer_change'), { customer, field, new_value: newValue, reason })
export const listCustomerChanges = (status = ''): Promise<ChangeRequest[]> => callMethod<ChangeRequest[]>(o('list_customer_changes'), { status })
export const decideCustomerChange = (name: string, approve: boolean, note = ''): Promise<{ status: string }> => callMethod(o('decide_customer_change'), { name, approve: approve ? 1 : 0, note })

interface InlineCustomerResult {
  status: 'CREATED' | 'DUPLICATES'
  name?: string
  customer_name?: string
  province?: string
  matches?: { customer: string; reasons: string[] }[]
}
export const createCustomerInline = (fields: Record<string, string>, force = false): Promise<InlineCustomerResult> => callMethod(o('create_customer_inline'), { fields: JSON.stringify(fields), force: force ? 1 : 0 })
export const listProvinces = (): Promise<string[]> => callMethod<string[]>(o('list_provinces'), {})
