import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  COLUMN_ORDER,
  LOST_STATUSES,
  WON_STATUSES,
  canDrag,
  canDropOn,
  columnOfCard,
  columnOfStatus,
  countBySla,
  deadlineTone,
  defaultStatus,
  needsResult,
  statusChoices,
  totalCards,
} from '../../modules/tender_kanban/logic'
import { tender_kanbanRoutes } from '../../modules/tender_kanban/routes'
import type { Board, ColumnKey, TenderCard } from '../../modules/tender_kanban/types'

const card = (over: Partial<TenderCard> = {}): TenderCard => ({
  name: 'T1',
  tender_name: 'Gói 1',
  customer: 'BV A',
  status: 'Chuẩn bị hồ sơ',
  giai_doan: '',
  bid_close: null,
  handler: '',
  phu_trach: '',
  sales_person: '',
  notice_no: '',
  bid_value: null,
  guarantee_amount: null,
  restricted: false,
  deadline: { kind: 'none', text: '' },
  sla: 'none',
  ...over,
})

describe('cột và quyền kéo', () => {
  it('10 status đều thuộc một trong 6 cột', () => {
    const all = ['Theo dõi kế hoạch', 'Mời thầu', 'Chuẩn bị hồ sơ', 'Đã nộp', 'Mở thầu & Đánh giá', ...WON_STATUSES, ...LOST_STATUSES]
    expect(all).toHaveLength(10)
    for (const s of all) expect(COLUMN_ORDER).toContain(columnOfStatus(s))
    expect(columnOfStatus('lạ')).toBeNull()
  })

  it('cột 5 chỉ là giai đoạn kéo tay của Mở thầu', () => {
    expect(columnOfCard(card({ status: 'Mở thầu & Đánh giá' }))).toBe('mo_thau')
    expect(columnOfCard(card({ status: 'Mở thầu & Đánh giá', giai_doan: 'Kết quả lựa chọn nhà thầu' }))).toBe('ket_qua')
  })

  it('xem rút gọn hoặc không có quyền ghi thì không kéo được', () => {
    expect(canDrag(card({ restricted: true }), true)).toBe(false)
    expect(canDrag(card(), false)).toBe(false)
    expect(canDrag(card(), true)).toBe(true)
  })

  it('không thả vào cột đang đứng, trừ Thắng/Thua (đổi kết quả)', () => {
    expect(canDropOn(card(), 'chuan_bi', true)).toBe(false)
    expect(canDropOn(card(), 'nop_thau', true)).toBe(true)
    expect(canDropOn(card({ status: 'Trượt' }), 'thang_thua', true)).toBe(true)
    expect(canDropOn(card({ status: 'lạ' }), 'nop_thau', true)).toBe(false)
  })

  it('thả được đâu thì không bao giờ ra ngoài 6 cột (property)', () => {
    const statuses = [...Object.keys({ 'Theo dõi kế hoạch': 1, 'Mời thầu': 1, 'Chuẩn bị hồ sơ': 1, 'Đã nộp': 1, 'Mở thầu & Đánh giá': 1 }), ...WON_STATUSES, ...LOST_STATUSES]
    fc.assert(
      fc.property(fc.constantFrom(...statuses), fc.constantFrom(...COLUMN_ORDER), fc.boolean(), (s, col, w) => {
        const ok = canDropOn(card({ status: s }), col as ColumnKey, w)
        if (ok) {
          expect(w).toBe(true)
          expect(columnOfStatus(s)).not.toBeNull()
        }
      }),
    )
  })

  it('chọn kết quả Thắng/Thua', () => {
    expect(needsResult('thang_thua')).toBe(true)
    expect(needsResult('nop_thau')).toBe(false)
    expect(defaultStatus('thang')).toBe('Trúng toàn bộ')
    expect(defaultStatus('thua')).toBe('Trượt')
    expect(statusChoices('thua')).toEqual(['Trượt', 'Hủy thầu'])
  })
})

describe('hiển thị', () => {
  it('tông nhãn hạn', () => {
    expect(deadlineTone('overdue')).toBe('late')
    expect(deadlineTone('orange')).toBe('warn')
    expect(deadlineTone('date')).toBe('plain')
    expect(deadlineTone('hidden')).toBe('hidden')
  })

  it('đếm thẻ và SLA', () => {
    const board: Board = {
      filters: { kinds: [], sla: [] },
      columns: [
        { key: 'thong_bao', label: 'a', color: 'gray', cards: [card({ sla: 'overdue' }), card({ sla: 'later' })] },
        { key: 'chuan_bi', label: 'b', color: 'blue', cards: [card({ sla: 'overdue' })] },
      ],
    }
    expect(totalCards(board)).toBe(3)
    expect(countBySla(board)).toMatchObject({ overdue: 2, later: 1, none: 0 })
  })

  it('route nằm dưới /vita, gắn module', () => {
    for (const r of tender_kanbanRoutes) {
      expect(r.path.startsWith('/vita/')).toBe(true)
      expect(r.meta).toMatchObject({ module: 'mod_tender_kanban' })
    }
  })
})
