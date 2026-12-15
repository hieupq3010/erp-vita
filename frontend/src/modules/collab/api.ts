import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type {
  ActionItem,
  CalendarEvent,
  Channel,
  ChatMessage,
  Conflict,
  CreateEventResult,
  CreateMeetingResult,
  EventDetail,
  EventReminder,
  FinalizeResult,
  MeetingDetail,
  MeetingRole,
  MeetingRoom,
  MeetingSummary,
  RsvpAnswer,
  ThreadItem,
} from './types'

const p = (fn: string): string => methodPath('mod_collab', `collab.${fn}`)

export function listChannels(): Promise<Channel[]> {
  return callMethod<Channel[]>(p('list_channels'), {})
}

export function findOrCreateDm(other: string): Promise<{ name: string; created: boolean }> {
  return callMethod(p('find_or_create_dm'), { other })
}

export function messages(channel: string, afterSeq = 0): Promise<ChatMessage[]> {
  return callMethod<ChatMessage[]>(p('messages'), { channel, after_seq: afterSeq })
}

export function postMessage(channel: string, body: string, parentSeq = 0): Promise<{ channel: string; seq: number; parent_seq: number }> {
  return callMethod(p('post_message'), { channel, body, parent_seq: parentSeq })
}

export function listThreads(): Promise<ThreadItem[]> {
  return callMethod<ThreadItem[]>(p('list_threads'), {})
}

export function createTaskFromMessage(channel: string, seq: number, assignee = '', dueDate = ''): Promise<{ task: string; created: boolean }> {
  return callMethod(p('create_task_from_message'), { channel, seq, assignee, due_date: dueDate })
}

export function markRead(channel: string, seq: number): Promise<{ last_read: number }> {
  return callMethod(p('mark_read'), { channel, seq })
}

export function listMeetings(): Promise<MeetingSummary[]> {
  return callMethod<MeetingSummary[]>(p('list_meetings'), {})
}

export function createMeeting(m: {
  title: string
  startsAt: string
  endsAt: string
  room: string
  meetingLink: string
  remindMinutes: number
  participants: Record<string, MeetingRole>
  agenda: { title: string; presenter: string; minutes: number; conclusion: string }[]
}): Promise<CreateMeetingResult> {
  return callMethod(p('create_meeting'), {
    title: m.title, starts_at: m.startsAt, ends_at: m.endsAt, room: m.room, meeting_link: m.meetingLink,
    remind_minutes: m.remindMinutes, participants: m.participants, agenda: m.agenda,
  })
}

export function listRooms(): Promise<MeetingRoom[]> {
  return callMethod<MeetingRoom[]>(p('list_rooms'), {})
}

export function getMeeting(name: string): Promise<MeetingDetail> {
  return callMethod<MeetingDetail>(p('get_meeting'), { name })
}

/** Không ghi DB. */
export function simulateFinalize(name: string, minutes: string, actionItems: ActionItem[]): Promise<{ would_create: string[] }> {
  return callMethod(p('simulate_finalize'), { name, minutes, action_items: actionItems })
}

/** Idempotent theo action item id: bấm lại không sinh việc trùng. */
export function finalizeMinutes(name: string, minutes: string, actionItems: ActionItem[]): Promise<FinalizeResult> {
  return callMethod<FinalizeResult>(p('finalize_minutes'), { name, minutes, action_items: actionItems })
}

export function listEvents(start: string, end: string): Promise<CalendarEvent[]> {
  return callMethod<CalendarEvent[]>(p('list_events'), { start, end })
}

export function freeBusy(users: string[], start: string, end: string): Promise<Record<string, { start: string; end: string }[]>> {
  return callMethod(p('free_busy'), { users, start, end })
}

export function myReminders(): Promise<EventReminder[]> {
  return callMethod<EventReminder[]>(p('my_reminders'), {})
}

export function checkConflicts(startsAt: string, endsAt: string, attendees: string[], room = ''): Promise<Conflict[]> {
  return callMethod<Conflict[]>(p('check_conflicts'), { starts_at: startsAt, ends_at: endsAt, attendees, room })
}

export function createEvent(
  title: string,
  startsAt: string,
  endsAt: string,
  opts: { visibility: 'PRIVATE' | 'PUBLIC'; attendees: string[]; room: string; force: boolean; kind?: string; recurrence?: string; recurUntil?: string; remindMinutes?: number },
): Promise<CreateEventResult> {
  return callMethod<CreateEventResult>(p('create_event'), {
    recurrence: opts.recurrence ?? 'NONE',
    recur_until: opts.recurUntil ?? '',
    remind_minutes: opts.remindMinutes ?? 15,
    kind: opts.kind ?? 'MEETING',
    title,
    starts_at: startsAt,
    ends_at: endsAt,
    visibility: opts.visibility,
    attendees: opts.attendees,
    room: opts.room,
    force: opts.force ? 1 : 0,
  })
}


/** Id lần lặp có dạng `MÃ#ngày`: chỉ lấy mã sự kiện gốc. */
const baseId = (id: string): string => id.split('#')[0] ?? id

export function getEvent(id: string): Promise<EventDetail> {
  return callMethod<EventDetail>(p('get_event'), { name: baseId(id) })
}

export function rsvp(id: string, answer: RsvpAnswer): Promise<{ name: string; answer: RsvpAnswer }> {
  return callMethod(p('rsvp'), { name: baseId(id), answer })
}
