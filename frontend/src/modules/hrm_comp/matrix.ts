/** Ký hiệu ô công cho ma trận Bảng công (nhân viên x ngày). Chỉ là cách hiển thị; số liệu do server tính. */
export interface Code {
  readonly sym: string
  readonly tone: 'ok' | 'half' | 'warn' | 'leave' | 'trip' | 'bad' | 'off' | 'none'
  readonly label: string
}

const NONE: Code = { sym: '', tone: 'none', label: 'Chưa tới' }

const MAP: Readonly<Record<string, Code>> = {
  FULL: { sym: 'X', tone: 'ok', label: 'Đủ công' },
  WORKING: { sym: '…', tone: 'ok', label: 'Đang làm việc' },
  EXEMPT: { sym: 'X', tone: 'ok', label: 'Miễn chấm công' },
  HALF: { sym: '½', tone: 'half', label: 'Nửa công' },
  SHORT: { sym: 'S', tone: 'half', label: 'Thiếu giờ' },
  LATE: { sym: 'M', tone: 'warn', label: 'Đi muộn' },
  EARLY: { sym: 'Sm', tone: 'warn', label: 'Về sớm' },
  LATE_EARLY: { sym: 'M+', tone: 'warn', label: 'Đi muộn, về sớm' },
  MISSING_OUT: { sym: '?', tone: 'bad', label: 'Thiếu chấm ra' },
  ABSENT: { sym: 'V', tone: 'bad', label: 'Vắng' },
  LEAVE: { sym: 'P', tone: 'leave', label: 'Nghỉ phép' },
  HALF_LEAVE: { sym: '½P', tone: 'leave', label: 'Nửa ngày phép' },
  BUSINESS_TRIP: { sym: 'CT', tone: 'trip', label: 'Công tác' },
  HOLIDAY: { sym: 'L', tone: 'off', label: 'Nghỉ lễ' },
  WEEKEND: { sym: '·', tone: 'off', label: 'Cuối tuần' },
  NOT_CHECKED_YET: { sym: '', tone: 'none', label: 'Chưa chấm công' },
  NOT_YET: NONE,
  NOT_APPLICABLE: NONE,
}

export function codeOf(status: string): Code {
  return MAP[status] ?? { sym: status.slice(0, 2), tone: 'none', label: status }
}

/** Danh sách ký hiệu cho chú giải (bỏ trùng theo ký hiệu + nhãn). */
export function legend(): Code[] {
  const seen = new Set<string>()
  const out: Code[] = []
  for (const c of Object.values(MAP)) {
    const k = `${c.sym}|${c.label}`
    if (c.sym === '' || seen.has(k)) continue
    seen.add(k)
    out.push(c)
  }
  return out
}

/** Chạy `fn` trên từng phần tử với tối đa `limit` lời gọi song song, giữ thứ tự kết quả. */
export async function mapLimit<T, R>(items: readonly T[], limit: number, fn: (x: T) => Promise<R>): Promise<R[]> {
  const out: R[] = new Array<R>(items.length)
  let next = 0
  async function worker(): Promise<void> {
    while (next < items.length) {
      const i = next++
      out[i] = await fn(items[i] as T)
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker))
  return out
}
