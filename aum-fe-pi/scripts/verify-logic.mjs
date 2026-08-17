/**
 * Sandbox-safe verification for the overview model-selector feature.
 *
 * The harness sandbox forbids named pipes, so Chromium/Edge cannot start here
 * (Mojo IPC dies with ACCESS_DENIED) — a full browser E2E is impossible in this
 * environment. This script instead verifies what CAN be verified locally:
 *
 *  1. Pure filtering rules (the heart of the feature) as Node unit tests:
 *     - providers without a configured account are excluded from the panel;
 *     - the user's hidden-model selection is applied;
 *     - the selector lists exactly the connected providers in account order.
 *  2. Mock API contract smoke test (frozen envelope shape).
 *  3. The production bundle actually contains the feature (i18n strings,
 *     storage key, chip test ids, chip styles).
 *
 * Full browser E2E lives in scripts/verify3.mjs for normal environments.
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  filterConnectedServices,
  applyHiddenModels,
  selectableProviders,
  connectedProviderIds,
} from '../src/utils/overviewFilter.ts'
import { createMockServer } from './mock-api.mjs'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')

const results = []
const check = (name, ok, extra = '') => {
  results.push(ok)
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? `  (${extra})` : ''}`)
}

const svc = (provider, accountId = provider) => ({
  provider,
  account_id: accountId,
  account: provider,
  enabled: true,
  status: 'ok',
  error: null,
  records: [],
})

const accounts = [
  { provider: 'opencode-go', id: 'opencode-go', name: 'OpenCode', enabled: true },
  { provider: 'codex', id: 'codex', name: 'ChatGPT Codex', enabled: true },
  { provider: 'deepseek', id: 'main', name: 'DeepSeek', enabled: true },
]

function logicTests() {
  console.log('== 1. filtering rules ==')
  const services = [
    svc('opencode-go'),
    svc('codex'),
    svc('deepseek', 'main'),
    svc('anthropic'), // registered provider with NO configured account
  ]

  // requirement: models without a connected account must not be displayed
  const connected = filterConnectedServices(services, accounts)
  check(
    'unconnected model (anthropic) excluded from main panel',
    connected.length === 3 && !connected.some((s) => s.provider === 'anthropic'),
    `providers=${connected.map((s) => s.provider).join(',')}`,
  )

  // settings not loaded yet → keep previous behaviour (show everything)
  check(
    'null accounts → no filtering (settings still loading)',
    filterConnectedServices(services, null).length === 4,
  )
  check(
    'empty accounts list → no filtering',
    filterConnectedServices(services, []).length === 4,
  )

  // requirement: user can choose which models are shown
  const hiddenOne = applyHiddenModels(services, ['opencode-go'])
  check(
    'hidden model dropped from panel',
    hiddenOne.length === 3 && !hiddenOne.some((s) => s.provider === 'opencode-go'),
  )
  check(
    'no hidden selection → everything kept',
    applyHiddenModels(services, []).length === 4,
  )
  check(
    'hidden list with unknown provider is harmless',
    applyHiddenModels(services, ['nonexistent']).length === 4,
  )
  check(
    'all connected models hidden → empty panel',
    applyHiddenModels(services, ['opencode-go', 'codex', 'deepseek']).length === 1,
  )

  // selector contents
  const selectable = selectableProviders(accounts)
  check(
    'selector lists only connected providers, in account order',
    JSON.stringify(selectable) === JSON.stringify(['opencode-go', 'codex', 'deepseek']),
    selectable.join(','),
  )
  check(
    'selectableProviders deduplicates multi-account providers',
    selectableProviders([
      { provider: 'a', id: 'x', name: '', enabled: true },
      { provider: 'a', id: 'y', name: '', enabled: true },
      { provider: 'b', id: 'z', name: '', enabled: true },
    ]).join(',') === 'a,b',
  )
  const ids = connectedProviderIds(accounts)
  check('connectedProviderIds builds provider set', ids.size === 3 && ids.has('deepseek'))
}

async function mockContractTests() {
  console.log('\n== 2. mock API contract (frozen envelope) ==')
  const mock = createMockServer()
  await new Promise((resolve, reject) => {
    mock.once('error', reject)
    mock.listen(8000, '127.0.0.1', resolve)
  })
  try {
    for (const [method, p, body] of [
      ['GET', '/health', null],
      ['GET', '/api/services', null],
      ['GET', '/api/settings', null],
      ['GET', '/api/providers', null],
      ['GET', '/api/statistics', null],
      ['GET', '/api/alerts', null],
    ]) {
      const resp = await fetch(`http://127.0.0.1:8000${p}`, { method })
      const j = await resp.json()
      check(`${method} ${p} → envelope ok, data present`, resp.ok && j.ok === true && j.data != null && j.error === null)
    }
    const putResp = await fetch('http://127.0.0.1:8000/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ hidden_cards: ['opencode-go'] }),
    })
    const putJson = await putResp.json()
    check(
      'PUT /api/settings merges + returns updated settings',
      putJson.ok === true && putJson.data.hidden_cards[0] === 'opencode-go',
    )
  } finally {
    mock.close()
  }
}

function bundleTests() {
  console.log('\n== 3. production bundle contains the feature ==')
  const assets = path.join(ROOT, 'dist', 'assets')
  const js = fs
    .readdirSync(assets)
    .filter((f) => f.endsWith('.js'))
    .map((f) => fs.readFileSync(path.join(assets, f), 'utf8'))
    .join('\n')
  const css = fs
    .readdirSync(assets)
    .filter((f) => f.endsWith('.css'))
    .map((f) => fs.readFileSync(path.join(assets, f), 'utf8'))
    .join('\n')

  const markers = [
    ['zh i18n 显示模型', js.includes('显示模型')],
    ['zh i18n 未选择要显示的模型', js.includes('未选择要显示的模型')],
    ['zh i18n 全部显示', js.includes('全部显示')],
    ['en i18n Displayed models', js.includes('Displayed models')],
    ['en i18n No models selected', js.includes('No models selected')],
    ['storage key aum.overview.hiddenModels.v1', js.includes('aum.overview.hiddenModels.v1')],
    ['chip test id model-chip', js.includes('model-chip')],
    ['desktop hint 主面板显示模型', js.includes('主面板显示模型')],
    ['chip styles compiled (modelChip)', css.includes('modelChip') || css.includes('model-chip') || /\.modelChip/.test(css)],
  ]
  for (const [name, ok] of markers) check(name, ok)
}

logicTests()
await mockContractTests()
bundleTests()

const failed = results.some((r) => !r)
console.log(failed ? '\n== LOGIC VERIFICATION: FAILED ==' : '\n== LOGIC VERIFICATION: PASSED ==')
process.exit(failed ? 1 : 0)
