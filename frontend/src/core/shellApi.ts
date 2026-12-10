import { callMethod, callRead } from './api'

const S = 'vita_erp.vita_core.shell_api.'

interface SearchHit {
  kind: string
  label: string
  title: string
  subtitle: string
  route: string
  name: string
}

interface SearchResult {
  query: string
  hits: SearchHit[]
  groups: Record<string, number>
}

export interface HomeBlock {
  id: string
  title: string
  module: string
  count: number
  alert?: number
  icon?: string
  amount?: string
  route: string
  items: { label: string; sub: string; route: string }[]
}

export interface HomeAction {
  id: string
  label: string
  route: string
  icon: string
}

interface HomeData {
  blocks: HomeBlock[]
  actions: HomeAction[]
  personas: string[]
  generated: string
}

export interface MenuConfig {
  position: string
  items: { route: string; hidden: boolean }[]
  mobile_pins: string[]
}

export interface AccountProfile {
  user: string
  full_name: string
  email: string
  mobile_no: string
  bio: string
  designation: string
  department: string
  avatar: string
}

export interface SeenState {
  seen_by: { user: string; seen_at: string }[]
  mine: boolean
}

export const globalSearch = (q: string): Promise<SearchResult> => callRead<SearchResult>(`${S}global_search`, { q })
export const homeBlocks = (): Promise<HomeData> => callRead<HomeData>(`${S}home_blocks`)
export const getPins = (): Promise<{ pinned: string[] }> => callRead<{ pinned: string[] }>(`${S}get_pins`)
export const setPins = (pinned: string[]): Promise<{ pinned: string[] }> => callMethod(`${S}set_pins`, { pinned })
export const myMenuConfig = (): Promise<MenuConfig> => callRead<MenuConfig>(`${S}my_menu_config`)
export const getMenuConfig = (position: string): Promise<MenuConfig> => callRead<MenuConfig>(`${S}get_menu_config`, { position })
export const saveMenuConfig = (position: string, items: MenuConfig['items'], mobilePins: string[]): Promise<MenuConfig> =>
  callMethod(`${S}save_menu_config`, { position, items, mobile_pins: mobilePins })
export const accountProfile = (): Promise<AccountProfile> => callRead<AccountProfile>(`${S}account_profile`)
export const updateProfile = (fields: { mobile_no: string; bio: string }): Promise<AccountProfile> => callMethod(`${S}update_profile`, { fields })
export const changePassword = (oldPassword: string, newPassword: string): Promise<{ changed: boolean }> =>
  callMethod(`${S}change_password`, { old_password: oldPassword, new_password: newPassword })
export const uploadAvatar = (content: string): Promise<AccountProfile> => callMethod(`${S}upload_avatar`, { content })
export const removeAvatar = (): Promise<AccountProfile> => callMethod(`${S}remove_avatar`)
export const resetMenuConfig = (position = ''): Promise<{ position: string; reset: number }> => callMethod(`${S}reset_menu_config`, { position })
export const logoutOtherDevices = (): Promise<{ done: boolean }> => callMethod(`${S}logout_other_devices`)
export const markSeen = (refDoctype: string, refName: string): Promise<{ seen: boolean }> => callMethod(`${S}mark_seen`, { ref_doctype: refDoctype, ref_name: refName })
export const seenState = (refDoctype: string, refName: string): Promise<SeenState> => callRead<SeenState>(`${S}seen_state`, { ref_doctype: refDoctype, ref_name: refName })

export interface NoteEntry {
  name: string
  author: string
  content: string
  at: string
  mine: boolean
}
export const listNotes = (refDoctype: string, refName: string): Promise<{ items: NoteEntry[] }> =>
  callRead(`${S}list_notes`, { ref_doctype: refDoctype, ref_name: refName })
export const postNote = (refDoctype: string, refName: string, content: string): Promise<NoteEntry> =>
  callMethod(`${S}post_note`, { ref_doctype: refDoctype, ref_name: refName, content })
export const editNote = (name: string, content: string): Promise<NoteEntry> => callMethod(`${S}edit_note`, { name, content })
export const deleteNote = (name: string): Promise<{ deleted: boolean }> => callMethod(`${S}delete_note`, { name })
