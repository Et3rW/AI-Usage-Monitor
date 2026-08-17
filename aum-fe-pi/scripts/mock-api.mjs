/**
 * Mock backend for local verification of the frozen contract at
 * http://127.0.0.1:8000. Serves the exact envelope shape the frontend expects.
 * Run standalone:  node scripts/mock-api.mjs
 * Or import createMockServer() from the verification script.
 */
import http from 'node:http'

const iso = () => new Date().toISOString()

function makeSettings() {
  return {
    language: 'zh',
    display_mode: 'bar',
    theme: 'system',
    start_on_boot: false,
    minimize_to_tray: false,
    hidden_cards: [],
    alerts_enabled: true,
    refresh_interval: 60,
    alert_cooldown_minutes: 10,
    thresholds: {
      'opencode-go.5h': 20,
      'opencode-go.weekly': 20,
      'opencode-go.monthly': 20,
      'codex.credits': 15,
    },
    alert_items_enabled: { 'opencode-go.5h': true },
    accounts: [
      { provider: 'opencode-go', id: 'opencode-go', name: 'OpenCode', enabled: true },
      { provider: 'codex', id: 'codex', name: 'ChatGPT Codex', enabled: true },
      { provider: 'deepseek', id: 'main', name: 'DeepSeek', enabled: true },
    ],
    active_accounts: { 'opencode-go': 'opencode-go', codex: 'codex', deepseek: 'main' },
    removed_providers: [],
  }
}

const services = [
  {
    provider: 'opencode-go',
    account_id: 'opencode-go',
    account: 'OpenCode',
    enabled: true,
    status: 'warning',
    error: null,
    records: [
      {
        provider: 'opencode-go', account: 'opencode-go', account_id: 'opencode-go',
        resource: 'weekly', used: 42, limit: 100, remaining: 58, percentage: 58,
        reset_at: new Date(Date.now() + 3 * 86400e3).toISOString(),
        updated_at: iso(), status: 'ok', meta: { source: 'mock' },
      },
      {
        provider: 'opencode-go', account: 'opencode-go', account_id: 'opencode-go',
        resource: '5h', used: 18, limit: 20, remaining: 2, percentage: 10,
        reset_at: new Date(Date.now() + 2 * 3600e3).toISOString(),
        updated_at: iso(), status: 'warning', meta: { source: 'mock' },
      },
      {
        provider: 'opencode-go', account: 'opencode-go', account_id: 'opencode-go',
        resource: 'monthly', used: 120, limit: 300, remaining: 180, percentage: 60,
        reset_at: new Date(Date.now() + 20 * 86400e3).toISOString(),
        updated_at: iso(), status: 'ok', meta: { source: 'mock' },
      },
    ],
  },
  {
    provider: 'codex',
    account_id: 'codex',
    account: 'ChatGPT Codex',
    enabled: true,
    status: 'ok',
    error: null,
    records: [
      {
        provider: 'codex', account: 'ChatGPT Codex', account_id: 'codex',
        resource: 'credits', used: 30, limit: 100, remaining: 70, percentage: 70,
        reset_at: new Date(Date.now() + 5 * 86400e3).toISOString(),
        updated_at: iso(), status: 'ok', meta: { source: 'mock' },
      },
    ],
  },
  {
    provider: 'deepseek',
    account_id: 'main',
    account: 'DeepSeek',
    enabled: true,
    status: 'ok',
    error: null,
    records: [
      {
        provider: 'deepseek', account: 'DeepSeek', account_id: 'main',
        resource: 'balance', used: 5, limit: 100, remaining: 95, percentage: null,
        reset_at: null, updated_at: iso(), status: 'ok', meta: { currency: 'CNY', source: 'mock' },
      },
    ],
  },
  // Registered provider WITHOUT a configured account — the overview must hide it.
  {
    provider: 'anthropic',
    account_id: 'main',
    account: 'Claude',
    enabled: true,
    status: 'unavailable',
    error: '未配置凭据（Claude API Key）',
    records: [],
  },
]

const providers = {
  'opencode-go': {
    name: 'OpenCode', default_enabled: true, default_accounts: [],
    resources: [['weekly', 'percent'], ['5h', 'percent'], ['monthly', 'percent']],
    threshold_defaults: { weekly: 20, '5h': 20, monthly: 20 },
  },
  codex: {
    name: 'ChatGPT Codex', default_enabled: true, default_accounts: [],
    resources: [['credits', 'percent']], threshold_defaults: {},
  },
  deepseek: {
    name: 'DeepSeek', default_enabled: true,
    default_accounts: [{ id: 'main', name: 'DeepSeek', enabled: true }],
    resources: [['balance', 'money']], threshold_defaults: {},
  },
  anthropic: {
    name: 'Claude', default_enabled: true, default_accounts: [],
    resources: [], threshold_defaults: {},
  },
}

