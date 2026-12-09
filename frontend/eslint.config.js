import vue from 'eslint-plugin-vue'
import tseslint from 'typescript-eslint'

export default tseslint.config(
  { ignores: ['dist/**', 'node_modules/**', '../backend/**', 'playwright.config.ts', 'playwright.live.config.ts', 'tests/e2e/**', 'e2e/**', '*.cjs'] },
  ...tseslint.configs.recommended,
  ...vue.configs['flat/recommended'],
  {
    files: ['**/*.vue'],
    languageOptions: { parserOptions: { parser: tseslint.parser } },
  },
  {
    rules: {
      '@typescript-eslint/no-explicit-any': 'error',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-self-closing': 'off',
      'vue/multi-word-component-names': 'off',
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['**/modules/*/*', '!**/modules/*/index'],
              message: 'Chỉ import module khác qua index (public API) hoặc core/.',
            },
          ],
        },
      ],
    },
  },
  {
    // router/routes là composition root: được import trực tiếp view của module
    files: ['src/router.ts', 'src/routes.ts', 'src/router/**', 'src/parity_harness*', 'src/__tests__/**', 'tests/**'],
    rules: { 'no-restricted-imports': 'off' },
  },
)
