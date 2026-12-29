import { api } from './ui.js'

const wait = ms => new Promise(resolve => setTimeout(resolve, ms))
const frame = 1000 / 16
const previews = new WeakMap()
const changed = new Map()
let scheduled = false, nextPaint = 0

// Leave the real message intact for saves, copy and the next speaker. Coalesce
// bursts across agents, without splitting graphemes or simulating extra tokens.
export function visibleText(msg) {
  return msg.status === 'pending' ? previews.get(msg) ?? msg.text : msg.text
}

function flush() {
  scheduled = false
  nextPaint = performance.now() + frame
  for (const [msg, queue] of changed) {
    previews.set(msg, msg.text)
    queue(msg)
  }
  changed.clear()
}

function preview(msg, prior, queue) {
  if (prior === msg.text) return
  if (!previews.has(msg)) previews.set(msg, prior || '')
  changed.set(msg, queue)
  if (scheduled) return
  const remaining = nextPaint - performance.now()
  if (remaining <= 0) return flush()
  scheduled = true
  setTimeout(flush, remaining)
}

// One request per room, even when eight agents are speaking. No dependency
// on animation frames, which pause when the window is hidden.
const watching = new Map()
let running = false

async function pump() {
  running = true
  while (watching.size) {
    const tickets = [...watching.keys()]
    const start = performance.now()
    let updates
    try {
      updates = await api('progress', {tickets})
    } catch {
      // A response might have been lost after a cursor moved. Reconcile
      // through the original exact-turn read instead of replaying any deltas.
    }
    for (const ticket of tickets) {
      const {msg, queue, done, deadline} = watching.get(ticket)
      const change = updates?.[ticket]
      if (!updates || change?.read || msg.status !== 'pending' || performance.now() >= deadline) {
        watching.delete(ticket)
        done()
      } else if (change) {
        const prior = msg.text
        msg.text = change.replace ?? (prior || '') + (change.append || '')
        preview(msg, prior, queue)
      }
    }
    const remaining = frame - (performance.now() - start)
    if (watching.size && remaining > 0) await wait(remaining)
  }
  running = false
}

export async function followTurn(msg, receipt, read, queue) {
  const deadline = performance.now() + 3600_000
  const ticket = receipt.progress
  let interval = 300
  try {
    if (ticket && !watching.has(ticket) && watching.size < 8) {
      await new Promise(done => {
        watching.set(ticket, {msg, queue, done, deadline})
        if (!running) pump()
      })
      interval = 0
    }
    // Native Codex and drivers without a log use the same filtered CLI read
    // as before. Back off on silent turns, speed up when text is arriving.
    let failures = 0
    for (let i = 0; msg.status === 'pending' && performance.now() < deadline; i++) {
      if (interval) await wait(interval)
      const prior = msg.text
      try {
        await read(msg)
        failures = 0
      } catch (error) {
        if (++failures > 2) throw error
        interval = 500 * failures
        continue
      }
      if (msg.status === 'unavailable' && i < 3) {
        msg.status = 'pending'
        msg.text = prior
      }
      if (msg.status !== 'pending') return
      preview(msg, prior, queue)
      interval = prior !== msg.text ? 300 : Math.min(2000, Math.max(300, interval * 1.5))
    }
    if (msg.status === 'pending') msg.status = 'paused'
  } finally {
    changed.delete(msg)
    previews.delete(msg)
  }
}
