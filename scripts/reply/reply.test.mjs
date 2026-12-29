// Run npm test here with Chrome and an editable Cantori install on PATH.
// Exercise the real asset allowlist and CSP. All conversations are fixtures.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { chromium } from 'playwright-core'

const table = [
  '| 设计维度 | 建议方向 |',
  '| --- | --- |',
  '| 整体风格 | 暖灰纸墨、单色极简、克制精致 |',
  '| 品牌识别 | 保留声波、圆桌、统一线框图标 |',
  '| 色彩 | 身份保持单色，仅为运行状态和异常着色 |',
  '| 信息层级 | 减少重复入口、边框和大面积灰色控件 |',
  '| 圆桌 | 编排时展开，阅读时可折叠 |',
  '| 主对话区 | 强化排版节奏，让正文成为第一视觉焦点 |',
].join('\n')
const question = '## 评审 **样例** <i>保留原样</i>'
const code = 'const example = "<b>原文</b>"'
const reply = ['## 设计共识', table, '> **先试用**，再评估。', '1. 一\n2. 二\n   - [x] 完成',
  '```js\n'+code+'\n```', '<img src="/trap" onerror="alert(1)">',
  '[文档](https://example.org/guide) ![图片](https://example.org/image.png)',
  '[坏链接](javascript:alert(1)) [本地](file:///tmp) [伪装](https://user@example.org/)'].join('\n\n')

