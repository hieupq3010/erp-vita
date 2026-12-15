import { callMethod } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { Board, DeadlineRequest, ItemStatus } from './types'

const p = (fn: string): string => methodPath('mod_projects', `projects.${fn}`)

export interface ProjectCard {
  name: string
  title: string
  manager: string | null
  status: string
  due_date: string | null
  progress: number
  items: number
  done_items: number
  involved: boolean
  next_milestone: { title: string; due: string } | null
  late_milestones: number
  high_risks: number
}

export interface ProjectOverview {
  kpi: { total: number; active: number; late_milestones: number; high_risks: number }
  projects: ProjectCard[]
}

export interface WbsRow {
  name: string
  code: string
  depth: number
  title: string
  status: ItemStatus
  progress: number
  is_milestone: boolean
  start: string | null
  due: string | null
  is_group: boolean
}

export interface GanttBar {
  name: string
  code: string
  title: string
  depth: number
  left_pct: string
  width_pct: string
  progress: number
  is_milestone: boolean
  status: ItemStatus
  late: boolean
}

export interface Gantt {
  from: string | null
  to: string | null
  days: number
  today_pct: string | null
  bars: GanttBar[]
}

export interface Milestone {
  name: string
  title: string
  due_date: string | null
  status: ItemStatus
  late: boolean
  soon: boolean
  assignee: string | null
  deadline_request: DeadlineRequest | null
  can_decide: boolean
  suggestion: { new_due: string; late_children: number; max_late_days: number; reason: string } | null
}

export type RiskLevel = 'high' | 'medium' | 'low'

export interface Risk {
  name: string
  title: string
  description: string
  probability: number
  impact: number
  score: number
  level: RiskLevel
  status: 'Open' | 'Mitigating' | 'Closed'
  mitigation: string
  risk_owner: string
  next_statuses: string[]
}

export interface ProjectDetail {
  project: {
    name: string
    title: string
    manager: string | null
    sponsor: string
    chat_channel: string
    status: string
    due_date: string | null
    description: string
    members: string[]
    progress: number
  }
  wbs: WbsRow[]
  gantt: Gantt
  milestones: Milestone[]
  risks: Risk[]
  board: Board
}

export interface WizardTemplate {
  id: string
  label: string
  groups: number
}

export interface NewProject {
  title: string
  template: string
  manager: string
  start_date: string
  due_date: string
  description: string
  members: string[]
  sponsor: string
}

export const fetchOverview = (): Promise<ProjectOverview> => callMethod<ProjectOverview>(p('overview'), {})
export const fetchDetail = (name: string): Promise<ProjectDetail> => callMethod<ProjectDetail>(p('project_detail'), { name })
export async function fetchTemplates(): Promise<WizardTemplate[]> {
  return (await callMethod<{ templates: WizardTemplate[] }>(p('wizard_options'), {})).templates
}
export const createProject = (v: NewProject): Promise<{ name: string; items: number }> => callMethod<{ name: string; items: number }>(p('create_from_template'), { ...v })
export const openProjectChannel = (project: string): Promise<{ channel: string; members: string[] }> =>
  callMethod<{ channel: string; members: string[] }>(p('open_project_channel'), { project })
export const addRisk = (project: string, title: string, probability: number, impact: number, mitigation: string): Promise<{ name: string }> =>
  callMethod<{ name: string }>(p('add_risk'), { project, title, probability, impact, mitigation })
export const setRiskStatus = (name: string, status: string): Promise<{ name: string }> => callMethod<{ name: string }>(p('set_risk_status'), { name, status })
export const requestExtension = (name: string, newDue: string, reason: string): Promise<{ name: string }> =>
  callMethod<{ name: string }>(p('request_extension'), { name, new_due: newDue, reason })
export const decideExtension = (name: string, approve: boolean): Promise<{ name: string }> => callMethod<{ name: string }>(p('decide_extension'), { name, approve: approve ? 1 : 0 })

export const RISK_LEVEL_LABEL: Readonly<Record<RiskLevel, string>> = { high: 'Cao', medium: 'Trung bình', low: 'Thấp' }
export const RISK_STATUS_LABEL: Readonly<Record<string, string>> = { Open: 'Mở', Mitigating: 'Đang xử lý', Closed: 'Đã đóng' }
export const ITEM_STATUS_LABEL: Readonly<Record<string, string>> = { Open: 'Mở', Working: 'Đang làm', 'Pending Review': 'Chờ duyệt', Completed: 'Xong', Cancelled: 'Đã hủy' }

/** Số ngày chênh (due - today) để ghi nhãn "còn n ngày"/"trễ n ngày". */
function daysFrom(today: Date, iso: string): number {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`)
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  return Math.round((d.getTime() - t.getTime()) / 86_400_000)
}

export function dueLabel(today: Date, iso: string | null): string {
  if (iso === null) return 'Chưa đặt hạn'
  const n = daysFrom(today, iso)
  return n === 0 ? 'Hôm nay' : n > 0 ? `Còn ${n} ngày` : `Trễ ${-n} ngày`
}
