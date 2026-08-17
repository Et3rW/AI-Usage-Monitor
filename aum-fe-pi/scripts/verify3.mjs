/**
 * Feature verification for the overview model selector:
 * 1. The main panel shows only models with a connected (configured) account —
 *    a registered provider without an account (mock "anthropic/Claude") must
 *    render no card and no selector chip.
 * 2. The selector lets the user choose which models appear; the choice
 *    persists across reloads (localStorage) and the settings page reports it.
 * 3. Hiding every model shows a dedicated empty state while the selector stays
 *    reachable.
 *
 * Starts the mock API (in-process) + vite dev server, then drives headless Edge.
 * Usage: node scripts/verify3.mjs            (dev server, http://localhost:5199)
 *        BASE_URL=... node scripts/verify3.mjs (e.g. preview on :4180)
 */
import { spawn } from 'node:child_process'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'
import { createMockServer } from './mock-api.mjs'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
const BASE = process.env.BASE_URL || 'http://localhost:5199'
const DEBUG_PORT = 9222
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const results = []
const check = (name, ok, extra = '') => {
  results.push(ok)
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? `  (${extra})` : ''}`)
}

async function waitFor(url, timeoutMs = 30000) {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    try {
      const resp = await fetch(url)
      if (resp.ok) return true
    } catch {
      /* not up yet */
    }
    await sleep(500)
  }
  return false
}

async function main() {
  // ---- servers ----
  const mock = createMockServer()
  await new Promise((resolve, reject) => {
    mock.once('error', reject)
    mock.listen(8000, '127.0.0.1', resolve)
  })
  console.log('mock API on http://127.0.0.1:8000')

  if (await waitFor(BASE, 1500)) {
    console.error(`port for ${BASE} is already serving — refusing to run over a stale server`)
    process.exit(2)
  }

  let vite = null
  if (!BASE.includes('4180')) {
    vite = spawn(process.execPath, ['node_modules/vite/bin/vite.js'], {
      cwd: ROOT,
      stdio: 'ignore',
      windowsHide: true,
    })
  }
  const killVite = () => {
    try {
      vite?.kill()
    } catch {
      /* ignore */
    }
  }
  process.on('exit', killVite)

  const up = await waitFor(BASE)
  check(`dev server reachable at ${BASE}`, up)
  if (!up) {
    console.error('vite dev server did not come up')
    process.exit(1)
  }

  // ---- browser (launch Edge ourselves: the sandbox forbids puppeteer's
  //      internal pipe-stdio spawn, so connect over CDP instead) ----
  const profileDir = path.join(os.tmpdir(), `aum-verify3-${Date.now()}`)
  const edge = spawn(
    EDGE,
    [
      '--headless=new',
      '--no-sandbox',
      '--disable-gpu',
      `--remote-debugging-port=${DEBUG_PORT}`,
      `--user-data-dir=${profileDir}`,
      'about:blank',
    ],
    { stdio: 'ignore', windowsHide: true },
  )
  const killEdge = () => {
    try {
      edge.kill()
    } catch {
      /* ignore */
    }
  }
  process.on('exit', killEdge)

  let wsEndpoint = null
  for (let i = 0; i < 40 && !wsEndpoint; i++) {
    try {
      const resp = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json/version`)
      if (resp.ok) {
        const j = await resp.json()
        if (j.webSocketDebuggerUrl) wsEndpoint = j.webSocketDebuggerUrl
      }
    } catch {
      /* not up yet */
    }
    if (!wsEndpoint) await sleep(500)
  }
  check('edge CDP endpoint reachable', Boolean(wsEndpoint))
  if (!wsEndpoint) {
    console.error('could not reach Edge debugging endpoint')
    killEdge()
    process.exit(1)
  }

  const browser = await puppeteer.connect({
    browserWSEndpoint: wsEndpoint,
    defaultViewport: { width: 1440, height: 900 },
  })
  const page = await browser.newPage()
  const consoleErrors = []
  const pageErrors = []
  const failedRequests = []
  page.on('console', (m) => {
    if (m.type() === 'error') consoleErrors.push(m.text())
  })
  page.on('pageerror', (e) => pageErrors.push(String(e.stack || e)))
  page.on('requestfailed', (req) => {
    failedRequests.push(`${req.method()} ${req.url()} -> ${req.failure()?.errorText}`)
  })

  const chipTexts = () =>
    page.evaluate(() =>
      [...document.querySelectorAll('[data-testid="model-chip"]')].map((el) => el.textContent.trim()),
    )
  const clickChip = (text) =>
    page.evaluate((label) => {
      const el = [...document.querySelectorAll('[data-testid="model-chip"]')].find(
        (x) => x.textContent.trim() === label,
      )
      if (!el) return false
      el.click()
      return true
    }, text)
  const cardCount = () =>
    page.evaluate(() => document.querySelectorAll('.cardsGrid > button').length)
  const bodyText = () => page.evaluate(() => document.body.innerText)
  const storedHidden = () =>
    page.evaluate(() => localStorage.getItem('aum.overview.hiddenModels.v1'))

  try {
    console.log('== loading overview ==')
    await page.goto(BASE + '/#/', { waitUntil: 'domcontentloaded', timeout: 30000 })
    await sleep(3500)

    // 1. selector chips: only connected providers, no Claude
    const chips = await chipTexts()
    check(
      'chips = 全部显示 + OpenCode + ChatGPT Codex + DeepSeek (no Claude)',
      chips.length === 4 &&
        chips.includes('全部显示') &&
        chips.includes('OpenCode') &&
        chips.includes('ChatGPT Codex') &&
        chips.includes('DeepSeek') &&
        !chips.includes('Claude'),
      JSON.stringify(chips),
    )

    // 2. cards: 3 rendered, Claude absent
    const cards1 = await cardCount()
    const text1 = await bodyText()
    check('exactly 3 service cards (unconnected model hidden)', cards1 === 3, `cards=${cards1}`)
    check('Claude card absent from main panel', !text1.includes('Claude'))
    check('stored selection starts empty', (await storedHidden()) === null || (await storedHidden()) === '[]')

    // 3. toggle OpenCode off → its card disappears, localStorage updated
    check('click OpenCode chip', await clickChip('OpenCode'))
    await sleep(600)
    const cards2 = await cardCount()
    const hidden2 = await storedHidden()
    check('OpenCode card hidden after toggle', cards2 === 2, `cards=${cards2}`)
    check('selection persisted to localStorage', hidden2 === '["opencode-go"]', `stored=${hidden2}`)

    // 4. reload → selection survives
    await page.reload({ waitUntil: 'domcontentloaded' })
    await sleep(3000)
    const cards3 = await cardCount()
    check('selection survives reload', cards3 === 2, `cards=${cards3}`)

    // 5. show all → everything back
    check('click 全部显示', await clickChip('全部显示'))
    await sleep(600)
    const cards4 = await cardCount()
    const hidden4 = await storedHidden()
    check('all cards back after 全部显示', cards4 === 3, `cards=${cards4}`)
    check('stored selection cleared', hidden4 === '[]', `stored=${hidden4}`)

    // 6. hide everything → dedicated empty state, selector still reachable
    for (const label of ['OpenCode', 'ChatGPT Codex', 'DeepSeek']) {
      check(`click ${label}`, await clickChip(label))
      await sleep(300)
    }
    const cards5 = await cardCount()
    const text5 = await bodyText()
    const chipsAfter = await chipTexts()
    check('all cards hidden', cards5 === 0, `cards=${cards5}`)
    check('empty state shown (未选择要显示的模型)', text5.includes('未选择要显示的模型'))
    check('selector still reachable when nothing shown', chipsAfter.length === 4, JSON.stringify(chipsAfter))
    check('click 全部显示 (restore)', await clickChip('全部显示'))
    await sleep(600)
    check('restored after show-all', (await cardCount()) === 3)

    // 7. settings page reports the hidden-model count
    await page.evaluate(() => { location.hash = '#/settings' })
    await sleep(2000)
    const textSettings0 = await bodyText()
    check('settings shows 当前隐藏 0 个模型', textSettings0.includes('当前隐藏 0 个模型'))
    await page.evaluate(() => { location.hash = '#/' })
    await sleep(2000)
    check('hide DeepSeek for settings count', await clickChip('DeepSeek'))
    await sleep(600)
    await page.evaluate(() => { location.hash = '#/settings' })
    await sleep(2000)
    const textSettings1 = await bodyText()
    check('settings shows 当前隐藏 1 个模型', textSettings1.includes('当前隐藏 1 个模型'))
    await page.evaluate(() => { location.hash = '#/' })
    await sleep(1500)
    check('restore DeepSeek', await clickChip('DeepSeek'))
    await sleep(500)

    // 8. no console / page / request errors
    check('no console errors', consoleErrors.length === 0, consoleErrors.join(' | ').slice(0, 200))
    check('no page errors', pageErrors.length === 0, pageErrors.join(' | ').slice(0, 200))
    check('no failed requests', failedRequests.length === 0, failedRequests.join(' | ').slice(0, 200))
  } finally {
    await browser.disconnect()
    killEdge()
    killVite()
    mock.close()
  }

  const failed = results.some((r) => !r)
  console.log(failed ? '\n== VERIFICATION 3: FAILED ==' : '\n== VERIFICATION 3: PASSED ==')
  process.exit(failed ? 1 : 0)
}

main().catch((e) => {
  console.error('verification crashed:', e)
  process.exit(2)
})