test('Markdown from preview to meeting, partial answer, export and reload', {timeout:45000}, async t=>{
  const home = await mkdtemp(join(tmpdir(),'cantori-reply-'))
  const server = spawn('cantori',['--home',home,'--state-dir',join(home,'state'),'web','--no-open'],{cwd:home})
  t.after(async()=>{
    if (server.exitCode===null) server.kill()
    await rm(home,{recursive:true,force:true})
  })
  const lines = createInterface({input:server.stdout})
  const {value} = await lines[Symbol.asyncIterator]().next()
  const url = new URL(value.match(/http:\/\/\S+/)[0])
  const browser = await chromium.launch({channel:'chrome'})
  t.after(()=>browser.close())
  const page = await browser.newPage({locale:'zh-CN',timezoneId:'Asia/Shanghai'})
  await page.clock.install({time:new Date('2025-03-03T15:57:00Z')})
  const issues = []
  page.on('pageerror',e=>issues.push(e.message))
  page.setDefaultTimeout(6000)
  await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:s=>window.copied=s}}))

  const origin = {source:'codex',nativeId:'sample'}
  const oldTime = Date.UTC(2020,1,2,20,5,6)
  const original = [{role:'user',text:'之前的问题',time:oldTime},
    {role:'assistant',text:table+'\n\n旧对话',time:oldTime+90000}]
  const record = {id:'r1',title:'界面评审',cwd:home,origin,agents:['Codex'],revision:1}
  const member = {key:'c',name:'Codex',harness:'codex',origin,originTitle:record.title,cwd:home}
  let room = {members:[member],messages:[],title:record.title,cwd:home,mode:'parallel'}
  let linked=false, reads=0, sends=0, finish
  const pause = new Promise(resolve=>{finish=resolve})
  async function api(req) {
    switch(req.action) {
      case 'init': return {welcomed:linked,cwd:home,theme:'system',drivers:{codex:{installed:true}},sources:{codex:[]},profiles:[],followed:[]}
      case 'history': return linked ? [record] : []
      case 'native.list': return [{...origin,cwd:home,title:record.title,updated:1}]
      case 'native.preview': return {...origin,messages:original}
      case 'native.link': linked=true; return [record.id]
      case 'workspace.focus': return {}
      case 'load': return {...record,room}
      case 'save': room=req.room; record.revision++; return record
      case 'native.bind': return {harness:'codex',session:'s1'}
      case 'send': sends++; assert.equal(req.message,question); return {sessionId:'s1',turnId:'t1'}
      case 'read':
        if (++reads===1) return {status:'running',text:table+'\n\n```js\nconst partial ='}
        await pause
        return {status:'completed',text:reply}
      default: throw Error(req.action)
    }
  }
  await page.route('**/*',async route=>{
    const req = route.request()
    const dest = new URL(req.url())
    if (dest.origin!==url.origin || dest.pathname==='/trap') {
      issues.push(dest.href)
      return route.abort()
    }
    if (dest.pathname==='/api') return route.fulfill({json:await api(req.postDataJSON())})
    return route.continue()
  })
  const loc = selector=>page.locator(selector)
  async function checkMessage(row,message) {
    await page.mouse.move(0,0)
    const time = row.locator('time.message-time')
    const stamp = message.receivedAt || message.time
    assert.equal(await time.getAttribute('datetime'),new Date(stamp).toISOString())
    assert.match(await time.getAttribute('title'),/\d+:\d+:\d+/)
    assert.match(await time.innerText(),/\d+:\d+/)
    const button = row.locator('.message-copy')
    assert.equal(await button.evaluate(b=>getComputedStyle(b).opacity),'1')
    await page.evaluate(()=>{window.copied=null})
    await button.click()
    assert.equal(await page.evaluate(()=>window.copied),message.text)
  }
  async function checkTable(parent) {
    const grid = loc(parent+' table')
    await grid.waitFor()
    assert.deepEqual(await grid.locator('th').allTextContents(),['设计维度','建议方向'])
    assert.equal(await grid.locator('tbody tr').count(),6)
  }
  await page.goto(url.href)
  await loc('.proceed:enabled').click()
  await checkTable('.preview-message')
  await checkMessage(loc('.preview-message').first(),original[0])
  await checkMessage(loc('.preview-message').last(),original[1])
  assert.match(await loc('.preview-message time').first().innerText(),/2020.*2.*3.*04:05/)
  await loc('.pick-tick').click()
  await loc('.pick-actions .primary').click()
  await checkTable('.history-block .answer')
  await checkMessage(loc('.history-block .question'),original[0])
  await checkMessage(loc('.history-block .answer'),original[1])
  await loc('#prompt').fill(question)
  await loc('.send').click()
  await loc('dialog .primary').click()
  const answer = '.messages .answer'
  const content = loc(answer+' .content')
  await checkTable(answer)
  assert.equal(await content.locator('pre').innerText(),'const partial =')
  await checkMessage(loc('.messages .question'),room.messages[0])
  await checkMessage(loc(answer),{...room.messages[1],text:table+'\n\n```js\nconst partial ='})
  finish()
  await loc('.node[data-state=completed]').waitFor()
  await checkTable(answer)
  assert.equal(room.messages.at(-1).text,reply)
  assert.ok(room.messages.at(-1).receivedAt>=room.messages.at(-1).time)
  assert.equal(await loc('.messages .bubble').innerText(),question)
  await content.locator('pre .hljs-keyword').waitFor()
  assert.equal(await content.locator('pre').innerText(),code)
  assert.equal(await content.locator('blockquote strong').innerText(),'先试用')
  assert.equal(await content.locator('ol ul input:checked:disabled').count(),1)
  assert.equal(await content.locator('img,iframe,script,b,[onerror]').count(),0)
  assert.deepEqual(await content.locator('a').evaluateAll(a=>a.map(n=>n.href)),
    ['https://example.org/guide','https://example.org/image.png'])
  await loc(answer+' .grow > .line .tool').click()
  assert.equal(await page.evaluate(()=>window.copied),reply)
  await content.locator('.snippet .tool').click()
  assert.equal(await page.evaluate(()=>window.copied),code)
  const download = page.waitForEvent('download')
  await loc('header [aria-label="导出 Markdown"]').click()
  const md = await readFile(await (await download).path(),'utf8')
  assert.ok(md.includes(reply) && md.includes(question) && !md.includes('旧对话'))
  const sentTime = loc('.messages .question time')
  assert.equal(await sentTime.innerText(),'23:57')
  await page.clock.fastForward(4*60*1000)
  assert.match(await sentTime.innerText(),/3月3日.*23:57/)
  await page.reload()
  await checkTable(answer)
  assert.match(await sentTime.innerText(),/3月3日.*23:57/)
  await checkMessage(loc('.messages .question'),room.messages[0])
  await checkMessage(loc(answer),room.messages[1])
  assert.equal(sends,1)
  assert.equal(reads,2)

  await page.emulateMedia({colorScheme:'dark'})
  await loc('html.dark').waitFor()
  await page.setViewportSize({width:390,height:844})
  await page.evaluate(()=>{
    navigator.clipboard.writeText=undefined
    document.execCommand=command=>{
      if (command!=='copy') throw Error(command)
      const field = document.activeElement
      window.copied=field.value.slice(field.selectionStart,field.selectionEnd)
      return true
    }
  })
  await checkMessage(loc('.messages .question'),room.messages[0])
  await page.evaluate(()=>{navigator.clipboard.writeText=async()=>{throw Error('Clipboard API unavailable')}})
  await checkMessage(loc(answer),room.messages[1])
  assert.equal(await loc('.clipboard-text').count(),0)
  const missing = await page.evaluate(async()=>{
    const {messageTools} = await import('/ui.js')
    const [timestamp,button] = messageTools({text:'No recorded date'})
    return {date:timestamp.hasAttribute('datetime'),name:timestamp.getAttribute('aria-label'),copy:!!button}
  })
  assert.deepEqual(missing,{date:false,name:'原记录没有时间戳',copy:true})
  const checks = await page.evaluate(async table=>{
    const {reply} = await import('/reply.js')
    const row='| 数据 '.repeat(14)+'|'
    const wide=reply(row+'\n'+'|:---:'.repeat(14)+'|\n'+row)
    document.querySelector('.messages .grow').append(wide)
    const scroll=wide.querySelector('.table-scroll'), stream=document.querySelector('.stream')
    const sample=reply('|a|b|\r\n|:---:|---:|\r\n| `ls | head` | a\\|b<br>c |\n继续')
    const spaced=table.replaceAll('\n','\n\n')
    return {
      contained:stream.scrollWidth<=stream.clientWidth+1 && scroll.scrollWidth>scroll.clientWidth,
      adjacent:reply(table+'\n\n'+table).querySelectorAll('table').length,
      spaced:reply(spaced).querySelectorAll('td').length,
      literal:reply('```md\n'+spaced+'\n```').querySelector('pre').textContent===spaced,
      pipe:sample.querySelector('.align-center code').textContent,
      breaks:sample.querySelectorAll('.align-right br').length,
      prose:sample.lastChild.textContent
    }
  },table)
  assert.deepEqual(checks,{contained:true,adjacent:2,spaced:12,literal:true,pipe:'ls | head',breaks:1,prose:'继续'})
  assert.deepEqual(issues,[])
})
