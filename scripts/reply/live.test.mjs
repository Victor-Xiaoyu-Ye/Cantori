// Node 22+ can load the actual browser modules. No animation frames or agent
// processes here. The background-tab path must still reconcile each turn.
import assert from 'node:assert/strict'
import { test } from 'node:test'

Object.assign(globalThis, {
  sessionStorage:{language:'en', token:'fixture'}, location:{hash:''},
  document:{documentElement:{}, hidden:true}, history:{replaceState(){}},
})
const { followTurn, visibleText } = await import('../../src/cantori/web/live.js')

test('eight turns share the progress request and preserve canonical final text', async t => {
  const requests = [], paints = [], reads = []
  const messages = Array.from({length:8}, (_, id) => ({id, status:'pending'}))
  const tickets = messages.map(m => String(m.id).padStart(32, '0'))
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const data = JSON.parse(options.body)
    requests.push({url, token:options.headers.Authorization, data})
    const change = [{}, {append:'| 中文 |'}, {append:' 🙂 |'}, {replace:'whole'}, {read:true}][requests.length-1]
    return Response.json(Object.fromEntries(data.tickets.map(ticket => [ticket, change || {read:true}])))
  })
  async function read(msg) {
    reads.push(msg.text)
    msg.text = 'confirmed'
    msg.status = msg.id === 0 ? 'interrupted' : 'completed'
  }
  await Promise.all(messages.map(m => followTurn(m, {progress:tickets[m.id]}, read,
    msg => paints.push([msg.id, visibleText(msg)]))))
  assert.equal(requests.length, 5)
  for (const request of requests.slice(1)) {
    assert.deepEqual(request, {url:'/api', token:'Bearer fixture', data:{tickets, action:'progress'}})
  }
  assert.deepEqual(reads, Array(8).fill('whole'))
  assert.ok(paints.some(([,text]) => text === '| 中文 | 🙂 |'))
  assert.equal(messages[0].status, 'interrupted')
  assert.ok(messages.every(m => visibleText(m) === 'confirmed' && !('progress' in m)))
})

test('a lost response reconciles once with the original turn', async t => {
  const msg = {status:'pending', session:'session', turn:'turn'}
  let calls = 0
  t.mock.method(globalThis, 'fetch', async () => {
    if (++calls === 1) return Response.json({ticket:{append:'interim'}})
    throw Error('lost progress response')
  })
  const snapshots = []
  await followTurn(msg, {progress:'ticket'}, async m => {
    snapshots.push([m.session, m.turn, m.text])
    Object.assign(m, {status:'completed', text:'authoritative'})
  }, () => {})
  assert.equal(calls, 2)
  assert.deepEqual(snapshots, [['session','turn','interim']])
  assert.equal(visibleText(msg), 'authoritative')
})

test('native turns without an event ticket recover from delayed availability', async () => {
  const msg = {status:'pending'}
  const reads = ['unavailable', 'pending', 'completed']
  const paints = []
  await followTurn(msg, {}, async m => {
    m.status = reads.shift()
    m.text = m.status === 'unavailable' ? '' : m.status
  }, m => paints.push(visibleText(m)))
  assert.deepEqual(paints, ['pending'])
  assert.equal(visibleText(msg), 'completed')
})
