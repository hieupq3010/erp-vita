const EARTH_RADIUS_M = 6_371_000

export interface Fence {
  readonly name: string
  readonly lat: number
  readonly lng: number
  readonly radius_m: number
}

export interface FenceCheck {
  readonly inside: boolean
  readonly fence: string | null
  readonly distance_m: number | null
}

/** Toạ độ hợp lệ: vĩ độ [-90, 90], kinh độ [-180, 180] (mirror domain backend). */
export function validCoords(lat: number, lng: number): boolean {
  return Number.isFinite(lat) && Number.isFinite(lng) && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180
}

const rad = (deg: number): number => (deg * Math.PI) / 180

/** Khoảng cách Haversine (mét) giữa hai điểm, bán kính Trái Đất 6.371.000 m. */
export function haversineM(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const dLat = rad(lat2 - lat1)
  const dLng = rad(lng2 - lng1)
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLng / 2) ** 2
  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(a)))
}

/**
 * Điểm có nằm trong bán kính của hàng rào gần nhất không (d <= radius). Chỉ để xem trước ở FE:
 * kết quả chính thức luôn do server trả khi chấm công. Không có hàng rào thì không kết luận được.
 */
export function checkFences(lat: number, lng: number, fences: readonly Fence[]): FenceCheck {
  let best: { f: Fence; d: number } | null = null
  for (const f of fences) {
    const d = haversineM(lat, lng, f.lat, f.lng)
    if (best === null || d < best.d) best = { f, d }
  }
  if (best === null) return { inside: false, fence: null, distance_m: null }
  return { inside: best.d <= best.f.radius_m, fence: best.f.name, distance_m: Math.round(best.d) }
}
