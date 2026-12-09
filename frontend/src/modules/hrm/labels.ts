/** Nhãn tiếng Việt cho mã trạng thái ngày công do server trả. */
export const DAY_LABEL: Readonly<Record<string, string>> = {
  NOT_APPLICABLE: 'Chưa áp dụng',
  HOLIDAY: 'Nghỉ lễ',
  WEEKEND: 'Cuối tuần',
  BUSINESS_TRIP: 'Công tác',
  LEAVE: 'Nghỉ phép',
  EXEMPT: 'Miễn chấm công',
  NOT_YET: 'Chưa tới giờ',
  NOT_CHECKED_YET: 'Chưa chấm công',
  ABSENT: 'Vắng',
  WORKING: 'Đang làm việc',
  MISSING_OUT: 'Thiếu chấm ra',
  HALF: 'Nửa công',
  SHORT: 'Thiếu giờ',
  LATE: 'Đi muộn',
  EARLY: 'Về sớm',
  LATE_EARLY: 'Đi muộn, về sớm',
  FULL: 'Đủ công',
  HALF_LEAVE: 'Nửa ngày phép',
}

export const dayLabel = (code: string): string => DAY_LABEL[code] ?? code

export const LEAVE_TYPES: readonly string[] = ['Phép năm', 'Việc riêng có lương', 'Không hưởng lương', 'Ốm đau', 'Thai sản', 'Khác']
