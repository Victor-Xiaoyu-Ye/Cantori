// Run with playwright-core and Chrome. No real update, account or network is used.
const {chromium} = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const assets = path.resolve(__dirname,'../../src/cantori/web')

async function test(browser, zh) {
  const page = await browser.newPage({locale:zh?'zh-CN':'en-US',colorScheme:zh?'dark':'light'})
  page.setDefaultTimeout(5000)
  const errors = []
  page.on('pageerror',e=>errors.push(e.message))
  await page.route('**/*',route=>{
    const name = new URL(route.request().url()).pathname.slice(1)
    if (!name) return route.fulfill({contentType:'text/html',body:'<title>Cantori</title><dialog></dialog><div id="toast" hidden></div>'})
    if (!/^[\w-]+\.(js|svg|css)$/.test(name)) {
      errors.push(name)
      return route.abort()
    }
    return route.fulfill({path:path.join(assets,name)})
  })
  await page.goto('http://127.0.0.1/')
  await page.evaluate(async()=>{
    window.cantoriWindowsUpdates = true
    window.commands = []
    window.chrome.webview = new EventTarget()
    window.chrome.webview.postMessage = action=>commands.push(action)
    window.cantoriCanRestart = async ()=>!window.busy
    const {checkUpdates} = await import('/updates.js')
    window.showUpdates = ()=>checkUpdates({desktop:{target:'win-x64',version:'1.4.4'}})
    showUpdates()
  })
  const push = data=>page.evaluate(msg=>chrome.webview.dispatchEvent(new MessageEvent('message',{data:{
    type:'cantoriUpdate',version:'1.4.5',mode:'manual',size:100,...msg
  }})),data)
  const commands = ()=>page.evaluate(()=>window.commands)
  const click = name=>page.getByRole('button',{name,exact:true}).click()
  const primary = ()=>page.locator('dialog .primary').click()
  await push({state:'checking'})
  await push({state:'available'})
  await page.locator('select').selectOption('notify')
  await push({state:'available',mode:'notify'})
  await primary()
  await push({state:'downloading',received:42})
  assert.equal(await page.locator('progress').evaluate(node=>node.value),42)
  await primary()
  await push({state:'ready'})
  assert.equal(await page.locator('dialog').isVisible(),false)
  await page.evaluate(()=>showUpdates())
  await push({state:'ready'})
  await click(zh?'退出时安装':'Install on quit')
  await push({state:'ready',scheduled:true})
  await click(zh?'本次跳过':'Skip this time')
  await page.locator('select').selectOption('auto')
  await push({state:'ready',mode:'auto',scheduled:true})
  await page.evaluate(()=>window.busy=true)
  await primary()
  assert.ok(!(await commands()).includes('restart'))
  await page.evaluate(()=>window.busy=false)
  await primary()
  assert.deepEqual(await commands(),['check','notify','download','check','later','unschedule','auto','restart'])
  await push({state:'failed',error:'verify'})
  await page.getByText(/校验失败|Verification failed/).waitFor()
  await primary()
  await push({state:'current'})
  await page.locator('select').selectOption('manual')
  assert.deepEqual((await commands()).slice(-2),['check','manual'])
  await primary()
  assert.deepEqual(errors,[])
  await page.close()
}

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try {
    await test(browser,true)
    await test(browser,false)
    console.log('Windows update controls, progress, consent, install on quit and busy guard passed.')
  } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1})
