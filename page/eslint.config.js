import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'

const COLOUR_MESSAGE = 'A colour is a token in src/styles/index.css, never a literal.'

const COLOUR_PATTERNS = [
  /#[0-9a-fA-F]{3,8}(?![\w-])/,
  /\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\((?!\s*var\()/,
  /(?:^|[\s:!"'`])(?:bg|text|border(?:-[trblxyse])?|outline|ring|ring-offset|fill|stroke|from|via|to|shadow|inset-shadow|drop-shadow|decoration|divide|accent|caret|placeholder)-(?:white|black|slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)(?:-\d{2,3})?(?=$|[\s\/"'`\]])/,
]

const COLOUR_BODY = (pattern) => pattern.source.replace(/(?<!\\)\//g, '\\/')

const COLOUR_SELECTORS = COLOUR_PATTERNS.flatMap((pattern) => [
  { selector: `Literal[value=/${COLOUR_BODY(pattern)}/]`, message: COLOUR_MESSAGE },
  { selector: `TemplateElement[value.raw=/${COLOUR_BODY(pattern)}/]`, message: COLOUR_MESSAGE },
])

export default defineConfig([
  globalIgnores(['../ecosemantic/view/static', 'node_modules']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, tseslint.configs.recommended, reactHooks.configs['recommended-latest'], reactRefresh.configs.vite],
    languageOptions: { ecmaVersion: 2022, globals: globals.browser },
    rules: { '@typescript-eslint/no-explicit-any': 'error', 'no-restricted-syntax': ['error', ...COLOUR_SELECTORS] },
  },
  {
    files: ['tests/**/*.{ts,tsx}'],
    rules: { 'no-restricted-syntax': 'off' },
  },
])
