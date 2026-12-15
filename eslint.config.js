const { FlatCompat } = require('@eslint/eslintrc');
const nxEslintPlugin = require('@nx/eslint-plugin');
const js = require('@eslint/js');

const compat = new FlatCompat({
  baseDirectory: __dirname,
  recommendedConfig: js.configs.recommended,
});

module.exports = [
  // Codegen output: lint-staged runs `eslint --fix` from the root, which would strip its
  // `/* eslint-disable */` header and make the committed files drift from the generator.
  { ignores: ['**/__generated/**'] },
  { plugins: { '@nx': nxEslintPlugin } },
  {
    settings: {
      'import/parsers': { '@typescript-eslint/parser': ['.ts', '.tsx'] },
      'import/resolver': {
        typescript: {
          alwaysTryTypes: true,
          project: 'tsconfig.base.json',
        },
      },
    },
  },
  {
    files: ['**/*.ts', '**/*.tsx', '**/*.js', '**/*.jsx'],
    rules: {
      '@nx/enforce-module-boundaries': [
        'error',
        {
          enforceBuildableLibDependency: true,
          allow: [
            '@sb/webapp-core/**',
            '@sb/webapp-ai-assistant/**',
            '@sb/webapp-api-client/**',
            '@sb/webapp-backup/**',
            '@sb/webapp-contentful/**',
            '@sb/webapp-crud-demo/**',
            '@sb/webapp-documents/**',
            '@sb/webapp-emails/**',
            '@sb/webapp-finances/**',
            '@sb/webapp-generative-ai/**',
            '@sb/webapp-notifications/**',
            '@sb/webapp-sso/**',
            '@sb/webapp-tenants/**',
          ],
          depConstraints: [
            {
              sourceTag: '*',
              onlyDependOnLibsWithTags: ['*'],
            },
          ],
        },
      ],
    },
  },
  ...compat
    .config({
      extends: [
        'plugin:@nx/typescript',
        'prettier',
        'plugin:@typescript-eslint/recommended',
        'plugin:import/errors',
        'plugin:import/warnings',
        'plugin:import/typescript',
      ],
    })
    .map((config) => ({
      ...config,
      files: ['**/*.ts', '**/*.tsx'],
    })),
  ...compat
    .config({
      extends: [
        'plugin:@nx/javascript',
        'prettier',
        'plugin:import/errors',
        'plugin:import/warnings',
        'plugin:import/typescript',
      ],
    })
    .map((config) => ({
      ...config,
      files: ['**/*.js', '**/*.jsx'],
    })),
  ...compat.config({ env: { jest: true } }).map((config) => ({
    ...config,
    files: ['**/*.spec.ts', '**/*.spec.tsx', '**/*.spec.js', '**/*.spec.jsx'],
  })),
  // These crash under ESLint 9 with typescript-eslint 7 and eslint-plugin-import 2.29
  {
    files: ['**/*.ts', '**/*.tsx', '**/*.js', '**/*.jsx'],
    rules: {
      '@typescript-eslint/no-empty-function': 'off',
      'import/namespace': 'off',
      'import/no-named-as-default': 'off',
      'import/no-named-as-default-member': 'off',
    },
  },
  // TypeScript already checks that imports resolve and that named and default exports exist
  {
    files: ['**/*.ts', '**/*.tsx'],
    rules: {
      'import/no-unresolved': 'off',
      'import/named': 'off',
      'import/default': 'off',
    },
  },
  // Errors, not warnings, so lint fails on them and eslint-suppressions.json can record them
  {
    files: ['**/*.ts', '**/*.tsx', '**/*.js', '**/*.jsx'],
    rules: {
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/no-non-null-assertion': 'error',
      '@typescript-eslint/no-unused-vars': 'error',
      'import/no-duplicates': 'error',
    },
  },
  ...compat.config({ parser: 'jsonc-eslint-parser' }).map((config) => ({
    ...config,
    files: ['**/*.json'],
    rules: {},
  })),
];
