/**
 * Real-render verification of the overview model selector, without a browser:
 * the actual <OverviewPage /> component is rendered to HTML via vite SSR with
 * the real zustand stores seeded from the mock data, then the produced DOM is
 * asserted — chips, hidden unconnected model, toggle behavior, empty state.
 *
 * Usage: node scripts/verify-ssr.mjs
 */
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import React from 'react'
import { renderToString } from 'react-dom/server'
import { services, providers, statistics, alerts, makeSettings } from './mock-api.mjs'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')

const results = []
const check = (name, ok, extra = '') => {
  results.push(ok)
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? `  (${extra})` : ''}`)
}
const count = (html, needle) => html.split(needle).length - 1

async function main() {
  const vite = await createServer({
    root: ROOT,
    server: { middlewareMode: true },
    appType: 'custom',
    logLevel: 'error',
    // react-router-dom ships CJS and vite 8's SSR module runner mis-evaluates
    // it; route it through an ESM bridge that uses Node's native require.
    resolve: {
      alias: {
        'react-router-dom': path.join(__dirname, 'rr-shim.mjs'),
      },
    },
  })
  try {
    const { OverviewPage } = await vite.ssrLoadModule('/src/pages/OverviewPage.tsx')
    const { I18nProvider } = await vite.ssrLoadModule('/src/i18n/index.tsx')
    const { MemoryRouter } = await vite.ssrLoadModule('react-router-dom')
    const settingsStore = await vite.ssrLoadModule('/src/stores/settingsStore.ts')
    const servicesStore = await vite.ssrLoadModule('/src/stores/servicesStore.ts')
    const statisticsStore = await vite.ssrLoadModule('/src/stores/statisticsStore.ts')
    const alertsStore = await vite.ssrLoadModule('/src/stores/alertsStore.ts')
    const connectionStore = await vite.ssrLoadModule('/src/stores/connectionStore.ts')
    const overviewStore = await vite.ssrLoadModule('/src/stores/overviewStore.ts')

    const seed = (hiddenModels = []) => {
      settingsStore.useSettingsStore.setState({
        settings: makeSettings(),
        metas: providers,
        loading: false,
        error: null,
      })
      servicesStore.useServicesStore.setState({
        data: { updated_at: new Date().toISOString(), refresh: { busy: false }, services },
        loading: false,
        error: null,
      })
      statisticsStore.useStatisticsStore.setState({ data: statistics, loading: false, error: null })
      alertsStore.useAlertsStore.setState({ data: alerts, loading: false, error: null })
      connectionStore.useConnectionStore.setState({ phase: 'connected', lastDataAt: Date.now() })
      overviewStore.useOverviewStore.setState({ hiddenModels })
    }

    const render = () =>
      renderToString(
        React.createElement(
          MemoryRouter,
          null,
          React.createElement(I18nProvider, null, React.createElement(OverviewPage)),
        ),
      )

    console.log('== overview render: all models shown ==')
    seed([])
    let html = render()

    const chips = count(html, 'data-testid="model-chip"')
    check('selector renders 4 chips (show-all + 3 connected models)', chips === 4, `chips=${chips}`)
    check('label 显示模型 present', html.includes('显示模型'))
    check('show-all chip 全部显示 present', html.includes('全部显示'))
    check('chip OpenCode present', html.includes('OpenCode'))
    check('chip ChatGPT Codex present', html.includes('ChatGPT Codex'))
    check('chip DeepSeek present', html.includes('DeepSeek'))
    check('unconnected model Claude NOT rendered', !html.includes('Claude'))
    const cards = count(html, 'title="查看详情"')
    check('3 service cards rendered (unconnected model hidden)', cards === 3, `cards=${cards}`)
    check('page sub shows 已启用 3 / 3', html.includes('已启用 3 / 3'))

    console.log('\n== overview render: OpenCode hidden ==')
    seed(['opencode-go'])
    html = render()
    check('2 cards after hiding OpenCode', count(html, 'title="查看详情"') === 2, `cards=${count(html, 'title="查看详情"')}`)
    check('OpenCode chip still in selector', html.includes('OpenCode'))
    check('OpenCode card gone (card click-hint count reflects it)', count(html, 'title="查看详情"') === 2)

    console.log('\n== overview render: every model hidden ==')
    seed(['opencode-go', 'codex', 'deepseek'])
    html = render()
    check('0 cards when all models hidden', count(html, 'title="查看详情"') === 0)
    check('empty state 未选择要显示的模型 shown', html.includes('未选择要显示的模型'))
    check('selector still reachable when nothing shown', count(html, 'data-testid="model-chip"') === 4)

    console.log('\n== overview render: empty accounts ==')
    const settingsNoAccounts = makeSettings()
    settingsNoAccounts.accounts = []
    settingsStore.useSettingsStore.setState({ settings: settingsNoAccounts, metas: providers })
    seed([])
    html = render()
    check('no accounts → 尚未配置监控账户 state', html.includes('尚未配置监控账户'))
  } finally {
    await vite.close()
  }

  const failed = results.some((r) => !r)
  console.log(failed ? '\n== SSR VERIFICATION: FAILED ==' : '\n== SSR VERIFICATION: PASSED ==')
  process.exit(failed ? 1 : 0)
}

main().catch((e) => {
  console.error('ssr verification crashed:', e)
  process.exit(2)
})
