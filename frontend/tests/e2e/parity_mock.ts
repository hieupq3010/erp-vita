import type { Page, Route } from '@playwright/test'
import { cascadeDisable, effectiveState, PARITY_KEYS, validateToggle } from '../../src/modules/admin/parity_settings'

const CORE_KEYS = ['mod_approvals', 'mod_purchase', 'mod_sales', 'mod_contracts', 'mod_inventory', 'mod_accounting', 'mod_retail', 'mod_hrm', 'mod_tender_moq'] as const
const ACTIONS = ['read', 'create', 'write', 'delete', 'submit', 'approve', 'export', 'manage_config', 'lock_unlock']

const CORE_API = 'vita_erp.vita_core.frappe_api.'
const PARITY_API = 'vita_erp.vita_core.parity_settings_api.'

type Flags = Record<string, boolean>
type Json = Record<string, unknown> | unknown[]

/** Backend giả (mô phỏng server): trạng thái bật/tắt, bootstrap, API cấu hình, và cổng module_guard cho API module parity. */
export class ParityBackend {
  requested: Flags = {}
  core: Flags = Object.fromEntries(CORE_KEYS.map((k) => [k, true]))
  subs: Record<string, Flags> = {}
  /** Mọi lời gọi API module parity: [path, status]. */
  readonly calls: Array<[string, number]> = []

  effective(): Flags {
    return effectiveState(this.requested, this.core)
  }

  bootstrap(): Json {
    const modules: Flags = { mod_core: true, ...this.core, ...this.effective() }
    const permissions: Record<string, string[]> = {}
    for (const [m, on] of Object.entries(modules)) if (on) permissions[m] = ACTIONS
    return { user: 'e2e@vita', position: ['Quản trị'], modules, permissions, canary: { percent: 100, in_canary: true } }
  }

  settings(): Json {
    return { requested: { ...this.requested }, core_effective: { ...this.core }, sub_features: JSON.parse(JSON.stringify(this.subs)) as Json }
  }

  private err(code: string, status: number): { status: number; body: Json } {
    return { status, body: { exc_type: status === 403 ? 'PermissionError' : 'ValidationError', exception: `${code}: ${code}` } }
  }

  handle(path: string, args: Record<string, unknown>): { status: number; body: Json } {
    const ok = (message: unknown): { status: number; body: Json } => ({ status: 200, body: { message } as Json })
    if (path === `${CORE_API}bootstrap`) return ok(this.bootstrap())
    if (path === `${CORE_API}set_module`) {
      this.core[String(args['module'])] = args['enabled'] === 1 || args['enabled'] === true
      return ok(this.effective())
    }
    if (path === `${PARITY_API}get_settings`) return ok(this.settings())
    if (path === `${PARITY_API}set_module`) {
      const module = String(args['module'])
      const enable = args['enabled'] === 1 || args['enabled'] === true
      if (!PARITY_KEYS.includes(module)) return this.err('ERR_UNKNOWN_MODULE', 400)
      if (enable) {
        if (!validateToggle(this.requested, this.core, module, true).ok) return this.err('ERR_DEPENDENCY', 417)
        this.requested[module] = true
      } else if (args['cascade'] === 1 || args['cascade'] === true) {
        this.requested = cascadeDisable(this.requested, module)
      } else {
        if (!validateToggle(this.requested, this.core, module, false).ok) return this.err('ERR_DEPENDENT_ENABLED', 417)
        this.requested[module] = false
      }
      return ok(this.settings())
    }
    if (path === `${PARITY_API}set_sub_feature`) {
      const module = String(args['module'])
      this.subs[module] = { ...(this.subs[module] ?? {}), [String(args['feature'])]: args['enabled'] === 1 || args['enabled'] === true }
      return ok(this.settings())
    }
    const m = /^vita_erp\.modules\.([a-z_]+)\.api\.(.+)$/.exec(path)
    if (m) {
      const module = `mod_${m[1] ?? ''}`
      if (!PARITY_KEYS.includes(module)) return this.err('ERR_NOT_FOUND', 404)
      const res = this.effective()[module] === true ? ok(canned(module, String(m[2]))) : this.err('ERR_MODULE_DISABLED', 403)
      this.calls.push([path, res.status])
      return res
    }
    return this.err('ERR_NOT_FOUND', 404)
  }
}

