/** Khoá biên giới: module không import nội bộ module khác; core không import modules. */
module.exports = {
  forbidden: [
    {
      name: 'modules-isolated',
      severity: 'error',
      comment: 'modules/A không được import modules/B (chỉ qua core)',
      from: { path: '^src/modules/([^/]+)/' },
      to: { path: '^src/modules/([^/]+)/', pathNot: '^src/modules/$1/' },
    },
    {
      name: 'core-not-import-modules',
      severity: 'error',
      from: { path: '^src/core/' },
      to: { path: '^src/modules/' },
    },
    { name: 'no-circular', severity: 'error', from: {}, to: { circular: true } },
  ],
  options: { tsConfig: { fileName: 'tsconfig.json' }, doNotFollow: { path: 'node_modules' } },
}
