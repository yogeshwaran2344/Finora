// Run against a local app and an isolated Chromium browser with remote debugging enabled.
import { mkdirSync, writeFileSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
const base = process.env.FINPASS_UI_URL || 'http://localhost:5173'
const debug = process.env.BROWSER_DEBUG_URL || 'http://127.0.0.1:9222'
const email = process.env.FINPASS_TEST_EMAIL
const password = process.env.FINPASS_TEST_PASSWORD
if (!email || !password) throw Error('Set FINPASS_TEST_EMAIL and FINPASS_TEST_PASSWORD for a synthetic account')
const target = await (await fetch(debug + '/json/new?' + base + '/welcome', { method: 'PUT' })).json()
console.log('Opened browser target')
const ws = new WebSocket(target.webSocketDebuggerUrl)
await new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(Error('Browser socket connection timed out')), 10000)
  ws.onopen = () => { clearTimeout(timer); resolve() }
  ws.onerror = e => { clearTimeout(timer); reject(e) }
})
console.log('Connected to browser')
let id = 0
const pending = new Map(), errors = []
ws.onmessage = e => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) {
    const [resolve, reject] = pending.get(m.id); pending.delete(m.id)
    if (m.error) reject(Error(m.error.message)); else resolve(m.result)
  }
  if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.text)
  if (m.method === 'Page.javascriptDialogOpening') void call('Page.handleJavaScriptDialog', { accept: true })
}
function call(method, params = {}) {
  return new Promise((resolve, reject) => {
    const n = ++id
    const timer = setTimeout(() => { pending.delete(n); reject(Error('Browser command timed out: ' + method)) }, method === 'Page.navigate' ? 30000 : 15000)
    pending.set(n, [v => { clearTimeout(timer); resolve(v) }, e => { clearTimeout(timer); reject(e) }])
    ws.send(JSON.stringify({ id: n, method, params }))
  })
}
async function evaluate(expression) {
  const r = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
  if (r.exceptionDetails) throw Error(r.exceptionDetails.text)
  return r.result.value
}
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
async function until(expression) {
  for (let i = 0; i < 50; i++) {
    try { if (await evaluate(expression)) return } catch {}
    await pause(200)
  }
  throw Error('Timed out waiting for ' + expression)
}
async function clickText(label) {
  await evaluate(`(() => { const b = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === ${JSON.stringify(label)}); if (!b) throw Error('Button missing'); b.click() })()`)
}
async function setLabel(label, value) {
  await evaluate(`(() => {
    const l = [...document.querySelectorAll('label')].find(l => l.firstChild?.textContent.trim() === ${JSON.stringify(label)});
    const el = l?.querySelector('input'); if (!el) throw Error('Input missing');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(value)});
    el.dispatchEvent(new Event('input', { bubbles: true }));
  })()`)
}
async function selectLabel(label, value) {
  await evaluate(`(() => {
    const l = [...document.querySelectorAll('label')].find(l => l.firstChild?.textContent.trim() === ${JSON.stringify(label)});
    const el = l?.querySelector('select'); if (!el) throw Error('Select missing');
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, ${JSON.stringify(value)});
    el.dispatchEvent(new Event('change', { bubbles: true }));
  })()`)
}
async function page(path) {
  console.log('Checking', path)
  if (await evaluate('location.href') !== base + path) await call('Page.navigate', { url: base + path })
  for (let i = 0; i < 30; i++) {
    await pause(300)
    const r = await evaluate('({path:location.pathname,text:document.body?.innerText || ""})')
    if (r.text && !r.text.includes('Loading workspace')) {
      if (r.text.includes('Unexpected Application Error')) throw Error('Broken page ' + path)
      return r
    }
  }
  throw Error('Page did not load ' + path)
}
async function emailCode(address) {
  for (let i = 0; i < 40; i++) {
    let files = []
    try { files = readdirSync(process.env.FINPASS_QA_MAILBOX).filter(f => f.endsWith('.eml')) } catch {}
    for (const file of files) {
      const mail = readFileSync(join(process.env.FINPASS_QA_MAILBOX, file), 'utf8')
      const code = mail.match(/Your FINORA verification code is ([0-9]{6})/)
      if (mail.split(/\r?\n/).some(line => line === 'To: ' + address) && code) return code[1]
    }
    await pause(200)
  }
  throw Error('Synthetic email code was not captured')
}
async function fillAndSubmit(values) {
  await evaluate(`(() => {
    for (const [name,value] of ${JSON.stringify(Object.entries(values))}) {
      const el = document.querySelector('input[name="'+name+'"]')
      if (!el) throw Error('Missing input '+name)
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,value)
      el.dispatchEvent(new Event('input',{bubbles:true}))
    }
    document.querySelector('form').requestSubmit()
  })()`)
}
async function enterEmailCode(address) {
  await until(`!!document.querySelector('input[name="code"]')`)
  await fillAndSubmit({ code: await emailCode(address) })
}
try {
  await call('Page.enable'); await call('Runtime.enable')
  for (const path of ['/welcome','/demo','/login','/register','/forgot','/verify','/reset']) await page(path)
  await page('/register')
  await until(`!![...document.querySelectorAll('a')].find(a => a.textContent === 'Set up Gmail email delivery')`)
  await evaluate(`[...document.querySelectorAll('a')].find(a => a.textContent === 'Set up Gmail email delivery').click()`)
  await until(`!!document.querySelector('input[name="password"]') && document.body.innerText.includes('FINORA email setup')`)
  console.log('PASS integrated local email setup form')
  const signupEmail = 'signup-' + email
  await page('/register')
  await until(`!!document.querySelector('input[name="name"]')`)
  await fillAndSubmit({ name: 'Synthetic Signup QA', phone: '90000 00000', email: signupEmail, password, confirm: password })
  await enterEmailCode(signupEmail)
  await until(`location.pathname === '/dashboard'`)
  await evaluate(`fetch(${JSON.stringify(process.env.FINPASS_TEST_API_URL + '/auth/logout')},
    {method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},body:'{}'}).then(r => r.ok)`)
  console.log('PASS registration, email verification and dashboard')
  await page('/passport')
  for (let i = 0; i < 20 && await evaluate('location.pathname') !== '/login'; i++) await pause(200)
  if (await evaluate('location.pathname') !== '/login') throw Error('Protected route did not redirect')
  await evaluate(`(() => {
    for (const [name,value] of ${JSON.stringify([['email',email],['password',password]])}) {
      const el = document.querySelector('input[name="'+name+'"]')
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,value)
      el.dispatchEvent(new Event('input',{bubbles:true}))
    }
    document.querySelector('form').requestSubmit()
  })()`)
  await enterEmailCode(email)
  for (let i = 0; i < 40 && await evaluate('location.pathname') !== '/passport'; i++) await pause(200)
  if (await evaluate('location.pathname') !== '/passport') throw Error('Login or return navigation failed')
  const routes = ['/dashboard','/passport','/vault','/obligations','/dependencies','/contacts','/emergency','/assistant','/settings']
  for (const mobile of [false, true]) {
    await call('Emulation.setDeviceMetricsOverride', { width: mobile ? 390 : 1440, height: 844, deviceScaleFactor: 1, mobile })
    for (const path of routes) {
      const r = await page(path)
      if (r.path !== path) throw Error('Unexpected redirect ' + path)
      const width = await evaluate('({viewport:window.innerWidth,page:document.documentElement.scrollWidth})')
      if (width.page > width.viewport + 2) throw Error('Horizontal overflow ' + path)
      if (process.env.FINPASS_QA_SCREENSHOTS) {
        const dir = process.env.FINPASS_QA_SCREENSHOTS
        mkdirSync(dir, { recursive: true })
        const shot = await call('Page.captureScreenshot')
        writeFileSync(join(dir, `${mobile ? 'mobile' : 'desktop'}-${path.slice(1)}.png`), Buffer.from(shot.data, 'base64'))
      }
      console.log(mobile ? 'mobile' : 'desktop', path)
    }
  }
  await call('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
  await page('/passport')
  await until(`document.body.innerText.includes('Financial passport')`)
  await clickText('Add record')
  await until(`!!document.querySelector('[role="dialog"]')`)
  await setLabel('Record name', 'Synthetic QA checking')
  await setLabel('Value / outstanding balance', '18450')
  await clickText('Save record')
  await until(`document.body.innerText.includes('Synthetic QA checking') && !document.querySelector('[role="dialog"]')`)
  await evaluate(`document.querySelector('[aria-label="Edit Synthetic QA checking"]').click()`)
  await setLabel('Value / outstanding balance', '19000')
  await clickText('Save record')
  await until(`!document.querySelector('[role="dialog"]')`)
  await page('/dashboard')
  await until(`document.body.innerText.includes('19,000')`)
  if (process.env.FINPASS_TEST_API_URL) {
    const apiBase = process.env.FINPASS_TEST_API_URL
    const obligation = await evaluate(`fetch(${JSON.stringify(apiBase + '/obligations')}, {method:'POST', credentials:'include', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name:'Synthetic QA EMI',category:'emi',due:'2027-04-15',currency:'USD'})}).then(r => r.json())`)
    if (!obligation.id) throw Error('Could not create synthetic obligation')
    await page('/dependencies')
    await until(`document.body.innerText.includes('Synthetic QA checking')`)
    await clickText('Add relationship')
    await selectLabel('To', 'obligation:' + obligation.id)
    await setLabel('Relationship description', 'Funds repayment')
    await clickText('Save relationship')
    await until(`document.body.innerText.includes('Funds repayment') && !document.querySelector('[role="dialog"]')`)
    await evaluate(`document.querySelector('[aria-label="Edit relationship"]').click()`)
    await setLabel('Relationship description', 'Repayment source')
    await clickText('Save relationship')
    await until(`document.body.innerText.includes('Repayment source')`)
    await evaluate(`document.querySelector('[aria-label="Delete relationship"]').click()`)
    await until(`!document.body.innerText.includes('Repayment source')`)
    await evaluate(`fetch(${JSON.stringify(apiBase + '/obligations/' + obligation.id)}, {method:'DELETE',credentials:'include'})`)
    console.log('PASS dependency map create, edit and delete')
  }
  await page('/passport')
  await until(`!!document.querySelector('[aria-label="Delete Synthetic QA checking"]')`)
  await evaluate(`document.querySelector('[aria-label="Delete Synthetic QA checking"]').click()`)
  await until(`!document.body.innerText.includes('Synthetic QA checking')`)
  await page('/dashboard')
  await until(`document.body.innerText.includes('Financial dashboard') && !document.body.innerText.includes('19,000')`)
  console.log('PASS passport create, edit, dashboard update and delete')
  await page('/passport')
  await until(`document.body.innerText.includes('Financial passport')`)
  await clickText('Add record')
  const payload = '<img src=x onerror=alert(1)>'
  await setLabel('Record name', payload)
  await clickText('Save record')
  await until(`document.body.innerText.includes(${JSON.stringify(payload)}) && !document.querySelector('[role="dialog"]')`)
  if (await evaluate(`!!document.querySelector('img[src="x"]')`)) throw Error('Stored HTML was interpreted as markup')
  await evaluate(`document.querySelector('[aria-label="Delete ${payload}"]').click()`)
  await until(`!document.body.innerText.includes(${JSON.stringify(payload)})`)
  console.log('PASS stored HTML rendered as text')
  if (errors.length) throw Error('Browser exceptions: ' + errors.join(', '))
} finally {
  ws.close()
  await fetch(debug + '/json/close/' + target.id).catch(() => {})
}
