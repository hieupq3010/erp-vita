export type ChannelKind = 'CHANNEL' | 'GROUP' | 'DM'
export type MeetingRole = 'CHAIR' | 'SECRETARY' | 'PRESENTER' | 'ATTENDEE'

export interface Channel {
  name: string
  title: string
  kind: ChannelKind
  members: string[]
  unread: number
}

export interface ChatMessage {
  name: string
  seq: number
  sender: string
  body: string
  creation: string
  parent_seq: number
  task_ref: string
  replies: number
}

export interface ThreadItem {
  channel: string
  channel_title: string
  kind: ChannelKind
  root_seq: number
  root_sender: string
  root_body: string
  replies: number
  last_seq: number
  unread: number
  participants: string[]
}

export interface AgendaItem {
  title: string
  presenter: string
  minutes: number
  conclusion: string
}

export interface ActionItem {
  id: string
  text: string
  assignee: string
  due: string | null
}

export interface MeetingSummary {
  name: string
  title: string
  status: 'DRAFT' | 'FINAL' | 'CANCELLED'
  starts_at: string
}

export interface MeetingDetail extends MeetingSummary {
  organizer: string
  ends_at: string
  room: string
  meeting_link?: string
  remind_minutes?: number
  calendar_event?: string
  participants: Record<string, MeetingRole>
  agenda: AgendaItem[]
  minutes: string
  action_items: ActionItem[]
  /** action id -> mã việc đã sinh (rỗng nếu module việc tắt). */
  created: Record<string, string>
  overdue: string[]
  /** action id -> trạng thái việc đã sinh (đồng bộ từ module Dự án). */
  task_status?: Record<string, string>
  done_items?: string[]
}

export interface FinalizeResult {
  name: string
  created: Record<string, string>
  pending: string[]
}

export interface CalendarEvent {
  id: string
  title: string
  start: string
  end: string
  /** Riêng tư và người xem không được mời: chỉ thấy "Bận". */
  busy_only: boolean
  /** MEETING | BUSY | TASK | OTHER; BUSY khi người xem chỉ thấy "Bận". */
  kind?: string
  /** Người xem là chủ trì hoặc được mời. */
  mine?: boolean
  room?: string
  /** NONE | DAILY | WEEKLY | MONTHLY. */
  recurrence?: string
}

export interface EventReminder {
  id: string
  title: string
  start: string
  room: string
  minutes_left: number
}

export interface Conflict {
  kind: 'room' | 'person'
  resource: string
  /** null khi sự kiện kia là riêng tư và người xem không phải chủ/người được mời (chỉ thấy giờ + BUSY). */
  other_id: string | null
  event_id?: string | null
  start?: string
  end?: string
  status?: 'CONFLICT' | 'BUSY'
  is_private?: boolean
}

export interface CreateEventResult {
  created: boolean
  name?: string
  conflicts: Conflict[]
}

export type RsvpAnswer = 'YES' | 'MAYBE' | 'NO'

export interface EventDetail {
  name: string
  title: string
  organizer: string
  start: string
  end: string
  room: string
  kind: string
  status: string
  attendees: { user: string; answer: RsvpAnswer | '' }[]
  my_answer: RsvpAnswer | ''
  can_rsvp: boolean
}

export interface MeetingRoom {
  name: string
  capacity: number
}

export interface CreateMeetingResult {
  created: boolean
  name?: string
  event?: string
  conflicts: Conflict[]
  capacity_warning: { room: string; capacity: number; count: number } | null
}