/** Dữ liệu rỗng nhưng đúng hình dạng cho các hàm tải khi mở màn hình. */
function canned(module: string, fn: string): unknown {
  const name = fn.split('.').pop() ?? fn
  if (name === 'board') {
    return module === 'mod_projects' ? { columns: { mo: [], dang_lam: [], cho_duyet: [], xong: [] }, items: [], cancelled: [] } : { columns: [], filters: { kinds: [], sla: [] } }
  }
  switch (name) {
    case 'deal_board':
      return { pipeline: '', columns: [] }
    case 'counters':
      return { open: 0, overdue: 0, due_today: 0, waiting_my_review: 0 }
    case 'status':
      return { enabled: true, period: '2026-12', budget_cap: '1000000', spent: '0' }
    case 'kb_public':
      return { items: [], total: 0, page: 1, page_size: 20, disclaimer: '' }
    case 'list_leads':
    case 'list_conversations':
    case 'list_projects':
    case 'list_channels':
    case 'list_meetings':
    case 'list_events':
    case 'list_threads':
    case 'my_reminders':
    case 'comp_rule_list':
    case 'policy_list':
    case 'policy_my_pending':
    case 'policy_overview':
    case 'policy_my_list':
    case 'policy_position_options':
    case 'comp_rule_versions':
    case 'book_list':
    case 'book_entries':
    case 'statement_batches':
    case 'list_invoices':
      return []
    default:
      return {}
  }
}

/** Gắn backend giả vào trang: chặn mọi /api/method/*. Trả về backend để spec đọc/ghi trạng thái. */
export async function installBackend(page: Page, backend: ParityBackend = new ParityBackend()): Promise<ParityBackend> {
  await page.route('**/api/method/**', async (route: Route) => {
    const req = route.request()
    const path = decodeURIComponent(new URL(req.url()).pathname.split('/api/method/')[1] ?? '')
    let args: Record<string, unknown> = {}
    const raw = req.postData()
    if (raw) {
      try {
        args = JSON.parse(raw) as Record<string, unknown>
      } catch {
        args = {}
      }
    }
    const r = backend.handle(path, args)
    await route.fulfill({ status: r.status, contentType: 'application/json', body: JSON.stringify(r.body) })
  })
  return backend
}

/** Mọi route đại diện của 12 phân hệ: [module, path, nav id]. */
export const SCREENS: ReadonlyArray<readonly [string, string]> = [
  ['mod_crm', '/vita/crm'],
  ['mod_crm', '/vita/crm/customer360'],
  ['mod_omnichannel', '/vita/omnichannel'],
  ['mod_portal_miniapp', '/vita/portal/kb'],
  ['mod_portal_miniapp', '/vita/portal/miniapp'],
  ['mod_treasury', '/vita/treasury'],
  ['mod_treasury', '/vita/treasury/shift'],
  ['mod_einvoice', '/vita/einvoice'],
  ['mod_accounting_reports', '/vita/accounting-reports'],
  ['mod_inventory_ops', '/vita/inventory-ops'],
  ['mod_inventory_ops', '/vita/inventory-ops/stocktake'],
  ['mod_inventory_ops', '/vita/inventory-ops/jobs'],
  ['mod_tender_kanban', '/vita/tender/kanban'],
  ['mod_hrm_comp', '/vita/hrm-comp/timesheet'],
  ['mod_hrm_comp', '/vita/hrm-comp/comp'],
  ['mod_hrm_comp', '/vita/hrm-comp/policy'],
  ['mod_projects', '/vita/projects'],
  ['mod_projects', '/vita/projects/list'],
  ['mod_collab', '/vita/chat'],
  ['mod_collab', '/vita/meetings'],
  ['mod_collab', '/vita/calendar'],
  ['mod_ai_copilot', '/vita/ai'],
]
