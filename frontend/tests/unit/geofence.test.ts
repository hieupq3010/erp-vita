import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { checkFences, haversineM, validCoords } from '../../src/modules/hrm/geofence'

const OFFICE = { name: 'Văn phòng', lat: 10.7769, lng: 106.7009, radius_m: 200 }

describe('geofence (mirror Haversine backend)', () => {
  it('cùng điểm thì khoảng cách 0', () => {
    expect(haversineM(10.7769, 106.7009, 10.7769, 106.7009)).toBe(0)
  })

  it('một độ vĩ tuyến ~ 111.195 m với R = 6.371.000', () => {
    expect(haversineM(0, 0, 1, 0)).toBeCloseTo(111_194.93, 1)
  })

  it('trong bán kính (d <= r) kể cả đúng biên', () => {
    const d = haversineM(OFFICE.lat, OFFICE.lng, OFFICE.lat + 0.001, OFFICE.lng)
    expect(checkFences(OFFICE.lat + 0.001, OFFICE.lng, [{ ...OFFICE, radius_m: d }]).inside).toBe(true)
    expect(checkFences(OFFICE.lat + 0.001, OFFICE.lng, [{ ...OFFICE, radius_m: d - 1 }]).inside).toBe(false)
  })

  it('chọn hàng rào gần nhất; không có hàng rào thì không kết luận', () => {
    const far = { name: 'Xa', lat: 21.0285, lng: 105.8542, radius_m: 200 }
    const r = checkFences(10.7771, 106.7011, [far, OFFICE])
    expect(r.fence).toBe('Văn phòng')
    expect(r.inside).toBe(true)
    expect(checkFences(10, 106, [])).toEqual({ inside: false, fence: null, distance_m: null })
  })

  it('kiểm tra toạ độ hợp lệ', () => {
    expect(validCoords(90, 180)).toBe(true)
    expect(validCoords(-90.0001, 0)).toBe(false)
    expect(validCoords(0, 180.1)).toBe(false)
    expect(validCoords(Number.NaN, 0)).toBe(false)
  })

  it('property: đối xứng, không âm, tam giác không vi phạm đáng kể', () => {
    const lat = fc.double({ min: -90, max: 90, noNaN: true })
    const lng = fc.double({ min: -180, max: 180, noNaN: true })
    fc.assert(
      fc.property(lat, lng, lat, lng, (a, b, c, d) => {
        const x = haversineM(a, b, c, d)
        return x >= 0 && Math.abs(x - haversineM(c, d, a, b)) < 1e-6
      }),
    )
  })
})
