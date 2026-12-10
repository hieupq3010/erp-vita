import type { IconName } from './iconRegistry'

export interface ShellApp {
  readonly id: string
  readonly label: string
  readonly desc: string
  readonly category: string
  readonly icon: IconName
  readonly color: string
  readonly entry: string
}

export interface ShellMenuItem {
  readonly label: string
  readonly route: string
  readonly icon: IconName
}

export interface ShellMenuGroup {
  readonly title: string
  readonly items: readonly ShellMenuItem[]
}

export interface ShellCreate {
  readonly label: string
  readonly route: string
}

export interface ShellNotice {
  readonly id: string
  readonly text: string
  readonly route: string
}

export interface ShellSearchItem {
  readonly label: string
  readonly route: string
  readonly group: string
}
