// Requires an editable Cantori install and Chrome. Only the local preview
// endpoint receives unmocked API calls, and all files are temporary fixtures.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { chromium } from 'playwright-core'

test('project files, line focus, zoom and one-off HTTPS consent', {timeout:35000}, async t=>{
  const home = await mkdtemp(join(tmpdir(),'cantori-media-'))
  const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
  await writeFile(join(home,'icon.png'),Buffer.from(png,'base64'))
  await writeFile(join(home,'demo.py'),Array.from({length:90},(_,n)=>'# '+(n+1)).join('\n'))
  const server = spawn('cantori',['--home',home,'--state-dir',join(home,'state'),'web','--no-open'],{cwd:home})
  t.after(async()=>{
    if (server.exitCode===null) server.kill()
    await rm(home,{recursive:true,force:true})
  })
  const {value} = await createInterface({input:server.stdout})[Symbol.asyncIterator]().next()
  const url = new URL(value.match(/http:\/\/\S+/)[0])
  const browser = await chromium.launch({channel:'chrome'})
  t.after(()=>browser.close())
  const page = await browser.newPage({locale:'en-US',viewport:{width:540,height:800}})
  page.setDefaultTimeout(4000)
  const errors = [], requests = []
  page.on('pageerror',e=>errors.push(e.message))
  await page.route('**/*',route=>{
    const req = route.request(), dest = new URL(req.url())
    if (dest.origin!==url.origin) {
      errors.push(dest.href)
      return route.abort()
    }
    if (dest.pathname!=='/api') return route.continue()
    const data = req.postDataJSON()
    if (data.action==='media.preview') {
      requests.push(data)
      if (data.url) return route.fulfill({json:{mime:'image/png',base64:png}})
      return route.continue()
    }
    return route.fulfill({json:data.action==='init' ?
      {welcomed:true,cwd:home,theme:'system',drivers:{},sources:{},profiles:[],followed:[]} : []})
  })
  await page.goto(url.href)
  await page.locator('.landing').waitFor()
  const text = ['`demo.py:70` [Start](demo.py#L1) `C:\\project\\src\\demo.py:9:2`',
    '![Logo](icon.png)', '![External](https://example.org/asset.png)'].join('\n\n')
  await page.evaluate(async text=>{
    const {reply} = await import('/reply.js')
    document.querySelector('.landing').replaceChildren(reply(text))
  },text)
  assert.equal(requests.length,0)
  const file = page.locator('.media-file')
  assert.equal(await file.count(),3)
  await file.first().click()
  const current = page.locator('dialog[open] .media-file-lines .current')
  assert.equal(await current.innerText(),'# 70')
  assert.ok(await current.evaluate(el=>el.parentNode.scrollTop>0))
  await page.keyboard.press('Escape')
  await file.nth(1).click()
  assert.equal(await current.innerText(),'# 1')
  await page.keyboard.press('Escape')
  const image = page.locator('.media-preview')
  await image.first().click()
  await image.first().locator('canvas').waitFor()
  await image.first().click()
  await page.locator('.media-zoom').click()
  assert.equal(await page.locator('.media-zoom.actual').count(),1)
  await page.keyboard.press('Escape')
  await image.last().click()
  assert.equal(await page.locator('dialog strong').innerText(),'example.org')
  await page.keyboard.press('Escape')
  assert.equal(requests.length,3)
  await image.last().click()
  await page.locator('.media-image a').evaluate(link=>{ link.href = 'https://changed.example.org/other.png' })
  await page.locator('dialog .primary').click()
  await image.last().locator('canvas').waitFor()
  assert.equal(requests.length,4)
  assert.deepEqual(requests.at(-1),{action:'media.preview',url:'https://example.org/asset.png',allowHost:'example.org'})
  assert.deepEqual(errors,[])
})
