// Run with node --test tests/browser/site-visits.cjs. No network or browser required.
const test = require('node:test')
const assert = require('node:assert/strict')
const vm = require('node:vm')
const { readFileSync } = require('node:fs')
const script = new vm.Script(readFileSync(require.resolve('../../site/visits.js'), 'utf8'))

function browser() {
  const requests = []
  const store = new Map()
  const localStorage = {
    getItem: k => store.get(k),
    setItem: (k,v) => store.set(k,v),
    removeItem: k => store.delete(k)
  }
  async function open(path, { now = '2026-12-27T15:55:00Z', enabled = true,
    origin = 'https://victor-xiaoyu-ye.github.io', navigator = {}, ok = true } = {}) {
    const window = {}
    window.top = window
    const context = {
      window, navigator, location: { origin, pathname: path, search: '?token=secret', hash: '#draft' },
      document: { visibilityState: 'visible', addEventListener() {}, removeEventListener() {} },
      localStorage: enabled ? localStorage : null,
      Date: class extends Date { static now() { return Date.parse(now) } },
      fetch: async (url, opts) => { requests.push({url, ...opts}); return {ok} }
    }
    script.runInNewContext(context)
    await new Promise(resolve => setImmediate(resolve))
  }
  return { open, requests, store }
}

test('one visitor across pages, daily reset at midnight in China, no URL or ID in the request', async () => {
  const { open, requests, store } = browser()
  for (const path of ['', 'en/', 'guide/', 'en/guide/index.html', '']) await open('/Cantori/' + path)
  await open('/Cantori/en/', {now:'2026-12-27T16:00:00Z'})
  assert.deepEqual(requests.map(r => r.body), ['home.first','en.view','guide.view','manual.view','home.view','en.daily'])
  assert.deepEqual([...store.values()], ['2026-12-28'])
  for (const req of requests) {
    assert.equal(req.credentials, 'omit')
    assert.equal(req.referrerPolicy, 'no-referrer')
    assert.equal(new URL(req.url).pathname, '/api/visit')
    assert.equal(new URL(req.url).search, '')
  }
})

test('ignores other sites and opt-outs, tolerates disabled storage and retries after failure', async () => {
  const { open, requests } = browser()
  await open('/')
  await open('/Cantori/', {origin:'https://example.org'})
  await open('/Cantori/', {navigator:{globalPrivacyControl:true}})
  await open('/Cantori/', {navigator:{doNotTrack:'1'}})
  assert.equal(requests.length, 0)
  await open('/Cantori/', {enabled:false})
  await open('/Cantori/', {ok:false})
  await open('/Cantori/')
  assert.deepEqual(requests.map(r => r.body), ['home.view','home.first','home.first'])
})
