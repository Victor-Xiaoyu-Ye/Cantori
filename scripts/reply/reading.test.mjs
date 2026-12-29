// Run npm test here with Chrome and an editable Cantori install on PATH.
// Exercise the real asset allowlist and CSP. All conversations are fixtures.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { chromium } from 'playwright-core'

test('Long meeting, search, review draft and incremental blocks', {timeout:45000}, async t=>{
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
  const page = await browser.newPage({locale:'zh-CN'})
  const issues = []
  page.on('pageerror',e=>issues.push(e.message))
  page.setDefaultTimeout(6000)
  await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:s=>window.copied=s}}))

  const members = ['Codex','Claude Code'].map((name,i)=>({name,harness:['codex','claude'][i],key:'a'+i}))
  const origin = {source:'codex',nativeId:'original'}
  Object.assign(members[0],{origin,originTitle:'原始记录'})
  const original = Array.from({length:45},(_,i)=>({role:'assistant',text:i===6?'原对话 hit':'旧记录 '+i}))
  const record = {id:'r1',title:'测试',cwd:home,revision:1,agents:members.map(m=>m.name)}
  const table = '| 成员 | 方案 |\n|---|---|\n| Codex | =1+2 |\n| Claude | -2 |'
  const body = ['## 一起讨论',table,'$x^2$','```mermaid\ngraph LR\n A[选择] --> B[确认]\n```',
    '```js\n1\n2\n3\n4\n5\n6\n```'].join('\n\n')
  const messages = Array.from({length:120},(_,i)=>[
    {text:'第'+i+'轮',time:1},
    {...members[0],status:'completed',text:i===119 ? body : i===3 ? '旧消息 anchor' : '回复 '+i}
  ]).flat()
  const room = {members,messages,cwd:home,title:record.title,mode:'round'}
  const init = {welcomed:true,cwd:home,lastRoom:record.id,theme:'system',drivers:{codex:{installed:true},claude:{installed:true}},profiles:[],followed:[]}
  const calls = []
  await page.route('**/api',route=>{
    const data = route.request().postDataJSON()
    calls.push(data)
    const replies = {init,history:[record],load:{...record,room},save:record,
      'native.preview':{...origin,messages:original},
      create:{sessionId:'s1',turnId:'t1'},read:{status:'completed',text:'复核完成'}}
    return route.fulfill({json:replies[data.action] || {}})
  })
  const loc = s=>page.locator(s)
  await page.goto(url.href)
  await loc('.math-inline math').waitFor()
  await loc('.diagram-stage').waitFor()
  assert.ok(await loc('.messages > *').count()<=72)
  await page.keyboard.press('Control+f')
  await loc('.find-box input').fill('原对话 hit')
  const hit = loc('.original .reader-hit')
  await hit.waitFor()
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))))
  assert.ok(await hit.evaluate(n=>{
    const stream=n.closest('.stream').getBoundingClientRect(), rect=n.getBoundingClientRect()
    return rect.top>=stream.top && rect.bottom<=stream.bottom
  }))
  await loc('.find-box input').fill('anchor')
  await loc('.reader-hit').waitFor()
  assert.match(await loc('.reader-hit').innerText(),/旧消息/)
  await page.keyboard.press('Escape')
  await loc('.find-box').waitFor({state:'hidden'})
  await loc('.topic-ticks').hover()
  await loc('.topic').nth(61).click()
  assert.equal(await loc('.reader-hit .bubble').innerText(),'第61轮')
  await loc('.jump-latest').click()
  await loc('.diagram-stage').waitFor()
  await loc('.fold').click()
  assert.ok(await loc('.snippet:not(.diagram) pre').isHidden())
  const answer = loc('.messages .answer').last()
  await answer.hover()
  await answer.locator('.show-source').click()
  assert.equal(await answer.locator('.raw-reply').textContent(),body)
  await answer.locator('.show-source').click()
  await loc('.table-frame').hover()
  await loc('.grid-copy').click()
  assert.equal(await page.evaluate(()=>window.copied),"成员\t方案\nCodex\t'=1+2\nClaude\t-2")
  const draft = '请帮我核对这个数字。'
  await loc('#prompt').fill(draft)
  await loc('tbody tr').first().evaluate(row=>{
    const r = new Range()
    r.setStart(row.cells[0].firstChild,1)
    r.setEnd(row.cells[1].firstChild,2)
    window.getSelection().removeAllRanges()
    window.getSelection().addRange(r)
  })
  await loc('.selection-review').click()
  assert.deepEqual(await loc('dialog .quote-preview th').allTextContents(),['成员','方案'])
  assert.deepEqual(await loc('dialog .quote-preview td').allTextContents(),['Codex','=1+2'])
  await loc('dialog .row').filter({hasText:'Claude Code'}).click()
  assert.equal(await loc('#prompt').inputValue(),draft)
  assert.equal(await loc('.composer .quote-open strong').innerText(),'Codex')
  assert.match(await loc('.composer fieldset').innerText(),/Claude Code/)
  await loc('.quote-open').click()
  assert.equal(await loc('.reader-hit').getAttribute('data-index'),'239')
  await loc('.send').click()
  assert.deepEqual(await loc('dialog .quote-preview td').allTextContents(),['Codex','=1+2'])
  assert.equal(calls.some(r=>r.action==='send'),false)
  await loc('dialog .primary').click()
  await loc('.node[data-member=a1][data-state=completed]').waitFor()
  const sends = calls.filter(r=>['create','send','fork'].includes(r.action))
  assert.equal(sends.length,1)
  assert.equal(sends[0].harness,'claude')
  assert.equal(sends[0].message,'引用 Codex\n> | 成员 | 方案 |\n> |---|---|\n> | Codex | =1+2 |\n\n'+draft)
  const results = await page.evaluate(async table=>{
    const {reply,updateReply} = await import('/reply.js')
    const source = '## 开头\n\n'+table
    const content = reply(source,null,true)
    const heading = content.firstChild, first = content.querySelector('td')
    updateReply(content,source+'\n| 预算 | 10 |',null,true)
    const kept = heading===content.firstChild && first===content.querySelector('td')
    const final = source+'\n| 预算 | 100 |\n\n完成'
    updateReply(content,final,null,true)
    updateReply(content,final,null,false)
    const link = reply('[same][here]\n\n[here]: https://stale.example/',null,true)
    updateReply(link,'[same][here]\n',null,false)
    const fence = '> ```mermaid\n> graph LR\n> A --> B\n> ```'
    const nested = reply(fence,null,true)
    updateReply(nested,fence,null,false)
    return {kept,final:content.isEqualNode(reply(final)),stale:!!link.querySelector('a'),
      diagram:!!nested.querySelector('blockquote .diagram')}
  },table)
  assert.deepEqual(results,{kept:true,final:true,stale:false,diagram:true})
  assert.deepEqual(issues,[])
})
