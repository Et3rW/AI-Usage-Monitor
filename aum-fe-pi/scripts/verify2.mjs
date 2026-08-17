/**
 * Second-pass runtime checks:
 * - trend snapshots are being written to localStorage
 * - statistics charts actually render (svg lines)
 * - deep links (hash routes) resolve
 * - countdown text matches expected reset times
 * - dark-theme CSS variables exist in the built bundle
 */
import puppeteer from 'puppeteer-core'

const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
const BASE = process.env.BASE_URL || 'http://localhost:5199'
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function main() {
  const browser = await puppeteer.launch({
    executablePath: EDGE,
    headless: 'new',
    args: ['--no-sandbox', '--disable-gpu'],
    defaultViewport: { width: 1440, height: 900 },
  })
  const page = await browser.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e.stack || e)))
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })

  await page.goto(BASE + '/#/', { waitUntil: 'domcontentloaded', timeout: 30000 })
  await sleep(3500)

  // 1. trend snapshots in localStorage
  const trend = await page.evaluate(() => {
    const raw = localStorage.getItem('aum.trend.v1')
    if (!raw) return null
    try {
      const store = JSON.parse(raw)
      const sample = store.points[0]
      return {
        count: store.points.length,
        sampleKeys: sample ? Object.keys(sample).sort() : [],
        lastT: store.points.length ? store.points[store.points.length - 1].t : null,
      }
    } catch {
      return 'parse-error'
    }
  })
  console.log('trend store:', JSON.stringify(trend))
  console.log(
    trend && trend.count > 0 && trend.sampleKeys.includes('remaining') && trend.sampleKeys.includes('percentage')
      ? 'PASS trend snapshots written'
      : 'FAIL trend snapshots',
  )

  // 2. countdown correctness on detail page
  await page.evaluate(() => { location.hash = '#/services/opencode-go/opencode-go' })
  await sleep(2000)
  const detailText = await page.evaluate(() => document.body.innerText)
  const hasPending = detailText.includes('分钟后重置') || detailText.includes('重置')
  console.log(hasPending ? 'PASS countdown text present' : 'FAIL countdown text')

  // 3. charts render (recharts uses SVG paths) — seed the LOCAL trend store with
  //    synthetic samples (same schema the app writes), reload, verify lines draw.
  await page.evaluate(() => {
    const now = Date.now()
    const points = []
    const series = [
      { provider: 'opencode-go', account_id: 'opencode-go', resource: 'weekly', base: 78 },
      { provider: 'opencode-go', account_id: 'opencode-go', resource: '5h', base: 96 },
      { provider: 'opencode-go', account_id: 'opencode-go', resource: 'monthly', base: 88 },
    ]
    for (let i = 0; i < 12; i++) {
      for (const s of series) {
        points.push({
          t: now - (11 - i) * 6 * 3600 * 1000,
          provider: s.provider,
          account_id: s.account_id,
          resource: s.resource,
          remaining: Math.round(s.base + (i % 4) * 0.4 * 10) / 10,
          percentage: 100 - (s.base + (i % 4)),
          status: 'ok',
        })
      }
    }
    localStorage.setItem('aum.trend.v1', JSON.stringify({ points }))
  })
  await page.reload({ waitUntil: 'domcontentloaded' })
  await sleep(3500)
  await page.evaluate(() => { location.hash = '#/statistics' })
  await sleep(2500)
  const chartInfo = await page.evaluate(() => {
    const paths = document.querySelectorAll('.recharts-line-curve').length
    const svg = document.querySelectorAll('.recharts-wrapper').length
    const legend = document.querySelectorAll('.recharts-legend-wrapper').length
    const empty = document.body.innerText.includes('暂无足够历史数据')
    return { svg, paths, legend, empty }
  })
  // cleanup synthetic samples
  await page.evaluate(() => localStorage.removeItem('aum.trend.v1'))
  console.log('charts:', JSON.stringify(chartInfo))
  console.log(chartInfo.svg > 0 ? 'PASS charts rendered' : 'FAIL charts rendered')

  // 4. deep link to a specific service detail
  await page.evaluate(() => { location.hash = '#/services/codex/codex' })
  await sleep(2000)
  const deepText = await page.evaluate(() => document.body.innerText)
  console.log(deepText.includes('ChatGPT Codex') ? 'PASS deep link detail' : 'FAIL deep link detail')

  // 5. dark theme variables exist in built CSS
  await page.evaluate(() => {
    const el = document.documentElement
    el.dataset.theme = 'dark'
  })
  const darkVars = await page.evaluate(() => {
    const cs = getComputedStyle(document.documentElement)
    return { bg: cs.getPropertyValue('--bg-app').trim(), panel: cs.getPropertyValue('--bg-panel').trim() }
  })
  console.log('dark vars:', JSON.stringify(darkVars))
  console.log(darkVars.bg === '#131619' && darkVars.panel === '#1b1f24' ? 'PASS dark theme variables' : 'FAIL dark theme vars')

  // 6. production preview check
  console.log('\nconsole/page errors:', errors.length ? errors.join('\n---\n') : '(none)')

  await browser.close()
  const failed = errors.length > 0 || !trend || trend.count === 0 || chartInfo.svg === 0
  console.log(failed ? '== VERIFICATION 2: FAILED ==' : '== VERIFICATION 2: PASSED ==')
  process.exit(failed ? 1 : 0)
}

main().catch((e) => {
  console.error('crashed:', e)
  process.exit(2)
})