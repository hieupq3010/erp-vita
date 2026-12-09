/** 12 module parity (và settings) không import chéo nhau; chỉ qua core/. */
const MODS = 'crm|omnichannel|portal_miniapp|treasury|einvoice|accounting_reports|inventory_ops|tender_kanban|hrm_comp|projects|collab|ai_copilot|settings'
module.exports = {
  forbidden: [
    {
      name: 'parity-modules-isolated',
      severity: 'error',
      from: { path: `^src/modules/(${MODS})/` },
      to: { path: '^src/modules/([^/]+)/', pathNot: '^src/modules/$1/' },
    },
    { name: 'parity-core-not-import-modules', severity: 'error', from: { path: '^src/core/' }, to: { path: '^src/modules/' } },
    { name: 'parity-no-circular', severity: 'error', from: { path: `^src/(modules/(${MODS})|router)/` }, to: { circular: true } },
  ],
  options: { tsConfig: { fileName: 'tsconfig.json' }, doNotFollow: { path: 'node_modules' } },
}
