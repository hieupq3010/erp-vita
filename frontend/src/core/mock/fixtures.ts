/**
 * Dữ liệu danh mục có sẵn của server giả. Backend thật nhập các DocType này trên Desk
 * (chưa có API tạo), nên mock nạp sẵn để mọi màn hình có dữ liệu. `day(n)` = ngày hôm nay + n.
 */
interface Fixture {
  readonly doctype: string
  readonly data: Record<string, unknown>
}

const TIERS = JSON.stringify({
  items: ['GANG-TAY'],
  tiers: [
    { name: 'Bạc', min_bags: '100' },
    { name: 'Vàng', min_bags: '500' },
  ],
})

export function fixtures(day: (n: number) => string): Fixture[] {
  const year = Number(day(0).slice(0, 4))
  const people = ['demo@vita', 'manager@vita', 'director@vita', 'staff@vita', 'viewer@vita']
  return [
    { doctype: 'Vita Geofence', data: { geofence_name: 'Văn phòng TP.HCM', lat: 10.7769, lng: 106.7009, radius_m: 200 } },
    ...people.map((employee) => ({
      doctype: 'Vita Leave Balance',
      data: { employee, year, carryover: 3, accrued_ytd: 12, approved_used: 2, pending_reserved: 0 },
    })),
    {
      doctype: 'Vita Price Rule',
      data: {
        title: 'Giá sỉ găng tay từ 10 thùng', item: 'GANG-TAY', priority: 1, price_mode: 'percent', price: 0, discount_percent: 5,
        min_qty_thung: 10, applies_to: 'all', target: '', valid_from: day(-30), valid_to: day(300), enabled: 1, allow_promotions: 1,
      },
    },
    {
      doctype: 'Vita Price Rule',
      data: {
        title: 'Giá cố định khẩu trang cho bệnh viện', item: 'KHAU-TRANG', priority: 2, price_mode: 'fixed', price: 420000, discount_percent: 0,
        min_qty_thung: 0, applies_to: 'group', target: 'Bệnh viện', valid_from: day(-30), valid_to: day(300), enabled: 1, allow_promotions: 0,
      },
    },
    {
      doctype: 'Vita Promotion',
      data: { title: 'Khuyến mại mùa dịch', priority: 1, percent: 10, stacking_mode: 'COMPOUNDING', max_discount_cap: 50, valid_from: day(-30), valid_to: day(300), enabled: 1, accumulation_tiers_json: TIERS },
    },
    {
      doctype: 'Vita Promotion',
      data: { title: 'Giảm thêm khách quen', priority: 2, percent: 5, stacking_mode: 'COMPOUNDING', max_discount_cap: 50, valid_from: day(-30), valid_to: day(300), enabled: 1, accumulation_tiers_json: '[]' },
    },
    {
      doctype: 'Vita Promotion',
      data: { title: 'Combo cuối năm', priority: 3, percent: 8, stacking_mode: 'EXCLUSIVE_BEST_WINS', max_discount_cap: 40, valid_from: day(-30), valid_to: day(300), enabled: 0, accumulation_tiers_json: '[]' },
    },
    {
      doctype: 'Vita Tender',
      data: { tender_name: 'Gói thầu găng tay bệnh viện A', customer: 'Bệnh viện A', won_qty: 1000, amended_delta: 0, tolerance_percent: 10, called_qty: 0, status: 'Open' },
    },
    {
      doctype: 'Vita Tender',
      data: { tender_name: 'Gói thầu khẩu trang bệnh viện B', customer: 'Bệnh viện B', won_qty: 200, amended_delta: 50, tolerance_percent: 5, called_qty: 100, status: 'Open' },
    },
    { doctype: 'Vita Tender Call Off', data: { tender: 'TND-0002', qty: 100, delivery_date: day(30), status: 'Open' } },
    {
      doctype: 'Vita Purchase Pool',
      data: { pool_type: 'INTERNAL', importer_entity_name: '', moq_qty: 500, mov_amount: 100000000, exception_approved: 0, locked: 0 },
    },
    {
      doctype: 'Vita Purchase Pool',
      data: { pool_type: 'CO_PURCHASE', importer_entity_name: 'Công ty Nhập khẩu Đông Á', moq_qty: 1000, mov_amount: 500000000, exception_approved: 0, locked: 0 },
    },
  ]
}
