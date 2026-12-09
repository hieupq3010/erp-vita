/** Số ngày công tác tối đa một yêu cầu (mirror backend submit_business_trip). */
const MAX_TRIP_DAYS = 62
const DAY_MS = 86_400_000

function dayNumber(iso: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
  if (!m) return null
  const t = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
  return Number.isNaN(t) ? null : Math.floor(t / DAY_MS)
}

/** Lỗi theo trường cho yêu cầu công tác; rỗng nghĩa là hợp lệ. Khoảng tính cả hai đầu. */
export function tripErrors(from: string, to: string): Record<string, string> {
  const errs: Record<string, string> = {}
  const a = dayNumber(from)
  const b = dayNumber(to)
  if (a === null) errs['from'] = 'Chọn ngày bắt đầu'
  if (b === null) errs['to'] = 'Chọn ngày kết thúc'
  if (a !== null && b !== null) {
    if (b < a) errs['to'] = 'Ngày kết thúc không được trước ngày bắt đầu'
    else if (b - a + 1 > MAX_TRIP_DAYS) errs['to'] = `Một chuyến công tác tối đa ${MAX_TRIP_DAYS} ngày`
  }
  return errs
}