const statistics = {
  updated_at: iso(),
  refresh: { last_refresh_at: iso(), elapsed_ms: 4, refresh_count: 1, busy: false, error: null },
  summary: {
    services_registered: 4,
    services_enabled: 3,
    service_status: { ok: 2, warning: 1, unavailable: 1 },
    records_total: 5,
    records_by_status: { ok: 4, warning: 1 },
    provider_failures: 0,
    active_alerts: 1,
    alert_history_size: 3,
  },
  usage: {
    worst_remaining_percent: { provider: 'opencode-go', account_id: 'opencode-go', resource: '5h', remaining_percent: 10 },
    lowest_balance: { provider: 'deepseek', account_id: 'main', resource: 'balance', remaining: 95, currency: 'CNY' },
  },
  by_provider: [
    { provider: 'opencode-go', account_id: 'opencode-go', account: 'OpenCode', enabled: true, status: 'warning', records: 3 },
    { provider: 'codex', account_id: 'codex', account: 'ChatGPT Codex', enabled: true, status: 'ok', records: 1 },
    { provider: 'deepseek', account_id: 'main', account: 'DeepSeek', enabled: true, status: 'ok', records: 1 },
    { provider: 'anthropic', account_id: 'main', account: 'Claude', enabled: true, status: 'unavailable', records: 0 },
  ],
}

const alerts = {
  enabled: true,
  cooldown_minutes: 10,
  active: [
    { provider: 'opencode-go', account_id: 'opencode-go', resource: '5h', value: 10, kind: 'numeric' },
  ],
  history: [
    {
      provider: 'opencode-go', account_id: 'opencode-go', resource: '5h',
      title: '剩余比例低于阈值', message: '5 小时窗口剩余 10%',
      triggered_at: new Date(Date.now() - 3600e3).toISOString(), value: 10,
    },
  ],
}

export function createMockServer() {
  let settings = makeSettings()

  const send = (res, data, status = 200) => {
    res.writeHead(status, {
      'Content-Type': 'application/json; charset=utf-8',
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'GET, POST, PUT, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type',
    })
    res.end(JSON.stringify({ ok: status < 400, data, error: null }))
  }

  return http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1:8000')
    if (req.method === 'OPTIONS') {
      res.writeHead(204, {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Methods': 'GET, POST, PUT, OPTIONS',
        'Access-Control-Allow-Headers': 'Content-Type',
      })
      res.end()
      return
    }
    console.log(`[mock] ${req.method} ${url.pathname}`)

    const readBody = () =>
      new Promise((resolve) => {
        let raw = ''
        req.on('data', (c) => (raw += c))
        req.on('end', () => {
          try {
            resolve(raw ? JSON.parse(raw) : {})
          } catch {
            resolve({})
          }
        })
      })

    switch (`${req.method} ${url.pathname}`) {
      case 'GET /health':
        send(res, {
          status: 'ok', version: '1.0.0', service_ready: true,
          refresh: { busy: false, last_refresh_at: iso(), refresh_count: 2, error: null },
        })
        break
      case 'GET /api/services':
        send(res, { updated_at: iso(), refresh: { last_refresh_at: iso(), busy: false }, services })
        break
      case 'GET /api/statistics':
        send(res, statistics)
        break
      case 'GET /api/settings':
        send(res, settings)
        break
      case 'PUT /api/settings': {
        const body = await readBody()
        settings = { ...settings, ...body }
        console.log('[mock] settings updated:', JSON.stringify(Object.keys(body)))
        send(res, settings)
        break
      }
      case 'GET /api/alerts':
        send(res, alerts)
        break
      case 'GET /api/providers':
        send(res, { providers })
        break
      case 'POST /api/refresh':
        send(res, { updated_at: iso(), refresh: { last_refresh_at: iso(), elapsed_ms: 3, refresh_count: 1 }, records: 5, failures: 0 })
        break
      default:
        send(res, { message: `no mock for ${req.method} ${url.pathname}` }, 404)
    }
  })
}

export { services, providers, statistics, alerts, makeSettings }

const isMain = process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/\\/g, '/'))
if (isMain) {
  const port = Number(process.env.MOCK_PORT || 8000)
  createMockServer().listen(port, '127.0.0.1', () => {
    console.log(`[mock] listening on http://127.0.0.1:${port}`)
  })
}
