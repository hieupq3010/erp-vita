/** Mock Settings cho 12 module parity: bật/tắt (kèm cascade), sub-feature. Phản chiếu parity_settings_api.py. */
import { check, effectiveModules, fail, s, setModuleFlag, type Handler } from './db'

const P = 'vita_erp.vita_core.parity_settings_api.'
const SUB_KEY = 'vita.mock.parity.subfeatures'

/** Khớp parity_registry.PARITY_MODULES: khoá, phụ thuộc lõi, sub-feature mặc định tắt. */
const PARITY_MOCK: Readonly<Record<string, { deps: readonly string[]; subs: readonly string[] }>> = {
  mod_crm: { deps: [], subs: [] },
  mod_omnichannel: { deps: [], subs: ['zalo', 'facebook', 'fb_ads', 'webchat', 'telephony'] },
  mod_portal_miniapp: { deps: [], subs: ['kb_public', 'miniapp'] },
  mod_treasury: { deps: ['mod_accounting'], subs: ['payos', 'cash_import'] },
  mod_einvoice: { deps: ['mod_accounting'], subs: [] },
  mod_accounting_reports: { deps: ['mod_accounting'], subs: [] },
  mod_inventory_ops: { deps: ['mod_inventory'], subs: [] },
  mod_tender_kanban: { deps: ['mod_tender_moq'], subs: [] },
  mod_hrm_comp: { deps: ['mod_hrm'], subs: [] },
  mod_projects: { deps: [], subs: [] },
  mod_collab: { deps: [], subs: [] },
  mod_ai_copilot: { deps: [], subs: [] },
}

function subFeatures(): Record<string, Record<string, boolean>> {
  const raw = localStorage.getItem(SUB_KEY)
  const saved = raw ? (JSON.parse(raw) as Record<string, Record<string, boolean>>) : {}
  const out: Record<string, Record<string, boolean>> = {}
  for (const [m, spec] of Object.entries(PARITY_MOCK)) {
    out[m] = Object.fromEntries(spec.subs.map((f) => [f, saved[m]?.[f] === true]))
  }
  return out
}

function state(): Record<string, unknown> {
  const eff = effectiveModules()
  const requested: Record<string, boolean> = {}
  for (const m of Object.keys(PARITY_MOCK)) requested[m] = eff[m] === true
  const core: Record<string, boolean> = {}
  for (const m of ['mod_accounting', 'mod_inventory', 'mod_hrm', 'mod_tender_moq']) core[m] = eff[m] === true
  return { requested, core_effective: core, effective: eff, sub_features: subFeatures() }
}

const on = (v: unknown): boolean => v === true || v === 1 || v === '1'

export function parityHandlers(): Record<string, Handler> {
  return {
    [`${P}get_settings`]: () => {
      check('mod_core', 'lock_unlock')
      return state()
    },
    [`${P}set_module`]: (a) => {
      check('mod_core', 'lock_unlock')
      const module = s(a['module'])
      const spec = PARITY_MOCK[module]
      if (!spec) return fail('ERR_UNKNOWN_MODULE', 400, `unknown parity module ${module}`)
      const eff = effectiveModules()
      if (on(a['enabled'])) {
        const missing = spec.deps.filter((d) => eff[d] !== true)
        if (missing.length) return fail('ERR_VITA', 400, `enable ${missing.join(', ')} first`)
        setModuleFlag(module, true)
      } else {
        setModuleFlag(module, false)
      }
      return state()
    },
    [`${P}set_sub_feature`]: (a) => {
      check('mod_core', 'lock_unlock')
      const module = s(a['module'])
      const feature = s(a['feature'])
      if (!PARITY_MOCK[module]?.subs.includes(feature)) return fail('ERR_BAD_ARGUMENT', 400, `unknown sub feature ${feature}`)
      const cur = subFeatures()
      localStorage.setItem(SUB_KEY, JSON.stringify({ ...cur, [module]: { ...cur[module], [feature]: on(a['enabled']) } }))
      return state()
    },
  }
}
