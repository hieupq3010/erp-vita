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
  participants: Record<string, MeetingRole>
  agenda: AgendaItem[]
  minutes: string
  action_items: ActionItem[]
  /** action id -> mã việc đã sinh (rỗng nếu module việc tắt). */
  created: Record<string, string>
  overdue: string[]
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
}

export interface Conflict {
  kind: 'room' | 'person'
  resource: string
  other_id: string
}

export interface CreateEventResult {
  created: boolean
  name?: string
  conflicts: Conflict[]
}
