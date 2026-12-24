import { after, test } from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'vite'

const vite = await createServer({ configFile: false, optimizeDeps: { noDiscovery: true, include: [] },
  server: { middlewareMode: true }, appType: 'custom' })
after(() => vite.close())
const finance = await vite.ssrLoadModule('/src/lib/finance.ts')
const apiModule = await vite.ssrLoadModule('/src/lib/api.ts')

test('financial formatting preserves unknown balances and currencies', () => {
  assert.equal(finance.formatMoney(null), '—')
  assert.equal(finance.formatMoney(0, 'USD'), '$0.00')
  assert.equal(finance.formatMoney(12345678), '₹1,23,45,678')
  assert.equal(finance.formatMoney('123456.50', 'INR'), '₹1,23,456.50')
  assert.match(finance.formatMoney('1234.50', 'GBP'), /£1,234\.50/)
  assert.equal(finance.statusLabel('needs_review'), 'Needs review')
  assert.equal(finance.statusLabel('processing_failed'), 'Processing failed')
  assert.equal(finance.human('document_supported'), 'Document supported')
})

test('API requests include credentials and JSON headers', async () => {
  const original = globalThis.fetch
  try {
    globalThis.fetch = async (url, options) => {
      assert.ok(url.endsWith('/records'))
      assert.equal(options.credentials, 'include')
      assert.equal(options.headers.get('Content-Type'), 'application/json')
      return new Response(JSON.stringify({ id: 'synthetic' }), { status: 201 })
    }
    assert.deepEqual(await apiModule.api('/records', apiModule.json('POST', { name: 'Synthetic' })), { id: 'synthetic' })
  } finally { globalThis.fetch = original }
})

test('API errors surface safely and expired sessions notify the UI', async () => {
  const originalFetch = globalThis.fetch, originalWindow = globalThis.window
  const events = []
  try {
    globalThis.window = { dispatchEvent: event => events.push(event.type) }
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Session expired' }), { status: 401 })
    await assert.rejects(apiModule.api('/records'), /Session expired/)
    assert.deepEqual(events, ['finpass-session-expired'])
    await assert.rejects(apiModule.api('/auth/login'), /Session expired/)
    assert.equal(events.length, 1)
    globalThis.fetch = async () => new Response('upstream failure', { status: 502 })
    await assert.rejects(apiModule.api('/records'), /Request failed \(502\)/)
  } finally { globalThis.fetch = originalFetch; globalThis.window = originalWindow }
})
