// Optional browser regression test. Run with Node, playwright-core and Chrome
// installed. All network traffic, including the local agent API, is mocked.
const {chromium} = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const assets = path.resolve(__dirname,'../../src/cantori/web')

async function test(page) {
  const errors = []
  page.on('pageerror',e=>errors.push(e.message))
  const agents = ['codex','claude','agy','dsh','pi','opencode','gemini-cli']
  const sources = Object.fromEntries(agents.map(key=>[key,[]]))
  const drivers = Object.fromEntries(agents.map(key=>[key,{installed:true}]))
  const reads = new Map()
  let saved, releaseReplies
  const holdReplies = new Promise(resolve=>{releaseReplies=resolve})
  async function api(data) {
    switch(data.action) {
      case 'init': return {drivers,sources,profiles:[],followed:[],cwd:'/project',theme:'system',
        desktop:{target:'mac-arm64',version:'1.0.0'}}
      case 'history': return []
      case 'native.list': return Array.from({length:150},(_,i)=>({
        source:data.source,nativeId:String(i),title:'Test '+i,cwd:'/project',updated:1700000000000-i
      }))
      case 'native.preview': return {messages:[]}
      case 'welcome.done':
      case 'workspace.focus': return {}
      case 'create': return {sessionId:data.key,turnId:data.request}
      case 'read': {
        const n = (reads.get(data.turn)||0)+1
        reads.set(data.turn,n)
        if (n===1) return {status:'running',text:'Partial reply'}
        await holdReplies
        return {status:'completed',text:'**Complete** '+data.turn}
      }
      case 'save':
        saved = data.room
        return {revision:data.revision+1,agents:saved.members.map(m=>m.harness),cwd:saved.cwd}
      default: errors.push('Unexpected API '+data.action); return {}
    }
  }
  await page.route('**/*',async route=>{
    const request = route.request()
    const {pathname} = new URL(request.url())
    if (pathname==='/api') return route.fulfill({json:await api(request.postDataJSON())})
    const file = pathname==='/' ? 'index.html' : pathname.slice(1)
    if (!/^[\w-]+\.(html|js|css|svg)$/.test(file)) return route.abort()
    return route.fulfill({path:path.join(assets,file)})
  })
  await page.addInitScript(()=>{
    window.updateRequests = []
    window.webkit = {messageHandlers:{cantoriUpdates:{postMessage:x=>updateRequests.push(x)}}}
    const frames = window.framesPainted = []
    const clear = CanvasRenderingContext2D.prototype.clearRect
    CanvasRenderingContext2D.prototype.clearRect = function(...args) {
      if (this.canvas.matches('.flow canvas:last-child')) frames.push(performance.now())
      return clear.apply(this,args)
    }
  })
  await page.goto('http://127.0.0.1/')
  await page.locator('.proceed:enabled').waitFor()
  await page.locator('.welcome-top .update-entry').click()
  assert.deepEqual(await page.evaluate(()=>updateRequests),['check'])
  await page.waitForFunction(()=>framesPainted.length>2)
  // Compare paints with the actual rAF callbacks instead of assuming 60 Hz.
  const paints = count=>page.evaluate(async n=>{
    const next = ()=>new Promise(resolve=>requestAnimationFrame(resolve))
    await next()
    const first = framesPainted.length
    for (let i=0;i<n;i++) await next()
    return framesPainted.length-first
  },count)
  assert.equal(await paints(35),35)
  await page.emulateMedia({reducedMotion:'reduce'})
  await page.waitForTimeout(120)
  assert.equal(await paints(8),0)
  await page.emulateMedia({reducedMotion:'no-preference',colorScheme:'dark'})
  await page.waitForTimeout(150)
  assert.equal(await paints(12),12)
  await page.locator('.proceed').click()
  await page.locator('.pick-item').first().waitFor()
  assert.equal(await paints(6),0)
  const row = await page.locator('.pick-item').first().elementHandle()
  await page.locator('.pick-tick').nth(1).click()
  await page.locator('.pick-title').nth(2).click()
  assert.ok(await row.evaluate(node=>node.isConnected))
  await page.keyboard.press('Escape')
  await page.getByRole('button',{name:'Skip for now'}).click()
  await page.locator('.onboarding').waitFor({state:'detached'})
  await page.locator('aside .update-entry').click()
  assert.deepEqual(await page.evaluate(()=>updateRequests),['check','check'])
  const restartSafe = ()=>page.evaluate(()=>window.cantoriCanRestart())
  assert.equal(await restartSafe(),true)
  await page.waitForTimeout(200)
  assert.equal(await paints(12),12)
  // Eight concurrent replies must keep the question node, original order
  // and scroll position while more text is being received.
  await page.locator('.team-actions .invite').first().click()
  for (let i=0;i<5;i++) await page.locator('dialog .driver').first().click()
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('.member').count(),8)
  await page.locator('#prompt').fill('Long question\n'.repeat(120))
  assert.equal(await restartSafe(),false)
  await page.locator('.send').click()
  await page.getByRole('button',{name:'Confirm and send'}).click()
  await page.waitForFunction(()=>document.querySelectorAll('.messages .answer .content').length===8)
  assert.equal(await restartSafe(),false)
  const question = await page.locator('.messages .question').elementHandle()
  await page.locator('.stream').evaluate(n=>n.scrollTop=27)
  releaseReplies()
  await page.waitForFunction(()=>document.querySelectorAll('.node[data-state=completed]').length===8 &&
    document.querySelector('.send').title==='Send')
  assert.ok(await question.evaluate(node=>node.isConnected))
  assert.equal(await page.locator('.stream').evaluate(n=>n.scrollTop),27)
  assert.equal(saved.messages.length,9)
  assert.equal(await restartSafe(),true)
  assert.deepEqual(await page.locator('.messages .answer .content').allTextContents(),
    saved.messages.slice(1).map(m=>'Complete '+m.turn))
  assert.equal(await paints(6),0)
  assert.deepEqual(errors,[])
}

;(async()=>{
  const browser = await chromium.launch({channel:'chrome'})
  try {
    const page = await browser.newPage({viewport:{width:1400,height:878},locale:'en-US',
      deviceScaleFactor:2,reducedMotion:'no-preference'})
    page.setDefaultTimeout(10000)
    await test(page)
    console.log('Passed particle cadence, reduced motion, history selection and eight parallel replies.')
  } finally { await browser.close() }
})().catch(err=>{console.error(err);process.exitCode=1})
