import type { Row } from './api'

export interface Person {
  readonly id: string
  readonly name: string
  readonly designation: string
  readonly department: string
  readonly reportsTo: string
  readonly status: string
  readonly email: string
  readonly phone: string
  readonly joined: string
  readonly raw: Row
}

const s = (v: unknown): string => (v === null || v === undefined ? '' : String(v))

export function toPerson(r: Row): Person {
  const id = s(r['name'])
  return {
    id,
    name: s(r['employee_name']) || id,
    designation: s(r['designation']),
    department: s(r['department']),
    reportsTo: s(r['reports_to']),
    status: s(r['status']),
    email: s(r['company_email']) || s(r['personal_email']) || s(r['user_id']),
    phone: s(r['cell_number']),
    joined: s(r['date_of_joining']),
    raw: r,
  }
}

export interface OrgNode {
  readonly person: Person
  readonly children: OrgNode[]
}

/** Dựng cây theo reports_to (chống vòng: một người chỉ xuất hiện một lần). */
export function buildOrg(people: readonly Person[]): OrgNode[] {
  const byId = new Map(people.map((p) => [p.id, p]))
  const kids = new Map<string, Person[]>()
  const roots: Person[] = []
  for (const p of people) {
    if (p.reportsTo !== '' && p.reportsTo !== p.id && byId.has(p.reportsTo)) kids.set(p.reportsTo, [...(kids.get(p.reportsTo) ?? []), p])
    else roots.push(p)
  }
  const seen = new Set<string>()
  const make = (p: Person): OrgNode => {
    seen.add(p.id)
    return { person: p, children: (kids.get(p.id) ?? []).filter((c) => !seen.has(c.id)).map(make) }
  }
  const tree = roots.map(make)
  // Nhóm bị vòng (A báo cáo B, B báo cáo A) không có gốc: đưa lên như gốc riêng.
  for (const p of people) if (!seen.has(p.id)) tree.push(make(p))
  return tree
}

export function countNodes(n: OrgNode): number {
  return 1 + n.children.reduce((a, c) => a + countNodes(c), 0)
}
