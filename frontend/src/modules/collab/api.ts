import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type {
  ActionItem,
  CalendarEvent,
  Channel,
  ChatMessage,
  Conflict,
  CreateEventResult,
  FinalizeResult,
  MeetingDetail,
  MeetingSummary,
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

export function postMessage(channel: string, body: string): Promise<{ channel: string; seq: number }> {
  return callMethod(p('post_message'), { channel, body })
}

export function markRead(channel: string, seq: number): Promise<{ last_read: number }> {
  return callMethod(p('mark_read'), { channel, seq })
}

export function listMeetings(): Promise<MeetingSummary[]> {
  return callMethod<MeetingSummary[]>(p('list_meetings'), {})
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

export function checkConflicts(startsAt: string, endsAt: string, attendees: string[], room = ''): Promise<Conflict[]> {
  return callMethod<Conflict[]>(p('check_conflicts'), { starts_at: startsAt, ends_at: endsAt, attendees, room })
}

export function createEvent(
  title: string,
  startsAt: string,
  endsAt: string,
  opts: { visibility: 'PRIVATE' | 'PUBLIC'; attendees: string[]; room: string; force: boolean },
): Promise<CreateEventResult> {
  return callMethod<CreateEventResult>(p('create_event'), {
    title,
    starts_at: startsAt,
    ends_at: endsAt,
    visibility: opts.visibility,
    attendees: opts.attendees,
    room: opts.room,
    force: opts.force ? 1 : 0,
  })
}

export function rsvp(name: string, answer: 'YES' | 'NO' | 'MAYBE'): Promise<{ answer: string }> {
  return callMethod(p('rsvp'), { name, answer })
}
