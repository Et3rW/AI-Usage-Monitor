/**
 * Runtime verification: loads the app in headless Edge, walks every route,
 * captures console errors / failed requests / rendered text, takes screenshots.
 * No simulated clicks — only hash navigation + DOM assertions.
 */
import puppeteer from 'puppeteer-core'

const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
const BASE = 'http://localhost:5199'

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const routes = [
  { hash: '#/', name: 'overview' },
  { hash: '#/services', name: 'services' },
  { hash: '#/services/opencode-go/opencode-go', name: 'service-detail' },
  { hash: '#/statistics', name: 'statistics' },
  { hash: '#/alerts', name: 'alerts' },
  { hash: '#/settings', name: 'settings' },
]

async function main() {
  const browser = await puppeteer.launch({
    executablePath: EDGE,
    headless: 'new',
    args: ['--no-sandbox', '--disable-gpu'],
    defaultViewport: { width: 1440, height: 900 },
  })
  const page = await browser.newPage()

  const consoleErrors = []
  const pageErrors = []
  const failedRequests = []
  const apiResponses = []

  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })
  page.on('pageerror', (err) => pageErrors.push(String(err.stack || err)))
  page.on('requestfailed', (req) => {
    failedRequests.push(`${req.method()} ${req.url()} -> ${req.failure()?.errorText}`)
  })
  page.on('response', async (resp) => {
    if (resp.url().includes('127.0.0.1:8000') || resp.url().includes('localhost:8000')) {
      const status = resp.status()
      let body = ''
      try {
        const j = await resp.json()
        body = `ok=${j.ok}`
      } catch {
        body = 'non-json'
      }
      apiResponses.push(`${resp.request().method()} ${new URL(resp.url()).pathname} -> ${status} ${body}`)
    }
  })

  console.log('== loading app ==')
  await page.goto(BASE, { waitUntil: 'domcontentloaded', timeout: 30000 })
  await sleep(4000)

  const results = []
  for (const route of routes) {
    await page.evaluate((h) => { location.hash = h }, route.hash)
    await sleep(2200)
    const info = await page.evaluate(() => {
      const text = document.body.innerText.slice(0, 400)
      const cards = document.querySelectorAll('[class*="card"]').length
      const skels = document.querySelectorAll('.skeleton').length
      return { text, cards, skels }
    })
    results.push({ route: route.hash, name: route.name, ...info })
    await page.screenshot({ path: `shots/${route.name}.png` })
  }

  // Overview assertions
  const overview = results.find((r) => r.name === 'overview')
  console.log('--- per-route snapshot ---')
  for (const r of results) {
    console.log(`\n[${r.name}] ${r.hash}  cards=${r.cards} skeletons=${r.skels}`)
    console.log(r.text.replace(/\n+/g, ' | ').slice(0, 320))
  }

  // Check expected texts
  const allText = results.map((r) => r.text).join('\n')
  const checks = {
    'overview has 额度总览': allText.includes('额度总览'),
    'overview has service name': allText.includes('OpenCode'),
    'detail shows quota terms': allText.includes('已使用') && allText.includes('总额度'),
    'statistics page loaded': results.find((r) => r.name === 'statistics')?.text.includes('使用趋势') || results.find((r) => r.name === 'statistics')?.text.includes('暂无足够历史数据'),
    'alerts page loaded': results.find((r) => r.name === 'alerts')?.text.includes('当前预警'),
    'settings page loaded': results.find((r) => r.name === 'settings')?.text.includes('保存设置'),
    'no skeleton left on overview': overview.skels === 0,
  }

  console.log('\n--- assertions ---')
  for (const [k, v] of Object.entries(checks)) console.log(`${v ? 'PASS' : 'FAIL'}  ${k}`)

  console.log('\n--- API responses (backend) ---')
  console.log([...new Set(apiResponses)].join('\n'))

  console.log('\n--- console errors ---')
  console.log(consoleErrors.length ? consoleErrors.join('\n') : '(none)')
  console.log('--- page errors ---')
  console.log(pageErrors.length ? pageErrors.join('\n') : '(none)')
  console.log('--- failed requests ---')
  console.log(failedRequests.length ? failedRequests.join('\n') : '(none)')

  await browser.close()
  const failed = Object.values(checks).some((v) => !v) || consoleErrors.length > 0 || pageErrors.length > 0
  console.log(failed ? '\n== VERIFICATION: FAILED ==' : '\n== VERIFICATION: PASSED ==')
  process.exit(failed ? 1 : 0)
}

main().catch((e) => {
  console.error('verification crashed:', e)
  process.exit(2)
})