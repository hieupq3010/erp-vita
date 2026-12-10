import { describe, expect, it } from 'vitest'
import { MODULE_IDS } from '../../src/core/access'
import { APPS, visibleMenu } from '../../src/core/apps'
import { NAV } from '../../src/core/nav'
import { ACTION_ICONS, ICON_MAP, ICON_SIZES, ICON_STROKE, MODULE_ICONS, TAB_ICONS, isIconName } from '../../src/design-system/iconRegistry'

const ALL_PERMS = ['read', 'create', 'write', 'delete', 'approve', 'export', 'manage_config', 'lock_unlock']
const everything = {
  user: 'test@vita',
  modules: Object.fromEntries(MODULE_IDS.map((m) => [m, true])),
  permissions: Object.fromEntries(MODULE_IDS.map((m) => [m, ALL_PERMS])),
}

describe('iconRegistry: không mục menu / module / hành động nào thiếu icon', () => {
  it('mọi icon trong registry là component Lucide dựng được (không rỗng)', () => {
    const entries = Object.entries(ICON_MAP)
    expect(entries.length).toBeGreaterThan(100)
    for (const [name, comp] of entries) expect(comp, `icon "${name}" rỗng`).toBeTruthy()
  })

  it('phủ đủ 22 module', () => {
    expect(MODULE_IDS).toHaveLength(22)
    for (const id of MODULE_IDS) {
      const icon = MODULE_ICONS[id]
      expect(icon, `module ${id} thiếu icon`).toBeDefined()
      expect(isIconName(icon)).toBe(true)
    }
    expect(Object.keys(MODULE_ICONS).sort()).toEqual([...MODULE_IDS].sort())
  })

  it('mọi ô ứng dụng (APPS) có icon hợp lệ và màu token', () => {
    expect(APPS.length).toBeGreaterThan(0)
    for (const a of APPS) {
      expect(isIconName(a.icon), `app ${a.id}`).toBe(true)
      expect(a.color).toMatch(/^--[a-z0-9-]+$/)
    }
  })

  it('mọi mục sub-sidebar (mọi app, mọi nhóm) có icon hợp lệ', () => {
    let total = 0
    for (const a of APPS) {
      const groups = visibleMenu(a, everything)
      expect(groups.length, `app ${a.id} không có menu nào dưới quyền đầy đủ`).toBeGreaterThan(0)
      for (const g of groups) {
        for (const it of g.items) {
          total += 1
          expect(isIconName(it.icon), `${a.id} > ${g.title} > ${it.label}`).toBe(true)
        }
      }
    }
    expect(total).toBeGreaterThan(50)
  })

  it('mọi mục điều hướng NAV thuộc module đã có icon', () => {
    for (const n of NAV) expect(MODULE_ICONS[n.module], `NAV ${n.id}`).toBeDefined()
  })

  it('hành động chuẩn (Tạo, Sửa, Duyệt, Từ chối, Xuất Excel, In, Lọc, Kéo thả, Cài đặt) đều có icon', () => {
    for (const k of ['create', 'edit', 'approve', 'reject', 'exportExcel', 'print', 'filter', 'drag', 'settings'] as const) {
      expect(isIconName(ACTION_ICONS[k]), `hành động ${k}`).toBe(true)
    }
    for (const [k, v] of Object.entries(ACTION_ICONS)) expect(isIconName(v), `hành động ${k}`).toBe(true)
  })

  it('tab con thường gặp có icon hợp lệ', () => {
    for (const [k, v] of Object.entries(TAB_ICONS)) expect(isIconName(v), `tab ${k}`).toBe(true)
  })

  it('chuẩn nét 1.75 và các cỡ 16/18/20', () => {
    expect(ICON_STROKE).toBe(1.75)
    expect([...ICON_SIZES]).toEqual([16, 18, 20])
  })

  it('app luôn có các mục menu khác nhau theo icon cho nhóm nhiều mục (không dùng một icon cho cả nhóm)', () => {
    for (const a of APPS) {
      for (const g of visibleMenu(a, everything)) {
        if (g.items.length < 4) continue
        const distinct = new Set(g.items.map((i) => i.icon)).size
        expect(distinct, `${a.id} > ${g.title}`).toBeGreaterThanOrEqual(3)
      }
    }
  })
})
